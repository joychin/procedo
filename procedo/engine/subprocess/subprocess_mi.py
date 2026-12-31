"""多实例子流程的汇聚（Zeebe 契约）。

展开在 :mod:`procedo.engine.subprocess.subprocess_fanout`（按人 subjects / 按数据 items 二选一）；
本模块只管收尾：
- 汇聚：completion 公式（child_total/completed/child_failed 三计数）只做
  「提前收工」——命中即终止剩余 running 子（suspended 属管理员域不动），
  **不做失败机制**（Camunda 7 教训：提前完成丢失「谁反对」）；缺省 all＝全员结算；
- 聚合：collect＝输出按 parent_index 对齐聚合 list（未写 null 占位——下标
  稳定、完成序无关）；空集合＝零子立即完成（Zeebe skip 语义）。

共享件经延迟导入（``_mapping_values``）防环。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.errors import EngineExecutionError
from procedo.events.domain import DomainEvent
from procedo.expr.cel import FormulaError, evaluate_formula_value
from procedo.runtime.lifecycle import FAILED_INSTANCE_STATES, InstanceState

if TYPE_CHECKING:
    from procedo.definitions.builtin import CallActivitySpec
    from procedo.runtime.behavior import NodeContext

__all__ = ["mi_finish"]


def mi_finish(ctx: NodeContext, spec: CallActivitySpec, children: list[Any]) -> bool:
    """多实例汇聚：completion 判定 + collect 聚合（契约见模块 docstring）。"""
    from procedo.engine.subprocess.subprocess_support import _mapping_values

    mi = spec.multi_instance
    assert mi is not None
    total = len(children)
    completed = sum(1 for child in children if child.state == InstanceState.COMPLETED.value)
    failed = sum(1 for child in children if child.state in FAILED_INSTANCE_STATES)
    if mi.completion != "all" and total > 0:
        # 空集合＝立即完成（skip 语义，模块契约）：completion 公式在 0 子时
        # 无从判定，不能挡在短路之前（修前
        # `child_completed >= 1` 恒假，实例永久 running 且无故障单）
        if not _completion_hit(ctx, spec, mi.completion, total, completed, failed):
            return False
        _terminate_running_children(ctx, children)  # 提前收工：终止剩余 running
    elif completed + failed < total:
        return False  # all＝全员结算；paused/suspended 子阻塞（等待批语义）
    if mi.output_mode == "collect":
        _collect_outputs(ctx, spec, children, total)
    else:  # merge：validator 已拦 MI+merge，防御回退逐子覆写
        for child in children:
            if child.state == InstanceState.COMPLETED.value:
                outputs = _mapping_values("输出映射", spec.output_mappings or {}, ctx, child)
                for target, value in outputs.items():
                    ctx.variables[target] = value
    # input 契约边界③：聚合写回后父变量全集仍须
    # 满足契约——与单子路径（sub_process_finished）同一条守卫，此前不对称
    import json

    from procedo.definitions.contract import validate_input_contract

    schema = (json.loads(ctx.instance.definition_snapshot) or {}).get("input")
    validate_input_contract(schema, dict(ctx.variables), boundary="node_output")
    return True


def _completion_hit(
    ctx: NodeContext,
    spec: CallActivitySpec,
    formula: str,
    total: int,
    done: int,
    failed: int,
) -> bool:
    """completion 公式（三计数注入；错→技术故障）。"""
    from procedo.expr.context import expression_context, expression_functions_of
    from procedo.tasks.facts import instance_facts

    config = ctx.kernel.engine.config if ctx.kernel.engine else None
    # 父实例变量并入：validator 按声明集放行
    # completion 位引用业务变量——装配面对齐，计数键冲突时计数优先
    counts = expression_context(
        {
            **dict(ctx.instance.variables or {}),
            "child_total": total,
            "child_completed": done,
            "child_failed": failed,
        },
        start_user=ctx.instance.start_user if ctx.instance else None,
        instance=instance_facts(ctx.instance) if ctx.instance else None,
        now=ctx.kernel.config.now(),
    )
    try:
        return bool(
            evaluate_formula_value(formula, counts, functions=expression_functions_of(config))
        )
    except FormulaError as exc:
        raise EngineExecutionError(
            f"多实例完成公式求值失败（{spec.code}：{formula!r}）：{exc}"
        ) from exc


def _collect_outputs(
    ctx: NodeContext, spec: CallActivitySpec, children: list[Any], total: int
) -> None:
    """index 对齐聚合：completed 子的输出落 parent_index 位，未写保持 None。"""
    from procedo.engine.subprocess.subprocess_support import _mapping_values

    collected: dict[str, list[object]] = {
        target: [None] * total for target in (spec.output_mappings or {})
    }
    for child in children:
        if child.state != InstanceState.COMPLETED.value or child.parent_index is None:
            continue
        outputs = _mapping_values("输出映射", spec.output_mappings or {}, ctx, child)
        for target, value in outputs.items():
            collected[target][child.parent_index] = value
    for target, values in collected.items():
        ctx.variables[target] = values


def _terminate_running_children(ctx: NodeContext, children: list[Any]) -> None:
    """提前收工：终止剩余 running 子（**整树级联**，对齐 terminate_process 形态）。

    suspended/paused 子不终止（管理员域）。级联修复：修前直接置 child.state、不 BFS
    ——MI 子自身含子实例时孙实例孤儿 running 且零事件；改用 cascade_terminate
    复用整树语义（先撤光令牌再子先父后落终态、孙事件带 cascade_from）。
    独立子实例跳过（防御）：「独立 + 阈值」已被设计期 ERROR 拦（规则 4），但草稿
    直通试跑（``simulate(spec=...)``）不跑校验——提前收工不得砍掉用户要求独立的子。
    """
    from procedo.engine.flow.terminate_cascade import cascade_terminate

    for child in children:
        if child.state != InstanceState.RUNNING.value or child.independent:
            continue
        cascade_terminate(
            ctx.kernel.engine,
            ctx.kernel.command_ctx,  # RuntimeNodeContext 不承载命令缓冲，级联走命令上下文
            child,
            end_status=InstanceState.CANCELLED.value,
            actor="system",
            reason="multi_instance_completion",
            cause="multi_instance_completion",  # by 保留 MI 语义标签（缺省 instance_cancelled）
        )
        ctx.kernel.complete_instance(ctx.session, child, InstanceState.CANCELLED.value)
        ctx.kernel.record_event(
            DomainEvent.PROCESS_CANCELLED,
            {
                "reason": "multi_instance_completion",
                "parent_token": ctx.token.id if ctx.token else None,
            },
            child.id,
        )
    ctx.session.flush()
