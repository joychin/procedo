"""命令内会话作用域（内存库单连接的正确性前提）。

命令持有会话期间，同线程内的只读子系统（目录等）必须复用该会话，而不是
另开会话：StaticPool 单连接下，另开会话关闭时的 ROLLBACK 会把外层已 flush
未提交的行一并抹掉（全仓 review 2026-12-28 B10：手册推荐的
`ProcessEngine()` + `DirectoryStore(engine.session_factory)` 装配启动即
LockConflictError）。作用域按引擎身份隔离；命令结束即恢复。
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

__all__ = ["active_session_for", "bind_active_session", "reset_active_session"]

_ACTIVE: ContextVar[tuple[Any, Session] | None] = ContextVar("flowork_active_session", default=None)


def bind_active_session(engine: Any, session: Session) -> Any:
    """命令开始时绑定（返回 reset token）。"""
    return _ACTIVE.set((engine, session))


def reset_active_session(token: Any) -> None:
    """命令结束（含失败/回滚）后恢复。"""
    _ACTIVE.reset(token)


def active_session_for(engine: Any) -> Session | None:
    """该引擎当前命令的会话；不在命令内/不是同一连接目标 → None。

    ``engine`` 可以是 ProcessEngine（按身份比）或 SQLAlchemy Engine/连接
    （按会话实际 bind 比）——目录侧拿的是 ``factory.kw["bind"]``。
    """
    current = _ACTIVE.get()
    if current is None:
        return None
    if current[0] is engine:
        return current[1]
    session = current[1]
    try:
        if session.get_bind() is engine:
            return session
    except Exception:  # 会话已关闭/无 bind：视为不匹配
        return None
    return None
