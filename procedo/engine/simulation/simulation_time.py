"""模拟虚拟时钟→引擎时钟接线。

模拟推钟此前只用于挑选到期的 virtual Job，``EngineConfig.now`` 仍是真实墙钟：
推钟后新建的定时器（超时改派/等待到时/实例时限）按墙钟算 run_at，相对模拟
世界「现在」是过去时刻——靠 5 秒容差与按分钟推钟兜住，语义不干净；
「推钟 → 办任务（新建超时）→ 再推钟」长序列的到期顺序会与真实部署不一致。
本模块把虚拟时刻接到引擎时钟：ContextVar 感知的 now 包装，只在执行模拟命令
的上下文里生效（同一线程；其它线程/请求读到的仍是原时钟）。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine

__all__ = ["simulation_virtual_clock", "sync_virtual_now"]

# 当前上下文里的虚拟时刻（None＝不在模拟驱动中，读到原时钟）
_NOW: ContextVar[datetime | None] = ContextVar("procedo_simulation_now", default=None)


def sync_virtual_now(moment: datetime) -> None:
    """推进当前上下文的虚拟时刻（step_virtual_clock 每次算出新时刻后调用）。

    不在虚拟时钟上下文内时只是更新上下文变量，没有消费者——无副作用。
    """
    _NOW.set(moment)


@contextmanager
def simulation_virtual_clock(engine: ProcessEngine, start: datetime) -> Iterator[None]:
    """把 engine.config.now 接到虚拟时钟（退出还原；重入时只还原到外层包装）。"""
    token = _NOW.set(start)
    original = engine.config.now

    def aware() -> datetime:
        moment = _NOW.get()
        return moment if moment is not None else original()

    engine.config.now = aware
    try:
        yield
    finally:
        engine.config.now = original
        _NOW.reset(token)
