"""jobs 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class JobRow(Base):
    """定时/异步任务（timer / async / dead-letter 三级，含重试与退避）。"""

    __tablename__ = "wf_job"
    __table_args__ = (Index("ix_job_state_run_at", "state", "run_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_type: Mapped[str] = mapped_column(String(16), default="timer")
    state: Mapped[str] = mapped_column(String(16), default="scheduled")
    run_at: Mapped[datetime] = mapped_column(DateTime)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    instance_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_error: Mapped[str] = mapped_column(Text, default="")
    # 外部 worker 领取-汇报——租约期内他人不可领；到期可重领
    worker_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    job_kind: Mapped[str] = mapped_column(String(16), default="timer")  # timer/async/worker
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
