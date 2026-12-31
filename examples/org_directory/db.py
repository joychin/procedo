"""示例目录的轻量数据库装配：建引擎、开 pragma、自建 6 张目录表。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from .store import DirectoryStore

__all__ = ["open_directory"]


def _apply_sqlite_pragmas(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn: Any, _record: Any) -> None:
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()


def open_directory(url: str = "sqlite:///:memory:") -> DirectoryStore:
    """打开一个独立目录库并返回 ``DirectoryStore``（自动建目录表）。

    参数既可是 SQLAlchemy URL（如 ``sqlite:////tmp/org.db``），也可是裸文件路径。
    仅面向示例与本地单机使用（不含内核持久化的连接存活/锁超时守卫）；
    要与引擎同事务共享连接请用 ``DirectoryStore(engine.session_factory)``。
    """
    if "://" not in url:
        url = f"sqlite:///{url}"
    kwargs: dict[str, Any] = {"future": True}
    if url in ("sqlite:///:memory:", "sqlite://"):
        kwargs.update(poolclass=StaticPool, connect_args={"check_same_thread": False})
    engine = create_engine(url, **kwargs)
    _apply_sqlite_pragmas(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    return DirectoryStore(factory)
