"""撤回支持件：同票守卫、追加 withdrawn 历史行、订阅作废与并签重建令牌。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.engine.pipeline.ops import CommandContext
    from procedo.persistence.orm import ProcessInstanceRow, TaskHistoryRow, TaskRow, TokenRow

__all__ = [
    "append_withdrawal_row",
    "apply_inherited_counts",
    "assert_source_round_current",
    "assert_vote_not_withdrawn",
    "emit_downstream_withdraw_events",
    "first_rebuilt_task",
    "join_rebuilt_token",
    "live_rebuilt_token",
    "supersede_subscriptions_of_tokens",
]


def emit_downstream_withdraw_events(
    kernel: Kernel,
    instance: ProcessInstanceRow,
    *,
    origin_activity_code: str,
    origin_task_id: str,
    target_history_id: str,
    actor: str,
    cancelled_effects: list[tuple[str, str, list[str]]],
    completed_effects: list[tuple[str, str]],
) -> None:
    """受影响下游的 node_withdrawn 事件（cancelled/completed 只述当前事实）。"""
    from procedo.events.domain import DomainEvent

    for activity_code, token_id, children in cancelled_effects:
        kernel.record_event(
            DomainEvent.NODE_WITHDRAWN,
            {
                "activity_code": activity_code,
                "token_id": token_id,
                "effect": "cancelled",
                "actor": actor,
                "target_history_id": target_history_id,
                "child_instances": children,
                "origin_activity_code": origin_activity_code,
                "origin_task_id": origin_task_id,
                "cause": "withdraw",
            },
            instance.id,
        )
    for activity_code, token_id in completed_effects:
        kernel.record_event(
            DomainEvent.NODE_WITHDRAWN,
            {
                "activity_code": activity_code,
                "token_id": token_id,
                "effect": "completed",
                "actor": actor,
                "target_history_id": target_history_id,
                "origin_activity_code": origin_activity_code,
                "origin_task_id": origin_task_id,
                "cause": "withdraw",
            },
            instance.id,
        )


def apply_inherited_counts(rebuilt: TokenRow, base: TokenRow) -> None:
    """并行会签「已完结后撤回」：重建令牌继承原轮计数基数，只重开撤回人一席。

    不继承时重建令牌 item_count=1（仅撤回人重投），绝对门槛出口
    （``task.approve_count >= 2``）永远不可达——办结即「出口不可达」挂起。
    继承后 item_count=原应办数、approve_count=原同意数-1（被撤那一票），
    其余人的票保持有效、不重办；仅原令牌经同意侧完结时由调用方触发。
    ``count_base_token_id`` 记录基数来源，供后续并签识别「票已在基数里」。
    """
    rebuilt.item_count = base.item_count
    rebuilt.approve_count = max(0, base.approve_count - 1)
    rebuilt.disapprove_count = base.disapprove_count
    rebuilt.count_base_token_id = base.id


def assert_vote_not_withdrawn(session: Session, task_id: str) -> None:
    """一票一撤守卫：查撤回历史行而非扫 outbox（模拟实例也成立）。"""
    from procedo.errors import TaskNotAvailableError
    from procedo.persistence.orm import TaskHistoryRow as _Row

    exists = session.scalars(
        select(_Row.id).where(_Row.task_id == task_id, _Row.outcome == "withdrawn").limit(1)
    ).first()
    if exists is not None:
        raise TaskNotAvailableError(f"重复撤回：任务 {task_id} 一票只可撤一次")


def append_withdrawal_row(
    session: Session,
    kernel: Kernel,
    history: TaskHistoryRow,
    *,
    actor: str,
    comment: str,
) -> TaskHistoryRow:
    """追加 outcome=withdrawn 操作记录；绝不修改原表决行。

    ``task_id`` 指向被撤回的原任务 id（与 withdraw API 的 task_id 入参一致），
    ``context_payload.target_history_id`` 指向原表决行主键 id，两者均可回溯。
    """
    from procedo.persistence.orm import TaskHistoryRow as _Row

    payload = dict(history.context_payload or {})
    payload.update(
        {
            "target_history_id": history.id,
            "withdrawn_task_id": history.task_id,
            "withdrawn_token_id": history.token_id,
        }
    )
    row = _Row(
        id=kernel.next_history_id(),
        task_id=history.task_id,
        instance_id=history.instance_id,
        token_id=history.token_id,
        activity_code=history.activity_code,
        name=history.name,
        assignee=history.assignee,
        task_type=history.task_type,
        outcome="withdrawn",
        comment=comment,
        context_payload=payload,
        cause_token_id=history.id,
        acted_by=actor,
        cost_seconds=0.0,
        created_at=kernel.config.now(),
        actor_context=kernel._actor_context_of(actor),
    )
    session.add(row)
    session.flush()
    return row


def supersede_subscriptions_of_tokens(session: Session, token_ids: list[str]) -> list[str]:
    """把受影响令牌的未关闭/已定格订阅标记 superseded；保留行作为审计证据。"""
    from procedo.persistence.orm import MessageSubscriptionRow

    if not token_ids:
        return []
    superseded: list[str] = []
    for sub in session.scalars(
        select(MessageSubscriptionRow).where(
            MessageSubscriptionRow.token_id.in_(token_ids),
            MessageSubscriptionRow.state != "superseded",
        )
    ):
        sub.state = "superseded"
        superseded.append(sub.id)
    session.flush()
    return superseded


def assert_source_round_current(
    session: Session, instance_id: str, original_token: TokenRow
) -> None:
    """仅当前有效轮可撤（F-P1-01 拍板选项 1）：拒绝跨轮撤回已被取代的旧轮票。

    源节点存在 ``token_no`` 更大的已运行/在跑轮次令牌（驳回重报、循环回边等，
    非本次原票对应的撤回重建令牌）时拒绝撤回，保证单人节点有且仅有一条活跃线。
    """
    from procedo.errors import TaskNotAvailableError
    from procedo.persistence.orm import TokenRow
    from procedo.runtime.lifecycle import TokenState

    live = (
        live_rebuilt_token(session, instance_id, original_token.activity_code)
        if original_token.state != TokenState.UNFINISHED.value
        else None
    )
    newer = session.scalars(
        select(TokenRow)
        .where(
            TokenRow.instance_id == instance_id,
            TokenRow.activity_code == original_token.activity_code,
            TokenRow.token_no > original_token.token_no,
            TokenRow.state.in_([TokenState.UNFINISHED.value, TokenState.FINISHED.value]),
        )
        .order_by(TokenRow.token_no)
    )
    for row in newer:
        if live is not None and row.id == live.id:
            continue  # 同源撤回并入既有重建令牌：不新开第二条活跃线
        if row.count_base_token_id == original_token.id:
            continue
        raise TaskNotAvailableError(
            f"该票已被源节点后续轮次取代（驳回重办/循环推进，后续令牌 #{row.token_no}），"
            f"不可跨轮撤回旧票：{original_token.activity_code}"
        )


def live_rebuilt_token(session: Session, instance_id: str, activity_code: str) -> TokenRow | None:
    """原节点当前是否存在可供并入的撤回重建令牌（手动名单、非普通驳回入口）。"""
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
    """把撤回人的重建待办挂到已有重建令牌：新增一席（事件由撤回主流程统一发一次）。"""
    from procedo.tasks.candidates import person_key
    from procedo.tasks.deadlines import carry_deadline_jobs_of

    inherited = (
        token.count_base_token_id is not None and history.token_id == token.count_base_token_id
    )
    if inherited:
        # 继承基数的令牌：被撤的票已含在基数里——席位不增、同意数减一，
        # 否则 item_count 随撤回人数膨胀，绝对门槛出口的语义被改写。
        # 必须在「已有待办直接返回」之前递减：撤票与是否补建新待办无关，
        # 早退跳过递减会把已撤的票留在基数里（随机风暴 seed=20261037 账本抓到）。
        token.approve_count = max(0, token.approve_count - 1)
        ctx.session.flush()
    for open_task in kernel.tasks(ctx.session, instance.id, token_id=token.id):
        if person_key(open_task.assignee or "") == person_key(history.assignee):
            return open_task
    if not inherited:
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
    carry_deadline_jobs_of(ctx.session, history.task_id, instance.id, new_task)
    return new_task


def first_rebuilt_task(
    kernel: Kernel, session: Session, instance_id: str, token_id: str, assignee: str
) -> TaskRow:
    """取重建令牌上的打开待办；节点立即完结未留待办时抛领域拒绝而非裸 IndexError。"""
    from procedo.errors import TaskNotAvailableError
    from procedo.tasks.candidates import person_key

    open_tasks = kernel.tasks(session, instance_id, token_id=token_id)
    for task in open_tasks:
        if person_key(task.assignee or "") == person_key(assignee):
            return task
    if open_tasks:
        return open_tasks[0]
    raise TaskNotAvailableError(
        "源节点按当前配置重新激活后未产生可办理任务（节点立即完结或被策略跳过），本次撤回未生效"
    )
