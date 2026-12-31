"""instances 域表定义（统一由 ``procedo.persistence.orm`` 再导出）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _now


class ProcessInstanceRow(Base):
    """流程实例。version 为乐观锁列。"""

    __tablename__ = "wf_process_instance"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    definition_code: Mapped[str] = mapped_column(String(100))
    definition_major: Mapped[int] = mapped_column(Integer, default=1)
    definition_revision: Mapped[int] = mapped_column(Integer, default=1)
    definition_snapshot: Mapped[str] = mapped_column(Text)  # 发起时的模板 JSON（不可变）
    business_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 启动幂等键——有值时与 definition_code 联合唯一
    # （NULL 不参与唯一性，SQLite/PG 多 NULL 共存）
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="running")
    start_user: Mapped[str] = mapped_column(String(64))
    variables: Mapped[dict[str, Any]] = mapped_column(MutableDict.as_mutable(JSON), default=dict)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # 子流程
    parent_token_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)  # 乐观锁（ORM version_id）
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 实例时限——发起时物化到期时刻；mark 策略打标（流程继续跑）
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deadline_marked: Mapped[bool] = mapped_column(Boolean, default=False)
    # 模拟实例（试跑）——service_task 恒 stub、不建任务/传阅/Job、
    # 事件不投 outbox（CommandContext.suppress_events）；查询面默认隔离（可含）
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    # 多实例子流程的迭代序号（index 对齐聚合的锚；单子/非子流程为 None）
    parent_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 独立子实例（call_activity.independent=true 带出）——不参与父的撤回 / 终止级联；
    # 创建时定格，非子实例恒 False
    independent: Mapped[bool] = mapped_column(Boolean, default=False)
    # 结果信封 FlowResult{outcome, code, message, data}（流程响应契约）：结束节点求值落库，
    # completed 恒有值；cancelled/terminated/suspended/running 为 NULL
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        Index(
            "uq_instance_start_idem",
            "definition_code",
            "idempotency_key",
            unique=True,
        ),
    )
    __mapper_args__ = {"version_id_col": version}
