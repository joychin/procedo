"""串行会签席位快照维护与撤回后缀解析（纯数据/查询助手，无 kind 判断）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from procedo.persistence.orm import TaskHistoryRow

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.participants.resolver import ParticipantResolution
    from procedo.persistence.orm import TokenRow

__all__ = [
    "append_serial_seats",
    "replace_serial_seat",
    "serial_roster_of",
    "serial_suffix_for",
    "sync_transfer_serial_seat",
]


def append_serial_seats(token: TokenRow, users: list[str]) -> None:
    """加签后同步串行席位快照（若令牌已启用快照）。"""
    if token.serial_roster is None:
        return
    merged = list(token.serial_roster)
    for user in users:
        if user not in merged:
            merged.append(user)
    token.serial_roster = merged


def sync_transfer_serial_seat(
    session: Session, token_id: str, old_user: str, new_user: str
) -> None:
    """按令牌 id 同步转办席位（令牌不存在时静默忽略）。"""
    from procedo.persistence.orm import TokenRow

    token = session.get(TokenRow, token_id)
    if token is not None:
        replace_serial_seat(token, old_user, new_user)


def replace_serial_seat(token: TokenRow, old_user: str, new_user: str) -> None:
    """转办后同步串行席位快照：席位由被转办人继承。"""
    from procedo.tasks.candidates import person_key

    if token.serial_roster is None:
        return
    old_key = person_key(old_user)
    updated: list[str] = []
    for seat in token.serial_roster:
        candidate = new_user if person_key(seat) == old_key else seat
        if candidate not in updated:
            updated.append(candidate)
    token.serial_roster = updated


def serial_roster_of(
    session: Session,
    token: TokenRow,
    *,
    resolution: ParticipantResolution,
) -> list[str]:
    """取令牌有序席位：优先 serial_roster；存量无快照时按已办历史+现时名单回填。

    已办历史顺序从本令牌的审批类非取消行（含 transfer 消耗的座位）还原；尚未办的人
    接在当前解析名单之后。转办到第三方的人名以实际办理/转办历史保持顺序稳定。
    """
    if token.serial_roster is not None:
        return list(token.serial_roster)
    fallback = list(dict.fromkeys([*resolution.todo, *resolution.skipped]))
    handled = list(
        session.scalars(
            select(TaskHistoryRow)
            .where(
                TaskHistoryRow.token_id == token.id,
                TaskHistoryRow.task_type == "approval",
                TaskHistoryRow.outcome != "cancelled",
            )
            .order_by(TaskHistoryRow.created_at, TaskHistoryRow.id)
        )
    )
    ordered: list[str] = []
    for row in handled:
        seat = row.assignee
        if seat not in ordered:
            ordered.append(seat)
    # 手动名单优先：撤回重建后的令牌 manual_participants 本身就是当轮后缀
    manual = list((token.manual_participants or {}).get(token.activity_code) or [])
    pool = manual or fallback
    for seat in pool:
        if seat not in ordered:
            ordered.append(seat)
    token.serial_roster = list(ordered)
    return ordered


def serial_suffix_for(roster: list[str], actor: str) -> list[str]:
    """定位 actor 最后一次出现的位置并返回从该位置起的后缀（含本人）。"""
    from procedo.tasks.candidates import person_key

    actor_key = person_key(actor)
    index = max(
        (i for i, seat in enumerate(roster) if person_key(seat) == actor_key),
        default=-1,
    )
    if index < 0:
        return [actor]
    return list(roster[index:])
