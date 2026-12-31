"""incidents 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class IncidentRow(Base):
    """流程事件（Incident）：需运维关注的异常，修复后实例恢复。

    自 orm.py 迁入（守 300 行红线；orm.py 尾部再导出，导入面不变）。
    """

    __tablename__ = "wf_incident"
    __table_args__ = (Index("ix_incident_instance", "instance_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36))
    message: Mapped[str] = mapped_column(Text)
    error_class: Mapped[str] = mapped_column(String(100), default="")
    # 故障节点定位（错误归因帧标注；无节点作用域的故障为 NULL）——
    # skip 处置只砍该节点的令牌，靠它圈定手术范围
    activity_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="open")  # open/resolved
    resolution: Mapped[str] = mapped_column(Text, default="")  # resume/cancel/retry/skip/fail
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
