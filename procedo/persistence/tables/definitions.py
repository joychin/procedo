"""definitions 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class ProcessDefinitionRow(Base):
    """流程定义（发布后不可变：content 为模板 JSON 快照）。

    v2：版本＝code+major+revision（唯一）；draft 取消——deploy 即
    published；retired 不接新实例。breaking＝该版本是否含破坏性变更（判定依据见
    definitions/versioning.py）。content_hash 供幂等去重。
    """

    __tablename__ = "wf_process_definition"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    code: Mapped[str] = mapped_column(String(100))
    major: Mapped[int] = mapped_column(Integer, default=1)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="published")  # published/retired
    breaking: Mapped[bool] = mapped_column(Boolean, default=False)
    name: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)  # 模板 JSON
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    published_by: Mapped[str] = mapped_column(String(64), default="system")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    __table_args__ = (Index("ix_def_code_version", "code", "major", "revision", unique=True),)
