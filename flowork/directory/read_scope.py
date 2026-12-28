"""目录只读会话：命令进行中复用外层会话（全仓 review 2026-12-28 B10）。

独立成模块（不挂 queries.py）避免 roles/delegation 反向 import 成环。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker

from flowork.persistence.session_scope import active_session_for

__all__ = ["read_session"]


@contextmanager
def read_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """命令内复用当前命令会话；命令外照常开短会话。"""
    shared = active_session_for(factory.kw.get("bind"))
    if shared is not None:
        yield shared
        return
    with factory() as session:
        yield session
