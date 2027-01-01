"""多实例子流程的展开（fan-out）。

展开来源二选一（validator 保证恰配其一）：
- subjects（按人）：逐个解析取人表达式＝每人一个子实例（``parent_index`` 记迭代序），
  输入映射按子求值并注入保留标识符 ``subject``；
- items（按数据）：逐条求值 CEL 表达式（每个须返回数组，按书写顺序拼接）＝每条数据
  一个子流程，输入映射按子求值并注入 ``item``（当前这一条）与 ``index``（序号，从 0 起，
  与聚合下标一致）。数据不去重；求值错 / 非数组 / 条数超上限＝技术故障。

**先建全部子实例行，再逐个激活**：激活可能同步跑完（不含人工节点的子流程）并立刻
唤醒父节点做汇聚判定——那时兄弟行必须都已存在，否则首个完成的子就把父节点判成
「全员结算」，聚合结果只剩它一个（按人 / 按数据两种展开同此）。若某子同步完成触发
MI 提前收工（`completion` 命中），尚未激活的兄弟行已被整树级联置 `cancelled`——逐个
激活前必须刷新并跳过非 `running` 子实例，不得在已取消实例上建 `start` 令牌（F-P1-05）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.errors import EngineExecutionError, ParticipantLimitError
from procedo.errors import DefinitionNotPublishedError
from procedo.events.domain import DomainEvent
from procedo.expr.cel import FormulaError, evaluate_formula_value
from procedo.runtime.lifecycle import InstanceState

if TYPE_CHECKING:
    from procedo.definitions.builtin import CallActivitySpec
    from procedo.persistence.orm import ProcessInstanceRow
    from procedo.runtime.behavior import NodeContext

__all__ = ["start_mi_children"]


def start_mi_children(ctx: NodeContext, spec: CallActivitySpec, row: Any, definition: Any) -> None:
    """多实例 fan-out：按数据（items）或按人（subjects）展开，每个一项一个子实例。"""
    from procedo.engine.subprocess.subprocess_support import _mapping_values

    assert ctx.token is not None
    mi = spec.multi_instance
    assert mi is not None
    iterations: list[tuple[dict[str, object], int]] = []
    if mi.by_data:
        for index, item in enumerate(_mi_items(ctx, spec)):
            iterations.append(({"item": item, "index": index}, index))
    else:
        for index, subject in enumerate(_mi_subjects(ctx, spec)):
            iterations.append(({"subject": subject}, index))
    children = [
        _new_child(
            ctx,
            spec,
            row,
            dict(
                _mapping_values(
                    "输入映射", spec.input_mappings or {}, ctx, ctx.instance, extra=extra
                )
            ),
            parent_index=index,
        )
        for extra, index in iterations
    ]
    # 实例级时限与直发同权：每个子实例各自物化（instance_deadline.py）
    from procedo.engine.services.instance_deadline import materialize_instance_deadline

    for child in children:
        materialize_instance_deadline(
            ctx,
            child,
            definition.deadline,
            simulated=child.simulated,
            now=ctx.kernel.config.now,
        )
    for child in children:
        _activate_child(ctx, spec, definition, child)


def _mi_items(ctx: NodeContext, spec: CallActivitySpec) -> list[Any]:
    """按数据展开：items 逐条求值（父实例上下文，同输入映射），每个须返回数组，按序拼接。

    数据不去重（两条一样的明细就是两项）；求值错 / 结果不是数组 / 条数超上限
    （复用 ``max_participants``——同是单节点展开上限）＝技术故障，挂起并出故障单。
    """
    from procedo.engine.flow.mapping_values import _native
    from procedo.expr.context import expression_context, expression_functions_of
    from procedo.tasks.facts import instance_facts

    config = ctx.kernel.engine.config if ctx.kernel.engine else None
    assert ctx.instance is not None
    variables = expression_context(
        dict(ctx.instance.variables or {}),
        start_user=ctx.instance.start_user,
        instance=instance_facts(ctx.instance),
        now=ctx.kernel.config.now(),
    )
    items: list[Any] = []
    for expression in spec.multi_instance.items:  # type: ignore[union-attr]
        try:
            value = evaluate_formula_value(
                expression, variables, functions=expression_functions_of(config)
            )
        except FormulaError as exc:
            raise EngineExecutionError(
                f"多实例 items 求值失败（{spec.code}：{expression!r}）：{exc}"
            ) from exc
        if not isinstance(value, list):
            raise EngineExecutionError(
                f"多实例 items 表达式须返回数组（{spec.code}：{expression!r} → "
                f"{type(value).__name__}）；逐条展开的数据请写成列表"
            )
        items.extend(_native(value))
    limit = config.max_participants if config else None
    if limit is not None and len(items) > limit:
        raise ParticipantLimitError(
            f"多实例 items（{spec.code}）展开出 {len(items)} 条，超过上限 {limit}"
            "（EngineConfig.max_participants）——拒绝而非截断；请收窄数据或显式调大配置"
        )
    return items


def _mi_subjects(ctx: NodeContext, spec: CallActivitySpec) -> list[str]:
    """解析 subjects（取人语义：查无传播；求值错→技术故障；上限护栏同守）。"""
    from procedo.expr.context import expression_functions_of
    from procedo.participants.resolver import resolve_subjects
    from procedo.tasks.facts import attach_node, instance_facts, with_prev_task

    config = ctx.kernel.engine.config if ctx.kernel.engine else None
    assert ctx.instance is not None
    return resolve_subjects(
        list(spec.multi_instance.subjects),  # type: ignore[union-attr]
        with_prev_task(ctx.session, ctx.instance.id, ctx.variables or {}),
        ctx.instance.start_user,
        attach_node(expression_functions_of(config), ctx.session, ctx.instance.id),
        label=spec.code,
        instance=instance_facts(ctx.instance),
        now=ctx.kernel.config.now(),
    )


def _new_child(
    ctx: NodeContext,
    spec: CallActivitySpec,
    row: Any,
    variables: dict[str, object],
    *,
    parent_index: int,
) -> ProcessInstanceRow:
    """建一个 MI 子实例行（不激活；模拟标记递归传播，parent_index 是 index 聚合的锚）。"""
    import uuid as _uuid

    from procedo.persistence.orm import ProcessInstanceRow

    assert ctx.instance is not None and ctx.token is not None
    child = ProcessInstanceRow(
        id=_uuid.uuid4().hex,
        definition_code=spec.process_code,
        definition_major=row.major,
        definition_revision=row.revision,
        definition_snapshot=row.content,
        state=InstanceState.RUNNING.value,
        started_at=ctx.kernel.config.now(),  # 业务时刻单源
        start_user=ctx.instance.start_user,
        variables=dict(variables),
        parent_id=ctx.instance.id,
        parent_token_id=ctx.token.id,
        simulated=ctx.instance.simulated,  # 模拟递归传播
        independent=spec.independent,  # 创建时定格（同单子路径 start_sub_process）
        parent_index=parent_index,  # index 对齐聚合的锚
    )
    ctx.session.add(child)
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
    return child


def _activate_child(
    ctx: NodeContext, spec: CallActivitySpec, definition: Any, child: ProcessInstanceRow
) -> None:
    """激活子实例的 start 节点（已终态子跳过；可能同步跑完并唤醒父节点）。"""
    ctx.session.refresh(child)
    if child.state != InstanceState.RUNNING.value:
        return
    start_node = definition.start_node()
    if start_node is None:
        raise DefinitionNotPublishedError(f"子流程 {spec.process_code} 缺少 start 节点")
    ctx.kernel.activate(ctx.session, child, start_node)
