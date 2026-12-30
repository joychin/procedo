"""宿主层越权判据（引擎面知识：认领 vs 办理人的分工）。"""

from __future__ import annotations

from procedo.api import TaskInfo
from procedo.contrib.hostkit.models import Decision

__all__ = ["may_act", "same_person"]


def same_person(left: str, right: str) -> bool:
    """裸 id 与 ``user:`` 前缀互认（与内核候选判定同口径）。"""
    return left.removeprefix("user:") == right.removeprefix("user:")


def may_act(task: TaskInfo, actor: str, action: str) -> Decision:
    """宿主层越权判据（403）。**动作是否适用不在这里判**（那是引擎的 409）。

    - ``claim``：宿主不判，池内归属交给引擎候选守卫（不在池内 → 409）。
    - 已认领且办理人不是 actor → 403（不改引擎数据，任务不泄漏动作语义）。
    - 未认领（``assignee`` 空）且非 claim → 放行，让引擎答 409「先认领」
      （SKILL 契约 3：未认领 complete = 409，不是 403）。
    """
    if action == "claim":
        return Decision(allowed=True)
    if task.assignee and not same_person(task.assignee, actor):
        return Decision(allowed=False, status=403, reason="当前身份不是该任务的办理人")
    return Decision(allowed=True)
