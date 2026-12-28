"""命令内嵌套调用的执行单元（2026-12-28 修复后复查 R1）。

命令内（handler、声明式钩子）再调引擎写接口＝一个独立的原子单元：外层命令
已经写过（SQLite 连接在事务中；PostgreSQL 恒是）时，嵌套调用包在存档点里
执行——失败只回滚这次调用（外层可以捕获异常后继续），事件缓冲截掉回滚区间，
嵌套触及的实例记入命令的延迟故障单清单，由命令管线在外层提交后独立事务
落库（外层整体失败时只记外层错误，与命令外直接调用的口径一致）。

SQLite 特例：外层命令尚未写过任何数据时（典型是引擎内部开头的只读嵌套，
如 start_process 里的定义查询），不开存档点——一旦 BEGIN/SAVEPOINT 就会
持有读快照，WAL 下并发写者一提交，外层随后的写即 SQLITE_BUSY_SNAPSHOT
（实证：并发同幂等键竞态测试四线程全挂）。这类嵌套照旧直接跑在外层上下文
里（只读无副作用；handler 侧此时外层必已写过实例/令牌行）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, TypeVar

from flowork.engine.errors import EngineExecutionError
from flowork.persistence.savepoint import savepoint

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from flowork.engine.ops import CommandContext

__all__ = ["run_nested"]

T = TypeVar("T")


def _in_dbapi_transaction(session: Session) -> bool:
    """SQLite：连接是否已在事务中（外层已写过）；其它方言恒真（PG 有真实事务）。"""
    connection = session.connection()
    if connection.dialect.name != "sqlite":
        return True
    proxied = connection.connection
    dbapi = proxied.dbapi_connection if proxied is not None else None
    return bool(getattr(dbapi, "in_transaction", True))


def run_nested(ctx: CommandContext, command: Callable[[CommandContext], T]) -> T:
    """在已激活的外层命令里运行一次嵌套命令。"""
    if not _in_dbapi_transaction(ctx.session):
        # 外层尚未写入：直接跑（见模块说明，不碰事务/快照）
        return command(ctx)
    before_touched = set(ctx.instances_touched)
    events_start = len(ctx.events)
    try:
        with savepoint(ctx.session):
            return command(ctx)
    except BaseException as error:
        # 回滚区间内追加的事件不落 outbox（对应行已回滚，事件不能先行）
        del ctx.events[events_start:]
        if isinstance(error, EngineExecutionError):
            touched = sorted(ctx.instances_touched - before_touched)
            if touched:
                ctx.deferred_incidents.append((touched, error))
        raise
