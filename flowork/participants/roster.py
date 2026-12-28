"""名单管线第一步：求值 → 自动通过策略分流 → 发起人席位移交。

创建（``tasks/user_task`` 经 ``resolver``）与加签重算分母
（``engine/task_countersign_add``）共用本件——spec §5.1 的「与创建同管线」
（2026-12-28 修复后复查 K4-R）：加签修前只做「求值 + 席位移交」，漏了策略
分流：与 ``auto_pass_participated`` / ``auto_pass_previous`` 组合时，被策略
跳过的人（创建时计入分母并预投同意票、且可能持有席位移交得到的一席）在加签
时被换座/弃座，分母少 1，加签人一票即全员出口。

委托替换（delegation）不在此件：创建在 ``resolve_with_delegation`` 里叠加，
加签按需叠加——两处都对结果名单做替换+去重。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from flowork.participants.seat_handoff import hand_off_originator_seat

if TYPE_CHECKING:
    from flowork.definitions.builtin import UserTaskSpec
    from flowork.engine.context import RuntimeNodeContext
    from flowork.participants.org_directory import CoreOrgDirectory
    from flowork.participants.resolver import ParticipantResolution

__all__ = ["dedupe", "evaluated_roster"]


def dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def evaluated_roster(
    ctx: RuntimeNodeContext,
    spec: UserTaskSpec,
    functions: Mapping[str, Callable[..., object]] | None = None,
    *,
    org: CoreOrgDirectory | None = None,
) -> ParticipantResolution:
    """现时求值名单：CEL 取人 → 策略分流 → 发起人席位移交（保序去重）。"""
    from flowork.participants.resolver import ParticipantResolution, resolve_expression_list

    expressions = ([spec.assignee] if spec.assignee else []) + list(spec.assignees)
    pool = resolve_expression_list(
        ctx, expressions, label=spec.code, what="取人", functions=functions
    )
    todo, skipped = _apply_strategies(ctx, spec, pool)
    todo = hand_off_originator_seat(spec, todo, org, start_user=ctx.instance.start_user)
    return ParticipantResolution(todo=dedupe(todo), skipped=dedupe(skipped))


def _apply_strategies(
    ctx: RuntimeNodeContext, spec: UserTaskSpec, pool: list[str]
) -> tuple[list[str], list[str]]:
    """按策略把池中人员分流为 skipped（自动通过）与 todo。"""
    originator = ctx.instance.start_user
    handled_anywhere = _handled_anywhere(ctx)
    source_handlers = _handlers_of(ctx, _source_activity(ctx)) if spec.auto_pass_previous else set()

    todo: list[str] = []
    skipped: list[str] = []
    for user in pool:
        is_originator = spec.auto_pass_originator and user == originator
        is_previous = spec.auto_pass_previous and user in source_handlers
        is_participated = spec.auto_pass_participated and user in handled_anywhere
        if is_originator or is_previous or is_participated:
            skipped.append(user)
        else:
            todo.append(user)
    return todo, skipped


def _handlers_of(ctx: RuntimeNodeContext, activity_code: str) -> set[str]:
    """上一站**表决过**的人（表决行口径：协办/咨询/
    转办/自动通过都不算——跳过＝计同意票，成员资格必须严格）。"""
    from sqlalchemy import select

    from flowork.persistence.orm import TaskHistoryRow
    from flowork.tasks.vote import vote_criteria

    if not activity_code:
        return set()
    rows = ctx.session.scalars(
        select(TaskHistoryRow).where(
            TaskHistoryRow.instance_id == ctx.instance.id,
            TaskHistoryRow.activity_code == activity_code,
            *vote_criteria(),
        )
    )
    return {row.assignee for row in rows}


def _handled_anywhere(ctx: RuntimeNodeContext) -> set[str]:
    """实例内**表决过**的人（表决行口径，同 _handlers_of）。"""
    from sqlalchemy import select

    from flowork.persistence.orm import TaskHistoryRow
    from flowork.tasks.vote import vote_criteria

    rows = ctx.session.scalars(
        select(TaskHistoryRow).where(
            TaskHistoryRow.instance_id == ctx.instance.id,
            *vote_criteria(),
        )
    )
    return {row.assignee for row in rows}


def _source_activity(ctx: RuntimeNodeContext) -> str:
    return ctx.token.source_activity_code or "" if ctx.token else ""
