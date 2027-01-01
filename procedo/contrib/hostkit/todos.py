"""待办 / 已办查询组合（引擎面知识：assigned ∪ claimable、池内口径、撤回可否）。"""

from __future__ import annotations

from procedo.api import InstanceInfo, InstanceNotFoundError, ProcessEngine, TaskInfo
from procedo.contrib.hostkit.guard import same_person
from procedo.contrib.hostkit.models import DoneItem, TodoItem

__all__ = ["done_list", "todo_list"]


def _instance_facts(engine: ProcessEngine, instance_ids: set[str]) -> dict[str, InstanceInfo]:
    """按实例取业务事实（business_key / 发起人 / 状态）。

    列表展示需要单号与发起人；实例按主键单查（N＝不同实例数，通常远小于全量），
    查无静默跳过——单行数据异常不该让整页列表崩。
    """
    facts: dict[str, InstanceInfo] = {}
    for instance_id in instance_ids:
        try:
            facts[instance_id] = engine.runtime.get_instance(instance_id)
        except InstanceNotFoundError:
            continue
    return facts


def _todo(task: TaskInfo, *, claimable: bool, facts: dict[str, InstanceInfo]) -> TodoItem:
    instance = facts.get(task.instance_id)
    return TodoItem(
        task_id=task.id,
        instance_id=task.instance_id,
        activity_code=task.activity_code,
        name=task.name,
        task_type=task.task_type,
        assignee=task.assignee,
        available_actions=list(task.available_actions),
        claimable=claimable,
        priority=task.priority,
        due_at=task.due_at,
        created_at=task.created_at,
        instance_state=instance.state if instance is not None else "",
        business_key=(instance.business_key or "") if instance is not None else "",
        start_user=instance.start_user if instance is not None else "",
    )


def todo_list(engine: ProcessEngine, user: str, *, limit: int | None = None) -> list[TodoItem]:
    """某人的待办：assigned ∪ claimable（按 task_id 去重）。

    池内口径：``list_tasks(candidate=)`` 默认含**已被他人认领**的任务，必须显式
    ``assignee=""``（尚未认领）才是「仍在池内」——全仓 review 2026-12-28 T5。
    """
    assigned = engine.task.list_tasks(assignee=user, limit=limit)
    pool = engine.task.list_tasks(candidate=user, assignee="", limit=limit)
    facts = _instance_facts(engine, {task.instance_id for task in [*assigned, *pool]})
    items = [_todo(task, claimable=False, facts=facts) for task in assigned]
    seen = {item.task_id for item in items}
    items.extend(_todo(task, claimable=True, facts=facts) for task in pool if task.id not in seen)
    return items


def done_list(engine: ProcessEngine, user: str, *, limit: int = 200) -> list[DoneItem]:
    """某人的已办（最近优先），带「这一票现在还能不能撤」。

    ``withdrawable`` 只看**行级事实**：审批类 + agree + 本人经办 + 该票未撤过
    （撤回追加 ``outcome="withdrawn"`` 行、不改原票，一票一撤）。实例级（暂停 /
    挂起 / 终态）与「下游重跑」的后果仍由引擎 ``withdraw`` 判定，hostkit 不替
    引擎预判——撤回是非直线路径，宿主负责「谁有权撤」与外部副作用的幂等补偿。
    """
    rows = engine.history.task_history(assignee=user, limit=limit)
    withdrawn = {row.task_id for row in rows if row.outcome == "withdrawn"}
    facts = _instance_facts(engine, {row.instance_id for row in rows})
    return [
        DoneItem(
            history_id=row.id,
            task_id=row.task_id,
            instance_id=row.instance_id,
            activity_code=row.activity_code,
            name=row.name,
            assignee=row.assignee,
            task_type=row.task_type,
            outcome=row.outcome,
            comment=row.comment,
            acted_by=row.acted_by,
            at=row.created_at,
            withdrawable=(
                row.outcome == "agree"
                and row.task_type == "approval"
                and same_person(row.acted_by, user)
                and row.task_id not in withdrawn
            ),
            business_key=(facts[row.instance_id].business_key or "")
            if row.instance_id in facts
            else "",
            start_user=facts[row.instance_id].start_user if row.instance_id in facts else "",
        )
        for row in rows
    ]
