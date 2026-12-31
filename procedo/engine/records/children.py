"""取消令牌时结算其名下子实例（call_activity 级联）。

父侧放弃一个分支（撤回/驳回/竞速落败/故障跳过/管理员取消或挪动）或实例完成时
收尾在途分支，被取消的 call_activity 令牌带出的子实例树必须同事务结算——否则
子实例在父实例身后继续运行、子侧待办永远办得掉却无人收口。
不在此处理的两类：终止级联（整树由 terminate_cascade 统一收口，事件带终止
原因，在此重复会双发终态事件）；多实例提前收工（paused/suspended 子属管理员
域不动的既定语义）。

**独立子实例**（``independent=true``，创建时定格在实例行）不随父令牌取消：它不参与
父的撤回 / 终止级联，继续自己的生命周期（归属仍在——parent 指针恒写，跑完无人收口
靠它可查）。撤回重建会再起一个子实例，旧的独立子仍在跑（BPM 引擎 同此行为）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from procedo.persistence.orm import ProcessInstanceRow
from procedo.runtime.lifecycle import TERMINAL_INSTANCE_STATES

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.persistence.orm import TokenRow

__all__ = ["cancel_child_instances"]

# 子实例跟随结算的取消路径（按取消原因标签判定）
_CHILD_FOLLOW_CAUSES = frozenset(
    {"withdraw", "reject", "racing", "incident:skip", "admin", "admin_move", "instance_completed"}
)


def cancel_child_instances(
    kernel: Any, session: Session, token: TokenRow, *, actor: str, cause: str
) -> list[str]:
    """撤令牌连带结算其未完结子实例（整棵子树，子先父后）；返回子实例 id。

    ``kernel`` 是 Kernel（Mixin 内 self 的静态类型是混入类，故用 Any）。
    """
    if cause not in _CHILD_FOLLOW_CAUSES:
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
                ProcessInstanceRow.independent.is_(False),  # 独立子实例不随父令牌取消
            )
        )
    )
    if not children:
        return []
    from procedo.engine.flow.terminate_cascade import cascade_terminate
    from procedo.events.domain import DomainEvent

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
