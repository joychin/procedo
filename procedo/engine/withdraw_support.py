"""撤回的下游闸门与重建令牌并入（撤回面拆出件，入口 engine.task.withdraw 不变）。

闸门：本节点下游已有进展则拒绝撤回（改用驳回）。
并入：原令牌已完结、节点上已有撤回重建的在办令牌时，后来的撤回并入该令牌，
不再另建一张——否则一个顺序节点上两张在办令牌，先办结的一张把流程推向下流，
另一张留在原地，之后被跳过/驳回时下游被二次激活，实例完成时残留活令牌与待办。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from procedo.errors import TaskNotAvailableError
from procedo.events.domain import DomainEvent

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.node import FlowNode
    from procedo.engine.engine import ProcessEngine
    from procedo.engine.kernel import Kernel
    from procedo.engine.ops import CommandContext
    from procedo.persistence.orm import ProcessInstanceRow, TaskHistoryRow, TaskRow, TokenRow

__all__ = ["assert_downstream_idle", "join_rebuilt_token", "live_rebuilt_token"]


def assert_downstream_idle(
    engine: ProcessEngine, ctx: CommandContext, instance: ProcessInstanceRow, activity_code: str
) -> None:
    """撤回下游闸门。

    本节点正向可达的下游已有**进展** → 拒绝撤回（提示改用驳回）——
    否则撤回等于一次没有驳回留痕的隐式整体驳回，或让下游把已发生的
    对外动作重做一遍。进展判据两条：
    ① 下游存在表决行（表决行口径——协办/咨询/自动
    通过不算进展）；
    ② 下游存在已完结令牌，且其节点行为**未声明** replay_safe。判据②是
    白名单：只有 start/end/branch/cc_task 这类穿透型节点的即时完结不拦
    （pilot leave 实证：branch 即刻完结曾误拦）；人工办理、子流程、系统
    动作、等待已完结一律拦——重走会二次付款、重新等待已消费的回调。
    缺省拦＝新节点类型落在安全一侧。判据保守方向：不评条件，未命中
    分支上的进展同样拦截。
    """
    from sqlalchemy import select

    from procedo.definitions.graph import downstream_basin
    from procedo.tasks.vote import vote_criteria

    kernel = engine.kernel_for(ctx)
    definition = kernel.definition_of(ctx.session, instance)
    downstream = downstream_basin(definition, activity_code) - {activity_code}
    if not downstream:
        return
    from procedo.persistence.orm import TaskHistoryRow as _History
    from procedo.runtime.lifecycle import TokenState as _State

    progressed: list[str] = []
    codes = tuple(downstream)
    for row in ctx.session.scalars(
        select(_History).where(
            _History.instance_id == instance.id,
            _History.activity_code.in_(codes),
            *vote_criteria(),
        )
    ):
        progressed.append(f"节点 {row.activity_code} 由 {row.assignee} 办理（{row.outcome}）")
    if not progressed:
        for token in kernel.tokens(ctx.session, instance.id):
            if token.state != _State.FINISHED.value or token.activity_code not in codes:
                continue
            node = definition.node(token.activity_code)
            if node is None:
                continue
            behavior_cls = kernel.registry.behavior_cls(node.kind)
            if not getattr(behavior_cls, "replay_safe", False):
                progressed.append(f"节点 {token.activity_code} 已完结（重走有副作用）")
    if progressed:
        raise TaskNotAvailableError(
            "下游已办理或已执行，不可撤回；请使用驳回（已产生进展："
            + "；".join(progressed[:3])
            + "）"
        )


def live_rebuilt_token(session: Session, instance_id: str, activity_code: str) -> TokenRow | None:
    """节点上撤回重建的在办令牌（无来源节点、非驳回复活）；没有则 None。"""
    from sqlalchemy import select

    from procedo.persistence.orm import TokenRow
    from procedo.runtime.lifecycle import TokenState

    for row in session.scalars(
        select(TokenRow)
        .where(TokenRow.instance_id == instance_id, TokenRow.activity_code == activity_code)
        .order_by(TokenRow.token_no)
    ):
        if (
            row.state == TokenState.UNFINISHED.value
            and row.source_activity_code is None
            and not row.reject_flag
        ):
            return row
    return None


def join_rebuilt_token(
    kernel: Kernel,
    ctx: CommandContext,
    instance: ProcessInstanceRow,
    token: TokenRow,
    node: FlowNode,
    history: TaskHistoryRow,
    *,
    actor: str,
    comment: str,
) -> TaskRow:
    """把撤回人的重建待办挂到节点上已有的重建令牌：新增一席（名单与应到人数同步）。"""
    from procedo.tasks.deadlines import carry_deadline_jobs_of

    token.item_count += 1
    manual = dict(token.manual_participants or {})
    names = list(manual.get(node.code, []))
    if history.assignee not in names:
        names.append(history.assignee)
    manual[node.code] = names
    token.manual_participants = manual
    new_task = kernel.create_task(
        ctx.session, instance, token, node, assignee=history.assignee, name=history.name
    )
    ctx.session.flush()
    # 时限随票回来：按旧任务 id 找到 Job 重绑到重建待办（与同令牌撤票同款）
    carry_deadline_jobs_of(ctx.session, history.task_id, instance.id, new_task)
    kernel.record_event(
        DomainEvent.TASK_WITHDRAWN,
        {
            "task_id": history.task_id,
            "activity_code": history.activity_code,
            "actor": actor,
            "comment": comment,
            "token_id": history.token_id,  # 被撤回的原令牌
            "vote_retracted": False,
            "new_token": token.id,  # 重建待办所挂的令牌（此处为已有令牌）
        },
        instance.id,
    )
    return new_task
