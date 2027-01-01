"""传阅面查询组合（``cc_task`` 生成的通知件）：收件人视角 + 已读状态。

传阅件是只追加的通知（撤回重做会再发一次、旧件保留），不是待办任务：
不产生 ``available_actions``，已读由收件人显式标记（引擎 ``mark_cc_read``）。
"""

from __future__ import annotations

from datetime import datetime

from procedo.api import InstanceInfo, InstanceNotFoundError, ProcessEngine
from procedo.contrib.hostkit.models import CcItem

__all__ = ["cc_list"]


def _instance_facts(engine: ProcessEngine, instance_ids: set[str]) -> dict[str, InstanceInfo]:
    """按实例取业务事实（单号 / 发起人）；查无静默跳过。"""
    facts: dict[str, InstanceInfo] = {}
    for instance_id in instance_ids:
        try:
            facts[instance_id] = engine.runtime.get_instance(instance_id)
        except InstanceNotFoundError:
            continue
    return facts


def cc_list(engine: ProcessEngine, user: str) -> list[CcItem]:
    """某人的传阅件（新→旧）；未读在页面上高亮，已读只是状态事实。"""
    rows = engine.task.list_cc_tasks(recipient=user)
    facts = _instance_facts(engine, {row.instance_id for row in rows})
    items = [
        CcItem(
            cc_id=row.id,
            instance_id=row.instance_id,
            activity_code=row.activity_code,
            title=row.title,
            recipient=row.recipient,
            is_read=row.is_read,
            read_at=row.read_at,
            created_at=row.created_at,
            business_key=(facts[row.instance_id].business_key or "")
            if row.instance_id in facts
            else "",
            start_user=facts[row.instance_id].start_user if row.instance_id in facts else "",
        )
        for row in rows
    ]
    return sorted(items, key=lambda item: item.created_at or datetime.min, reverse=True)
