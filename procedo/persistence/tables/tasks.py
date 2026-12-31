"""tasks 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class TaskRow(Base):
    """待办任务（活表）。"""

    __tablename__ = "wf_task"
    __table_args__ = (
        Index("ix_task_instance", "instance_id"),
        Index("ix_task_assignee", "assignee"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36))
    token_id: Mapped[str] = mapped_column(String(36))
    activity_code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200), default="")
    assignee: Mapped[str] = mapped_column(String(64))
    task_type: Mapped[str] = mapped_column(String(16), default="approval")  # approval/assist(M3)
    state: Mapped[str] = mapped_column(String(16), default="ready")  # ready/completed/cancelled
    # 审批卡片/AI 预审共用载荷
    context_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    root_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # 加签链(M3)
    # priority 0–100（小→大＝低→高）默认 50；due_at＝首条
    # deadline 到期时刻物化（due_before 过滤与排序用）
    priority: Mapped[int] = mapped_column(Integer, default=50)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class TaskHistoryRow(Base):
    """已办（append-only：只插入，永不修改；驳回复活 = 新任务 + cause_token_id）。"""

    __tablename__ = "wf_task_history"
    __table_args__ = (
        Index("ix_history_instance", "instance_id"),
        Index("ix_history_assignee", "assignee"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36))
    instance_id: Mapped[str] = mapped_column(String(36))
    token_id: Mapped[str] = mapped_column(String(36))
    activity_code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200), default="")
    assignee: Mapped[str] = mapped_column(String(64))
    task_type: Mapped[str] = mapped_column(String(16), default="approval")
    outcome: Mapped[str] = mapped_column(String(16))  # agree/reject/transfer/auto_pass/withdrawn
    comment: Mapped[str] = mapped_column(Text, default="")
    context_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    cause_token_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    acted_by: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cost_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 身份快照——完成事务内经目录端口原样定格（JSON 袋 4KB 上限，内核不解析）
    actor_context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class CcItemRow(Base):
    """传阅件（另提供已读接口）。"""

    __tablename__ = "wf_cc_task"
    __table_args__ = (Index("ix_cc_instance", "instance_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36))
    activity_code: Mapped[str] = mapped_column(String(100))
    recipient: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200), default="")
    context_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class IdentityLinkRow(Base):
    """任务与人的关联（assignee/candidate；M3 认领语义）。"""

    __tablename__ = "wf_identity_link"
    __table_args__ = (Index("ix_identity_task", "task_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(64))
    link_type: Mapped[str] = mapped_column(String(16), default="candidate")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
