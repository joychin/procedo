"""表决行与轮次消耗行的唯一谓词（SQL 下推，全库共用，防口径漂移）。

表决行 ＝ 审批类任务（task_type=approval）且 outcome ∈ {agree, reject}，且未被撤回。
轮次消耗行（串行会签换棒专用）＝ 审批类且 outcome != "cancelled"——transfer 算消耗
但不产生新待办票，故不并入表决行；withdrawn 是独立操作行而非表决行，也不并入。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import aliased

from procedo.persistence.orm import TaskHistoryRow

__all__ = ["consumed_turn_criteria", "seat_holder_criteria", "vote_criteria"]


def _not_withdrawn() -> Any:
    withdrawn = aliased(TaskHistoryRow)
    return ~(
        select(withdrawn.id)
        .where(
            withdrawn.task_id == TaskHistoryRow.task_id,
            withdrawn.outcome == "withdrawn",
        )
        .exists()
    )


def vote_criteria() -> list[Any]:
    """有效表决行的 SQL 条件列表（供 ``.where(*vote_criteria())`` 使用）。

    排除 consult（outcome 复用 agree/reject）、transfer/auto_pass 与已被追加
    ``outcome="withdrawn"`` 行撤回的票；原 agree 行本身不修改，保留审计原貌。
    """
    return [
        TaskHistoryRow.task_type == "approval",
        TaskHistoryRow.outcome.in_(("agree", "reject")),
        _not_withdrawn(),
    ]


def seat_holder_criteria() -> list[Any]:
    """占席席位行（继承基数去重用）：审批类已表决或 auto_pass 归档席位，且未撤回。

    排除 consult/assist（不占票）、transfer（票随人走，席位归被转办人）与
    withdrawn（已撤票席位已重开给撤回人）。
    """
    return [
        TaskHistoryRow.task_type == "approval",
        TaskHistoryRow.outcome.in_(("agree", "reject", "auto_pass")),
        _not_withdrawn(),
    ]


def consumed_turn_criteria() -> list[Any]:
    """串行会签换棒的「轮次已消耗」SQL 条件列表。"""
    return [
        TaskHistoryRow.task_type == "approval",
        TaskHistoryRow.outcome != "cancelled",
    ]
