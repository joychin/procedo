"""目录只读会话：命令进行中复用外层会话（全仓 review 2026-12-28 B10）。

独立成模块（不挂 queries.py）避免 roles/delegation 反向 import 成环。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker

from flowork.persistence.session_scope import active_session_for

__all__ = ["read_session", "write_session"]


@contextmanager
def read_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """命令内复用当前命令会话；命令外照常开短会话。"""
    shared = active_session_for(factory.kw.get("bind"))
    if shared is not None:
        yield shared
        return
    with factory() as session:
        yield session


@contextmanager
def write_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """写操作的会话：命令内复用当前命令会话（包一层存档点，随外层提交/回滚）；
    命令外照旧独立事务。

    2026-12-28 修复后复查 R3：修前命令内做目录写另开会话——内存库下它的
    COMMIT 把外层已 flush 的行提前提交（外层失败也回滚不掉），文件库下外层
    事务持写锁、内层写会话必然 ``database is locked``。存档点保证写失败只
    回滚这次目录写，外层命令的错误处理不受影响。
    """
    shared = active_session_for(factory.kw.get("bind"))
    if shared is not None:
        from flowork.persistence.savepoint import savepoint

        with savepoint(shared):
            yield shared
        return
    with factory() as session, session.begin():
        yield session
