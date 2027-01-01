"""证据三面聚合（已办 / 路由决策 / 事件）——审计页与 IM 详情共用。"""

from __future__ import annotations

from datetime import datetime

from procedo.api import ProcessEngine
from procedo.contrib.hostkit.models import EventItem, EvidenceView, HistoryItem, RouteItem

__all__ = ["evidence"]


def _iso(moment: datetime | None) -> str:
    return moment.isoformat() if moment is not None else ""


def evidence(engine: ProcessEngine, instance_id: str) -> EvidenceView:
    """实例证据三面；实例查无抛 ``InstanceNotFoundError``（映射 404）。

    取全量（``limit=None``）：证据面是审计用途，200 条硬顶会让长实例静默截断。
    路由决策带时刻与来源节点（审计表按「当时为什么走这条线」可解释）；
    已办带 ``task_type``（表决行只认审批类 + agree/reject）。
    """
    instance = engine.runtime.get_instance(instance_id)
    return EvidenceView(
        state=instance.state,
        task_history=[
            HistoryItem(
                node=row.activity_code,
                assignee=row.assignee,
                outcome=row.outcome,
                comment=row.comment,
                at=_iso(row.created_at),
                task_id=row.task_id,
                acted_by=row.acted_by,
                task_type=row.task_type,
            )
            for row in engine.history.task_history(instance_id=instance_id, limit=None)
        ],
        route_decisions=[
            RouteItem(
                edges=list(row.edges),
                selected=list(row.selected),
                at=_iso(row.created_at),
                source=row.source_activity,
                mode=row.mode,
            )
            for row in engine.history.route_decisions(instance_id)
        ],
        events=[
            EventItem(name=row.event_name, at=_iso(row.occurred_at))
            for row in engine.history.events(instance_id=instance_id, limit=None)
        ],
    )
