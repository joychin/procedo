"""撤回撤销钩子隔离（行为契约与撤回重构 v3）：保存点回滚 + 事件/归因恢复。

钩子是 best-effort 通知：失败绝不回滚撤回本体，但 SQL 异常会把 Session 推入
待回滚态，钩子里经 record_event 追加的事件也不会被数据库保存点自动截掉。
因此每次钩子调用都包在 savepoint 内，异常后同步截断事件缓冲、恢复命令归因、
变量 before 快照、实例 touched 集合与延迟故障单清单，再发射 NODE_WITHDRAWAL_FAILED。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.events.domain import DomainEvent
from procedo.persistence.savepoint import savepoint

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.engine.pipeline.ops import CommandContext
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = ["invoke_withdraw_hook"]


def invoke_withdraw_hook(
    kernel: Kernel,
    ctx: CommandContext,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
    *,
    reason: str,
    target_history_id: str,
    actor: str,
) -> dict[str, Any]:
    """在独立保存点内调用行为 ``on_withdraw``；失败落失败事件并返回失败描述。"""
    if instance.simulated:
        return {"activity_code": node.code, "token_id": token.id, "ok": True, "skipped": True}
    events_start = len(ctx.events)
    deferred_start = len(ctx.deferred_incidents)
    attribution = (ctx.write_source, ctx.write_actor, ctx.write_reason, ctx.suppress_events)
    variable_before = dict(ctx.variable_before)
    touched_before = set(ctx.instances_touched)
    try:
        with savepoint(session):
            hook_ctx = RuntimeNodeContext(kernel, session, instance, node, token)
            kernel.behavior_of(node).on_withdraw(hook_ctx, reason)
    except Exception as exc:
        del ctx.events[events_start:]
        del ctx.deferred_incidents[deferred_start:]
        ctx.write_source, ctx.write_actor, ctx.write_reason, ctx.suppress_events = attribution
        ctx.variable_before.clear()
        ctx.variable_before.update(variable_before)
        ctx.instances_touched.clear()
        ctx.instances_touched.update(touched_before)
        session.expire_all()
        kernel.record_event(
            DomainEvent.NODE_WITHDRAWAL_FAILED,
            {
                "activity_code": node.code,
                "token_id": token.id,
                "target_history_id": target_history_id,
                "actor": actor,
                "withdraw_reason": reason,
                "error": str(exc),
                "error_type": type(exc).__name__,
            },
            instance.id,
        )
        return {
            "activity_code": node.code,
            "token_id": token.id,
            "ok": False,
            "error": str(exc),
        }
    return {"activity_code": node.code, "token_id": token.id, "ok": True}
