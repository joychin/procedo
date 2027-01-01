"""任务动作表：按 (state × task_type × 认领态) 声明可用动作。

形态对齐 BPM 引擎 的 (操作 × 状态) 声明表——**不是**节点级配置（行业对拍：BPMN 无
此位置，主流引擎不做节点级动作白名单；个别 SaaS 的节点级动作白名单属孤例）。
分组借 Camunda 8 的动词切分：work＝出结果（改变令牌推进），dispatch＝改派类
（转移办理权）。本表是**引擎自己的事实面**：谁能做属宿主权限（插件），
表只回答「这个任务当前允许哪些动作」。

消费点：① ``TaskInfo.available_actions`` 服务端算完下发（主流引擎均无此面——
AI/前端拿到任务即知能做什么，三面同构受益）；② 动作入口守卫
``assert_action_allowed``（不可用 → TaskNotAvailableError）。
withdraw 不在本表：它作用于**已办历史行**而非活表任务（入口见 TaskReworkMixin，
带独立下游闸门）。
"""

from __future__ import annotations

from procedo.errors import TaskNotAvailableError
from procedo.persistence.orm import TaskRow
from procedo.runtime.lifecycle import FROZEN_INSTANCE_STATES

__all__ = ["allowed_actions", "assert_action_allowed"]

# 已认领任务的全量动作（work＝办，dispatch＝分派——Camunda 8 动词切分，
# 分组视图未消费，动作可用性以 allowed_actions 为准）
_ASSIGNED_ACTIONS = [
    "complete",
    "reject",
    "transfer",
    "assist",
    "add_countersigner",
    "consult",
    "unclaim",
]

# 咨询软挂起中被拦的动作＝入口经 _claim_task_action 咽喉的全集（含候选任务的
# claim；complete_assist/complete_consult 不经咽喉，不受持有影响）。持有判定与
# 错误文案单源在 engine/task_consult.assert_no_open_consults（守卫侧）；本集合
# 只服务「报告什么」。修前动作表对
# 咨询中的主任务照列 complete，实发 TaskNotAvailableError（409）误导消费方。
_CONSULT_HELD_BLOCKED = frozenset(_ASSIGNED_ACTIONS) | {"claim"}


def allowed_actions(
    task: TaskRow,
    *,
    consult_held: bool = False,
    instance_state: str | None = None,
    has_candidates: bool | None = None,
) -> list[str]:
    """活表任务当前可做的动作（服务端算完的「实例态×状态×类型×认领态」判定）。

    ``consult_held=True``＝该任务所在链有未交回的咨询意见：被咽喉拦截的动作
    从可用集剔除（持有中的已认领主任务收敛为空集）。持有与否由查询面经
    ``engine.task_consult.consult_held_roots`` 判定（与守卫同一谓词）。

    ``instance_state``＝任务所在实例的状态：冻结态（暂停/挂起）下入口守卫
    （``_assert_operable``）拒绝一切任务动作，动作表与守卫同判据收敛为空集——
    修前表照列 complete 而实发 TaskNotAvailableError（409），照表渲染按钮的
    消费方会让用户点到必报错的按钮。

    ``has_candidates``＝任务有没有候选关联：``False``（直接指派、转办克隆的任务）
    时不再列 ``unclaim``——没有候选池的取消认领必被拒（``None``＝不知道，照列）。
    """
    if instance_state is not None and instance_state in FROZEN_INSTANCE_STATES:
        return []
    if task.state != "ready":
        return []
    if task.task_type == "assist":
        return ["complete_assist"]  # 协办只交还意见，不参与推进
    if task.task_type == "consult":
        return ["complete_consult"]  # 咨询意见任务：只交回意见
    if task.assignee == "":
        actions: list[str] = ["claim"]  # 候选任务：先认领（complete 须 assignee 已固定）
    else:
        actions = list(_ASSIGNED_ACTIONS)
        if has_candidates is False:
            actions = [a for a in actions if a != "unclaim"]
    if consult_held:
        return [a for a in actions if a not in _CONSULT_HELD_BLOCKED]
    return actions


def assert_action_allowed(action: str, task: TaskRow) -> None:
    """动作表守卫：动作不在该任务可用集 → 领域拒绝（统一消息）。"""
    if action not in allowed_actions(task):
        raise TaskNotAvailableError(
            f"任务不可{action}（{task.state}/{task.task_type}"
            f"{'/未认领' if task.assignee == '' else ''} 不适用）：{task.id}"
        )
