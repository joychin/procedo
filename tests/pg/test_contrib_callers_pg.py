"""预置调用器 ``sql_execute`` 在真 PostgreSQL 上的列值归一（同步异步收口 review P2-2 的证据面）。

来源：三批落地后的全量评审——``sql_execute`` 把 ``result.mappings()`` 原样写进实例变量，
SQLite 驱动只给 int / float / str 测不出问题；PostgreSQL 的 NUMERIC / TIMESTAMP / UUID /
BYTEA 回来是 Decimal / datetime / UUID / bytes，实例变量是 JSON 列，flush 时报
``not JSON serializable``。SQLite 侧用假驱动钉了归一规则（``tests/test_contrib_callers.py``），
这里用真 PG 验证两件事：驱动确实给这些类型；归一后能经 ``write_to`` 落进流程实例变量。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine as SaEngine

from procedo.api import FlowBuilder, ProcessEngine
from procedo.contrib.callers import sql_execute

pytestmark = pytest.mark.needs_postgres

ROW_ID = "0f8e2d3c-4b5a-4968-8777-66554433aabb"


@pytest.fixture()
def ledger(pg_clean: str) -> Iterator[SaEngine]:
    """宿主侧目标库：一张带 PG 特有列类型的表，并先证明驱动回的就是那些 Python 类型。"""
    target = create_engine(pg_clean)
    with target.begin() as conn:
        conn.execute(
            text(
                "create table ledger (id uuid primary key, amount numeric(12,2), qty numeric, "
                "paid_at timestamp, day date, blob bytea, note text)"
            )
        )
        conn.execute(
            text(
                "insert into ledger values (:id, 12.50, 3, '2026-01-02 03:04:05', '2026-01-02', "
                ":blob, NULL)"
            ),
            {"id": ROW_ID, "blob": b"ok"},
        )
    with target.connect() as conn:
        row = dict(conn.execute(text("select * from ledger")).mappings().one())
    assert isinstance(row["amount"], Decimal)  # 控制组：不是 int / float，归一不是多余动作
    assert isinstance(row["qty"], Decimal)
    assert isinstance(row["paid_at"], datetime)
    assert isinstance(row["id"], UUID)
    assert isinstance(row["blob"], bytes)
    try:
        yield target
    finally:
        target.dispose()


def test_sql_execute_pg_column_types_land_in_instance_variable(
    pg_engine: ProcessEngine, ledger: SaEngine
):
    pg_engine.register_handler("sql_execute", sql_execute(ledger))
    pg_engine.repository.deploy(
        FlowBuilder("pg_types")
        .start()
        .service_task(
            "load",
            action="sql_execute",
            params={
                "sql": "select * from ledger where id = :id",
                "params": {"id": ROW_ID},
                "write_to": "db",
            },
        )
        .end()
        .connect("start", "load")
        .connect("load", "end")
        .build()
    )
    iid = pg_engine.runtime.start_process("pg_types", start_user="u0")
    assert pg_engine.runtime.get_instance(iid).state == "completed"
    assert pg_engine.runtime.variables_of(iid)["db"] == {
        "rows": [
            {
                "id": ROW_ID,
                "amount": 12.5,
                "qty": 3,
                "paid_at": "2026-01-02T03:04:05",
                "day": "2026-01-02",
                "blob": "ok",
                "note": None,
            }
        ],
        "rowcount": 1,
    }
