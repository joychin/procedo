"""FLOWORK_TEST_PG_URL 的 schema 重置护栏（全仓 review 2026-12-28 P0-5）。

本套件每个测试前都会 `DROP SCHEMA public CASCADE`。对 docker 自建的一次性
容器无风险；对用户传入的现成实例，必须先确认它是一次性测试库——库名含
"test" 或显式 `FLOWORK_TEST_PG_RESET_SCHEMA=1`，否则拒绝运行。
"""

from __future__ import annotations

from sqlalchemy.engine import make_url

__all__ = ["reset_allowed"]


def reset_allowed(url: str, *, opt_in: bool) -> bool:
    """该连接串是否允许执行 DROP SCHEMA（库名含 test 或显式 opt-in）。"""
    if opt_in:
        return True
    try:
        database = make_url(url).database or ""
    except Exception:
        return False
    return "test" in database.lower()
