"""子流程（CallActivity）支撑：父子实例链接与同步回写。

子实例在同一事务内内联启动（避免嵌套命令）；子实例完结时由
``resume_parent_if_waiting`` 回写父流程：完成父令牌并推进路由。
映射值为 **CEL 表达式**：输入映射在父上下文求值，输出映射在
子上下文求值；裸变量名是 CEL 子集（同名直传零迁移）。
"""

from __future__ import annotations

import json
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import select

from procedo.definitions.definition import load_definition
from procedo.engine.flow.mapping_values import missing_bare
from procedo.engine.pipeline.kernel import EngineExecutionError
from procedo.errors import DefinitionNotPublishedError
from procedo.events.domain import DomainEvent
from procedo.expr.cel import FormulaError, evaluate_formula_value
from procedo.expr.context import expression_context, expression_functions_of
from procedo.runtime.lifecycle import (
    TERMINAL_INSTANCE_STATES,
    InstanceState,
    TokenState,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.builtin import CallActivitySpec
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow
    from procedo.runtime.behavior import NodeContext

__all__ = ["resume_parent_if_waiting", "start_sub_process", "sub_process_finished"]


# 子实例「已结算」= 终态；running/paused/suspended 一律未结算（回归：原只挡 running，
# 暂停/挂起中的子实例被当已结算，父侧无输出映射直通）。cancelled/failed 算结算：
# 管理员修复/强杀场景（对齐 _mapping_values 的缺键 None 语义）。
_CHILD_SETTLED_STATES = TERMINAL_INSTANCE_STATES


def _mapping_values(
    where: str,
    mappings: dict[str, str],
    ctx: NodeContext,
    owner: ProcessInstanceRow,
    *,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """映射右侧逐条 CEL 求值（owner 提供变量与 initiator；错→技术故障）。

    裸标识符直传且键缺失 → None（数据缺失≠求值错：子实例被管理员修复直达
    终态等场景，对齐旧 ``.get`` 直传语义）；其余表达式（运算/函数/字段选择）严格。
    extra＝额外注入标识符（多实例：按人展开的当前 ``subject``，或按数据展开的
    ``item`` / ``index``）。
    结果归一为原生 JSON 类型，与赋值 / 出错处置 / 流程响应映射同一口径：celpy 的
    IntType 等子类进实例变量字典后与落库读回的原生类型前后不一致，且
    ``IntType(1) == None`` 这类比较会直接 TypeError。
    """
    config = ctx.kernel.engine.config if ctx.kernel.engine else None
    from procedo.engine.flow.mapping_values import _native
    from procedo.tasks.facts import instance_facts

    variables = expression_context(
        owner.variables or {},
        start_user=owner.start_user,
        instance=instance_facts(owner),
        now=ctx.kernel.config.now(),
    )
    if extra:
        variables = {**variables, **extra}
    values: dict[str, object] = {}
    for target, expression in mappings.items():
        if missing_bare(expression, variables):
            values[target] = None
            continue
        try:
            values[target] = _native(
                evaluate_formula_value(
                    expression, variables, functions=expression_functions_of(config)
                )
            )
        except FormulaError as exc:
            raise EngineExecutionError(
                f"子流程{where}求值失败（{expression!r} → {target}）：{exc}"
            ) from exc
    return values


def start_sub_process(ctx: NodeContext, spec: CallActivitySpec) -> None:
    """在同一事务内启动子流程实例（输入映射：子变量 ← 父上下文求值）。

    多实例：按人（subjects）或按数据（items）展开，每个一项一个子实例（parent_index
    记序），输入映射按子求值并注入 ``subject`` 或 ``item`` / ``index``；空集合＝
    零子实例（sub_process_finished 立即放行＝Zeebe skip 语义）。
    """
    assert ctx.token is not None
    from procedo.persistence.orm import ProcessDefinitionRow, ProcessInstanceRow

    row = ctx.session.scalars(
        select(ProcessDefinitionRow)
        .where(
            ProcessDefinitionRow.code == spec.process_code,
            ProcessDefinitionRow.status == "published",
        )
        .order_by(ProcessDefinitionRow.major.desc(), ProcessDefinitionRow.revision.desc())
        .limit(1)
    ).first()
    if row is None:
        raise DefinitionNotPublishedError(f"子流程定义未发布：{spec.process_code}")
    definition = load_definition(json.loads(row.content), ctx.kernel.registry)
    assert ctx.instance is not None
    if spec.multi_instance is not None:
        from procedo.engine.subprocess.subprocess_fanout import start_mi_children

        start_mi_children(ctx, spec, row, definition)
        return
    input_variables = _mapping_values("输入映射", spec.input_mappings, ctx, ctx.instance)
    child = ProcessInstanceRow(
        id=uuid.uuid4().hex,
        definition_code=spec.process_code,
        definition_major=row.major,
        definition_revision=row.revision,
        definition_snapshot=row.content,
        state=InstanceState.RUNNING.value,
        started_at=ctx.kernel.config.now(),  # 业务时刻单源
        start_user=ctx.instance.start_user,
        variables=dict(input_variables),
        parent_id=ctx.instance.id,
        parent_token_id=ctx.token.id,
        simulated=ctx.instance.simulated,  # 模拟递归传播
        independent=spec.independent,  # 创建时定格：父定义之后改版不影响已存在的子
    )
    ctx.session.add(child)
    # 实例级时限与直发同权：子定义声明了 deadline 就照常物化（instance_deadline.py）
    from procedo.engine.services.instance_deadline import materialize_instance_deadline

    materialize_instance_deadline(
        ctx,
        child,
        definition.deadline,
        simulated=child.simulated,
        now=ctx.kernel.config.now,
    )
    ctx.session.flush()
    ctx.kernel.record_event(
        DomainEvent.PROCESS_STARTED,
        {"definition_code": spec.process_code, "parent_instance_id": ctx.instance.id},
        child.id,
    )
    ctx.kernel.record_event(
        DomainEvent.SUB_PROCESS_STARTED,
        {
            "sub_instance_id": child.id,
            "child_definition_code": spec.process_code,  # 订阅方免反查
            "parent_node": ctx.node.code,
        },
        ctx.instance.id,
    )
    start_node = definition.start_node()
    if start_node is None:
        raise DefinitionNotPublishedError(f"子流程 {spec.process_code} 缺少 start 节点")
    ctx.kernel.activate(ctx.session, child, start_node)
    ctx.info(f"子流程 {spec.process_code} 已启动：{child.id[:8]}")


def sub_process_finished(ctx: NodeContext, spec: CallActivitySpec) -> bool:
    """父令牌等不等子实例结算（``wait_for_completion``）。

    不等：发起即走——不查子实例状态、不判多实例 ``completion``、不聚合输出，直接
    放行。短路必须在多实例委派**之前**：MI 路径进 ``mi_finish`` 会按 ``completion=all``
    等全员结算，把不等的多实例父令牌卡住。输出映射随「不等」一并失效（设计期已拦
    ``call_activity.output_without_wait``），故不写变量、也不触发节点输出边界③。

    等：全部子实例结算后父节点完成（输出映射写回父变量）。结算=终态
    （completed/terminated/cancelled/failed）；paused/suspended 的子实例阻塞父侧——
    多子场景下其余子完成时，父不得绕过暂停中的兄弟子直通。
    """
    if not spec.wait_for_completion:
        return True
    assert ctx.token is not None
    children = _children_of(ctx.session, ctx.instance.id, ctx.token.id)
    if spec.multi_instance is not None:
        from procedo.engine.subprocess.subprocess_mi import mi_finish

        return mi_finish(ctx, spec, children)
    if any(child.state not in _CHILD_SETTLED_STATES for child in children):
        return False
    for child in children:
        if child.state == InstanceState.COMPLETED.value:
            outputs = _mapping_values("输出映射", spec.output_mappings, ctx, child)
            for target, value in outputs.items():
                ctx.variables[target] = value
    # input 契约边界③：节点输出映射后父变量全集仍须满足契约
    import json

    from procedo.definitions.contract import validate_input_contract

    schema = (json.loads(ctx.instance.definition_snapshot) or {}).get("input")
    validate_input_contract(schema, dict(ctx.variables), boundary="node_output")
    return True


def resume_parent_if_waiting(kernel: Kernel, session: Session, child: ProcessInstanceRow) -> None:
    """子实例完结后，唤醒等待中的父 CallActivity 令牌。

    先落 ``sub_process_completed``：父侧子完成信号——无论父此刻
    能否被唤醒（挂起/暂停期唤醒落空）都留痕，修前父侧订阅方对子实例完结
    完全失明（只有 sub_process_started，没有完成侧）。
    """
    if not child.parent_id or not child.parent_token_id:
        return
    from procedo.persistence.orm import ProcessInstanceRow as _InstanceRow
    from procedo.persistence.orm import TokenRow

    parent_node: str | None = None
    parent_token = session.get(TokenRow, child.parent_token_id)
    if parent_token is not None:
        parent_node = parent_token.activity_code
    kernel.record_event(
        DomainEvent.SUB_PROCESS_COMPLETED,
        {
            "sub_instance_id": child.id,
            "child_definition_code": child.definition_code,
            "end_status": child.state,
            "parent_node": parent_node,
        },
        child.parent_id,
    )
    parent = session.get(_InstanceRow, child.parent_id)
    if parent is None or parent.state != InstanceState.RUNNING.value:
        return
    token = session.get(TokenRow, child.parent_token_id)
    if token is None or token.state != TokenState.UNFINISHED.value:
        return
    kernel.advance_after_task(session, parent, token)


def _children_of(
    session: Session, parent_instance_id: str, parent_token_id: str
) -> list[ProcessInstanceRow]:
    from procedo.persistence.orm import ProcessInstanceRow as _InstanceRow

    stmt = select(_InstanceRow).where(
        _InstanceRow.parent_id == parent_instance_id,
        _InstanceRow.parent_token_id == parent_token_id,
    )
    return list(session.scalars(stmt))
