"""出口不可达兜底：任务提交后的推进尾部守卫（自 task_records.py 拆出守行数红线）。

全部待办办结而令牌未完（两侧出口公式均未达成）＝技术故障——挂起+故障单，
拒绝静默卡死。票已落账，与故障单**同事务**提交：抛错回滚会连触发票一起丢、
故障单文案还用回滚前的数字（多智能体对打 FINDINGS #1，2026-12-28）。无命令
上下文/模拟实例保持抛错（模拟驱动器靠异常识别诚实停点，模拟实例不落故障单）。

``owns_pending_tasks`` 声明「名下有待办域」：子实例/wait 名下本无待办；串行
下一位已在 on_task_completed 派发——两者都不误报。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from flowork.definitions.node import FlowNode
    from flowork.engine.kernel import Kernel
    from flowork.engine.ops import CommandContext
    from flowork.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = ["guard_unreachable_exit"]


def guard_unreachable_exit(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
    *,
    ctx: CommandContext | None,
) -> None:
    """令牌未完且名下已无待办 → 挂起+故障单（有命令上下文）或抛错（无）。"""
    from flowork.engine.errors import EngineExecutionError, attribute_node_error
    from flowork.runtime.lifecycle import TokenState

    behavior_cls = kernel.registry.behavior_cls(node.kind)
    if not (
        getattr(behavior_cls, "owns_pending_tasks", False)
        and token.state == TokenState.UNFINISHED.value
        and not kernel.tasks(session, instance.id, token_id=token.id)
    ):
        return
    error = EngineExecutionError(
        f"会签出口不可达：节点 {node.code} 全部待办已办结（item_count={token.item_count},"
        f" approve={token.approve_count}, disapprove={token.disapprove_count}）"
        "而两侧出口公式均未达成——已挂起；处置：skip 跳过本节点，或 cancel/fail 终态"
    )
    attribute_node_error(error, node.code)
    if ctx is None or instance.simulated or kernel.engine is None:
        raise error
    kernel.engine.runtime._record_incident_in_ctx(ctx, [instance.id], error)
