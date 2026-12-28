"""数据库装配：engine、会话工厂、建表。"""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from flowork.persistence.orm import Base


class _ConnectionLease:
    """一次连接借出的租约：借了就还，且只还一次。

    两条归还路径都调 ``release``：正常归还（池 reset 事件——每次连接归还
    恰好触发一次，嵌套会话各自一条）与记录被 GC（分离/异常路径）——重复调用
    是空操作。
    """

    __slots__ = ("_alive", "_guard")

    def __init__(self, guard: _ConnectionGuard) -> None:
        self._guard = guard
        self._alive = True

    def release(self) -> None:
        if not self._alive:
            return
        self._alive = False
        self._guard.release()

    def __del__(self) -> None:  # GC 归还兜底：会话/记录被回收时解锁
        with contextlib.suppress(Exception):
            self.release()


class _ConnectionGuard:
    """内存库单连接的跨线程串行化（计数租约）。

    StaticPool 把唯一一条 DBAPI 连接交给所有会话：并发命令的事务会在同一
    条连接上交错——一条只读命令的提交会把另一个线程写到一半的事务一并
    持久化（失败的命令被部分提交：已办留痕、任务消失、流程卡死）。本守卫
    使「持连接＝持同步锁」：事务互斥、跨线程排队、同线程嵌套会话逐层计数。

    注意：acquire 绝不抛错（阻塞等待）——在池的 checkout 事件里抛异常会让
    池作废共享连接，:memory: 下次 checkout 会拿到**全新空库**（schema 与
    数据凭空消失，实测）。钩子长阻塞会让其他线程排队等待，这是内存库的
    诚实代价；多线程/长事务宿主请用文件库或 PostgreSQL。
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._owner: int | None = None
        self._depth = 0

    def acquire(self) -> _ConnectionLease:
        ident = threading.get_ident()
        with self._condition:
            if self._owner == ident:
                self._depth += 1  # 同线程嵌套借出（故障单记录等场景）
            else:
                while self._owner is not None:
                    self._condition.wait()
                self._owner = ident
                self._depth = 1
        return _ConnectionLease(self)

    def release(self) -> None:
        with self._condition:
            if self._depth == 0:  # 重复归还：空操作
                return
            self._depth -= 1
            if self._depth == 0:
                self._owner = None
                self._condition.notify_all()


def _serialize_memory_engine(engine: Engine) -> None:
    """把内存库池的借出/归还绑成计数租约（见 _ConnectionGuard）。

    第三十二轮重做：修前用 RLock + checkin/reset 双事件释放——一次借出会
    触发两次放锁（计数提前归零：嵌套会话还在用连接时另一线程就能进来，
    串行化失效），且 RLock 在属主线程死亡后不会自动释放（异常路径挂死他人）。
    现按 record.info 里的租约栈逐层借还：checkout 压入、reset 弹出（实测
    每次归还恰好一次 reset；checkin 只在 fairy 引用归零时触发，嵌套下与
    checkout 不对称——绑 checkin 会让嵌套泄漏、绑 checkin+reset 又会让单层
    提前放锁，正是修前的病根）。记录被 GC 时由租约 __del__ 兜底。
    """
    guard = _ConnectionGuard()

    @event.listens_for(engine.pool, "checkout")
    def _acquire(_dbapi: Any, record: Any, _proxy: Any) -> None:
        record.info.setdefault("flowork_guard_leases", []).append(guard.acquire())

    @event.listens_for(engine.pool, "reset")
    def _release_on_reset(_dbapi: Any, record: Any, _agent: Any) -> None:
        leases = record.info.get("flowork_guard_leases") or []
        if leases:
            leases.pop().release()


def create_db_engine(url: str, *, pool_size: int = 5, max_overflow: int = 10) -> Engine:
    """创建数据库引擎（SQLite 默认开启外键与 WAL）。

    内存 SQLite 用 StaticPool：所有连接共享同一个内存库（否则每连接各一份
    空库，跨线程/跨会话不可见——幂等并发等场景的隐性坑）。共享的代价是
    单连接：并发事务会互相交错，故挂连接守卫做事务级串行化（跨线程排队、
    同线程可重入）——多线程重负载请用文件库或 PostgreSQL。
    """
    if url.endswith(":memory:") or "mode=memory" in url:
        engine = create_engine(
            url, future=True, poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        _serialize_memory_engine(engine)
    else:
        # 非内存库（PG 等）：pre_ping 防防火墙掐断的陈旧连接在下次借出时炸；
        # 池参数经 EngineConfig.pool_size/max_overflow 透传（REST 同步处理器
        # 跑在线程池里，缺省 5+10 对高并发偏小，宿主可调）
        engine = create_engine(
            url,
            future=True,
            pool_pre_ping=True,
            pool_size=pool_size,
            max_overflow=max_overflow,
        )
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragma(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def file_url(path: str | Path) -> str:
    return f"sqlite:///{Path(path)}"


def url_from_value(value: str | Path) -> str:
    """路径或完整 URL 归一。

    值含 ``://`` 视为完整 SQLAlchemy 连接串原样返回（如
    ``postgresql+psycopg://user:pw@host/db``），否则按 SQLite 文件路径包装。
    ``resolve_db_url`` 与 migrations/env.py 共用本件，契约单源。
    """
    text = str(value)
    if "://" in text:
        return text
    return file_url(text)


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


__all__ = [
    "Session",
    "create_db_engine",
    "create_schema",
    "file_url",
    "session_factory",
    "url_from_value",
]
