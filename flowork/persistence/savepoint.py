"""SQLite 上可靠的存档点（SAVEPOINT）。

pysqlite 的驱动默认事务模式只在首个 DML 前隐式 BEGIN：外层命令若在此之前
只做过查询，``Session.begin_nested()`` 发出的 SAVEPOINT 落在一个「还没有事务」
的连接上——RELEASE（最外层存档点）时 SQLite 直接提交整个事务，嵌套的写入
被提前落库，外层随后失败也回滚不掉（2026-12-28 修复后复查 R1 实证，内存库
与文件库同）。本模块在开存档点前按需补一句 BEGIN（仅 SQLite，且仅驱动报告
未在事务中时），使存档点始终落在真实事务里。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

__all__ = ["savepoint"]


@contextmanager
def savepoint(session: Session) -> Iterator[None]:
    """进入一个可独立回滚的存档点（失败回滚到此处，外层事务继续）。"""
    connection = session.connection()
    if connection.dialect.name == "sqlite":
        proxied = connection.connection
        dbapi = proxied.dbapi_connection if proxied is not None else None
        # sqlite3.Connection.in_transaction（pysqlite 专有；非 sqlite 驱动不走此分支）
        if getattr(dbapi, "in_transaction", True) is False:
            connection.exec_driver_sql("BEGIN")
    with session.begin_nested():
        yield
