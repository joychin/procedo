"""实例级时限物化（定义顶层 ``deadline`` → ``deadline_at`` + timer job）。

发起（``start_process``）与子实例创建（call_activity 单子 / 按数据展开 MI）共用
同一条管线：只要定义声明了实例级时限，实例行就带 ``deadline_at``、timer job 入册，
到点由调度按策略收口——「同一份定义直发有时限、被调起就没时限」不成立
（对抗探索 2027-01-01 发现，此前子实例创建点零处理、静默丢弃）。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

__all__ = ["materialize_instance_deadline"]


def materialize_instance_deadline(
    ctx: Any,
    instance: Any,
    deadline: Any,
    *,
    simulated: bool,
    now: Callable[[], datetime],
) -> None:
    """按 ``after_minutes`` 折算 ``deadline_at`` 并建 timer job（``deadline`` 为 None 时不动）。"""
    if deadline is None:
        return
    import uuid as _uuid
    from datetime import timedelta

    from procedo.persistence.orm import JobRow

    instance.deadline_at = now() + timedelta(minutes=deadline.after_minutes)
    ctx.session.add(
        JobRow(
            id=_uuid.uuid4().hex,
            job_type="timer",
            # 模拟域置 virtual：真实调度器不可见，由虚拟时钟兑现
            state="virtual" if simulated else "scheduled",
            created_at=now(),  # 与 run_at 同钟
            run_at=instance.deadline_at,
            instance_id=instance.id,
            payload={
                "kind": "instance_deadline",
                "strategy": deadline.strategy.value,
            },
        )
    )
    ctx.session.flush()
