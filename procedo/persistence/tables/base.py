"""共享 SQLAlchemy Declarative Base 与默认时间戳函数（不 import 任何表模块）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import DeclarativeBase

from procedo.clock import utc_now


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return utc_now()
