"""tokens 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class TokenRow(Base):
    """令牌：一次节点激活产生一条，状态只前进。"""

    __tablename__ = "wf_token"
    __table_args__ = (Index("ix_token_instance", "instance_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36))
    token_no: Mapped[int] = mapped_column(Integer)  # 实例内自增
    activity_code: Mapped[str] = mapped_column(String(100))
    source_activity_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="unfinished")
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    approve_count: Mapped[int] = mapped_column(Integer, default=0)
    disapprove_count: Mapped[int] = mapped_column(Integer, default=0)
    reject_flag: Mapped[bool] = mapped_column(Boolean, default=False)  # 驳回产生
    approval_exit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    manual_participants: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSON), default=dict
    )
    serial_roster: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)  # 串行席位快照
    # 撤回重建继承计数基数的来源令牌（并行会签完结后撤回）；NULL＝未继承
    count_base_token_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
