"""取消令牌时结算其名下子实例（call_activity 级联，全仓 review 2026-12-28 K5）。

只在「撤回/驳回」的取消路径生效：其余取消（终止级联、MI 提前收工、竞速收尾、
故障跳过）各自已有专门语义，不能在此重复砍树。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from flowork.persistence.orm import ProcessInstanceRow
from flowork.runtime.lifecycle import TERMINAL_INSTANCE_STATES

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from flowork.persistence.orm import TokenRow

__all__ = ["cancel_child_instances"]

# 仅这两条取消路径要求子实例跟随（父侧放弃该分支且可能重入）
_CASCADE_CAUSES = frozenset({"withdraw", "reject"})


def cancel_child_instances(
    kernel: Any, session: Session, token: TokenRow, *, actor: str, cause: str
) -> list[str]:
    """撤令牌连带结算其未完结子实例（整棵子树，子先父后）；返回子实例 id。

    ``kernel`` 是 Kernel（Mixin 内 self 的静态类型是混入类，故用 Any）。
    """
    if cause not in _CASCADE_CAUSES:
        return []
    engine = kernel.engine
    ctx = getattr(kernel, "command_ctx", None)
    if engine is None or ctx is None:
        return []  # 直调内核的测试路径：无命令上下文，事件无处落账
    children = list(
        session.scalars(
            select(ProcessInstanceRow).where(
                ProcessInstanceRow.parent_token_id == token.id,
                ProcessInstanceRow.state.not_in(TERMINAL_INSTANCE_STATES),
            )
        )
    )
    if not children:
        return []
    from flowork.engine.terminate_cascade import cascade_terminate
    from flowork.events.domain import DomainEvent

    reason = f"parent_token_cancelled:{cause}"
    cancelled: list[str] = []
    for child in children:
        # 子树的令牌/后代/故障单由级联件统一收口（cause 后缀不触发本函数递归）
        cascade_terminate(
            engine,
            ctx,
            child,
            end_status="cancelled",
            actor=actor,
            reason=reason,
            cause=f"{cause}_cascade",
        )
        ctx.touch(child)
        kernel.complete_instance(session, child, "cancelled")
        kernel.record_event(
            DomainEvent.PROCESS_CANCELLED,
            {"actor": actor, "reason": reason, "cascade_from": token.instance_id},
            child.id,
        )
        cancelled.append(child.id)
    return cancelled
