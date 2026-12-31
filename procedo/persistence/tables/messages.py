"""messages 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class MessageBufferRow(Base):
    """消息缓冲区：先到的消息在此等订阅出现；TTL 过期清理。

    message_id 全局唯一防重（消费端至多收到一次）；correlation_key
    为**求值后**的键值（CEL 求值发生在等待节点登记订阅时）。
    """

    __tablename__ = "wf_message_buffer"
    __table_args__ = (
        Index("uq_message_id", "message_id", unique=True),
        Index("ix_message_name_key", "name", "correlation_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    correlation_key: Mapped[str] = mapped_column(String(200), default="")
    message_id: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MessageSubscriptionRow(Base):
    """消息订阅行（state=open/matched/superseded；matched/superseded 永久留痕）。

    节点正常离开关闭 open 行；撤回开启新轮次时旧订阅置 superseded，
    保留历史证据但不再参与 message_id 防重，也不吞掉新轮次订阅。
    """

    __tablename__ = "wf_message_subscription"
    __table_args__ = (Index("ix_msgsub_name_key_state", "name", "correlation_key", "state"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36))
    token_id: Mapped[str] = mapped_column(String(36))
    node_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(64))
    correlation_key: Mapped[str] = mapped_column(String(200), default="")
    state: Mapped[str] = mapped_column(String(16), default="open")  # open/matched/superseded
    # 已消费的 message_id（关联时定格）——防重按 message_id 判，与 (name,key) 无关
    message_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
