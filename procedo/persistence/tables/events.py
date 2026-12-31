"""events 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class EventOutboxRow(Base):
    """领域事件（outbox）：单事务内与业务变更一起落库，后续消息/UI/MCP 统一消费。

    delivered_at：消费器送达标记——None＝未送达；至少一次语义下
    送达后崩溃可能重发，消费端须按 id（CloudEvents envelope id＝本行 id）幂等。
    排序契约：``ORDER BY (occurred_at, id)`` 即
    事件全序——id 为可排序串（时间前缀+引擎 nonce+进程内计数，见
    ProcessEngine.next_event_id）；occurred_at 由命令管线统一取 ``config.now()``
    （列 default 仅兜底，正常路径不触发）。
    """

    __tablename__ = "wf_event_outbox"
    __table_args__ = (
        Index("ix_event_instance", "instance_id"),
        Index("ix_event_delivered", "delivered_at"),
        # 全序排序契约的物理承载：事件默认永久保留，全局
        # events 查询与消费器取批的 (occurred_at, id) 排序在百万行级是第一个
        # 退化点——零行为变化纯索引
        Index("ix_event_order", "occurred_at", "id"),
    )

    # 可排序唯一串（32 hex），不再是随机 UUID——同微秒平局按它定序
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_name: Mapped[str] = mapped_column(String(64))
    instance_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
