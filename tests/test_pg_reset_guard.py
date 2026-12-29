"""PROCEDO_TEST_PG_URL 的 schema 重置护栏（全仓 review 2026-12-28 P0-5）。

修前 `pg_clean` 对 `PROCEDO_TEST_PG_URL` 指向的任何库执行
`DROP SCHEMA public CASCADE`——变量指错（或指向共享开发库）即整库 schema
被删。护栏：库名不含 test 时必须显式 `PROCEDO_TEST_PG_RESET_SCHEMA=1`
才允许重置；docker 起的一次性容器不受此限（由夹具自建自删）。
"""

from __future__ import annotations

from tests.pg.pg_guard import reset_allowed


def test_non_test_database_requires_explicit_opt_in() -> None:
    assert reset_allowed("postgresql+psycopg://u:p@h:5432/prod", opt_in=False) is False
    assert reset_allowed("postgresql+psycopg://u:p@h:5432/postgres", opt_in=False) is False


def test_test_database_and_opt_in_are_allowed() -> None:
    assert reset_allowed("postgresql+psycopg://u:p@h:5432/procedo_test", opt_in=False) is True
    assert reset_allowed("postgresql+psycopg://u:p@h:5432/flowtest_x", opt_in=False) is True
    assert reset_allowed("postgresql+psycopg://u:p@h:5432/prod", opt_in=True) is True


def test_malformed_url_is_refused() -> None:
    assert reset_allowed("not-a-url", opt_in=False) is False
