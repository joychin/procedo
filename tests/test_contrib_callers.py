"""预置 service 调用器 sql_execute / http_request（2027-01-01，同步异步收口批 2）。

来源：方案 §3.3（拍板记录第 4 条四子问题 + 第二轮复核「contrib 实现例子、不做留痕」）。
定位是参考实现，这里只钉它作为例子的基本盘：参数化绑定（注入文本当值存）、凭据只从
宿主传入的 Engine / Client 来、增删改可用、HTTP 任意 URL 可用、与流程同事务时随流程
回滚、宿主默认头不被流程参数覆盖、缺 httpx 给安装提示、不发事件。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine as SaEngine

from procedo.api import (
    EngineConfig,
    EngineExecutionError,
    FlowBuilder,
    ProcessEngine,
)
from procedo.contrib.callers import http_request, sql_execute
from procedo.engine.pipeline.engine import ProcessEngine as Engine


def _target(tmp_path: Path) -> SaEngine:
    """宿主侧目标库：凭据 / 连接只在这里，流程定义里只有业务参数。"""
    engine = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    with engine.begin() as conn:
        conn.execute(text("create table orders (id integer primary key, status text)"))
    return engine


def _flow(code: str, action: str, params: dict[str, Any]) -> FlowBuilder:
    return (
        FlowBuilder(code)
        .start()
        .service_task("call", action=action, params=params)
        .end()
        .connect("start", "call")
        .connect("call", "end")
    )


def _run(engine: Engine, code: str, variables: dict[str, Any] | None = None) -> str:
    return engine.runtime.start_process(code, start_user="u0", variables=variables)


def _sql_flow(engine: Engine, code: str, params: dict[str, Any]) -> None:
    engine.repository.deploy(_flow(code, "sql_execute", params).build())


# —— sql_execute ——


def test_sql_execute_binds_params_and_writes_result(tmp_path: Path):
    """增删改可用；``:name`` 走驱动绑定；``$var`` 从实例变量取值；结果按 write_to 写回。"""
    target = _target(tmp_path)
    engine = ProcessEngine()
    try:
        engine.register_handler("sql_execute", sql_execute(target))
        _sql_flow(
            engine,
            "ins",
            {
                "sql": "insert into orders (id, status) values (:id, :status)",
                "params": {"id": "$order_id", "status": "approved"},
                "write_to": "db",
            },
        )
        iid = _run(engine, "ins", {"order_id": 7})
        assert engine.runtime.variables_of(iid)["db"] == {"rows": [], "rowcount": 1}

        _sql_flow(
            engine,
            "sel",
            {
                "sql": "select id, status from orders where status = :status",
                "params": {"status": "approved"},
                "write_to": "db",
            },
        )
        iid = _run(engine, "sel")
        assert engine.runtime.variables_of(iid)["db"] == {
            "rows": [{"id": 7, "status": "approved"}],
            "rowcount": 1,
        }

        _sql_flow(engine, "del", {"sql": "delete from orders where id = :id", "params": {"id": 7}})
        _run(engine, "del")
        with target.connect() as conn:
            assert conn.execute(text("select count(*) from orders")).scalar_one() == 0
    finally:
        engine.close()
        target.dispose()


def test_sql_execute_treats_injection_text_as_a_value(tmp_path: Path):
    """参数化绑定：注入形态的参数值只是数据，表与语句都不受影响。"""
    target = _target(tmp_path)
    engine = ProcessEngine()
    try:
        engine.register_handler("sql_execute", sql_execute(target))
        evil = "x'; drop table orders; --"
        _sql_flow(
            engine,
            "evil",
            {
                "sql": "insert into orders (id, status) values (:id, :status)",
                "params": {"id": 1, "status": "$evil"},
            },
        )
        _run(engine, "evil", {"evil": evil})
        with target.connect() as conn:
            assert conn.execute(text("select status from orders")).scalar_one() == evil
        assert "orders" in inspect(target).get_table_names()  # 表没被 drop
    finally:
        engine.close()
        target.dispose()


def test_sql_execute_in_flow_transaction_rolls_back_with_flow(tmp_path: Path):
    """传 ``lambda ctx: ctx.session.connection()``＝与流程同一事务：流程后续失败，SQL 一并回滚。"""
    db = tmp_path / "flow.db"
    with sqlite3.connect(db) as raw:
        raw.execute("create table orders (id integer primary key, status text)")
        raw.commit()
    engine = ProcessEngine(EngineConfig(db_file=db))
    try:
        engine.register_handler("sql_execute", sql_execute(lambda ctx: ctx.session.connection()))
        engine.register_handler(
            "boom", lambda ctx, params: (_ for _ in ()).throw(RuntimeError("x"))
        )
        engine.repository.deploy(
            FlowBuilder("atomic")
            .start()
            .service_task(
                "w",
                action="sql_execute",
                params={"sql": "insert into orders (id, status) values (1, 'x')"},
            )
            .service_task("b", action="boom")
            .end()
            .connect("start", "w")
            .connect("w", "b")
            .connect("b", "end")
            .build()
        )
        with pytest.raises(EngineExecutionError):
            _run(engine, "atomic")
        with sqlite3.connect(db) as raw:
            assert raw.execute("select count(*) from orders").fetchone()[0] == 0
    finally:
        engine.close()


def test_sql_execute_connection_comes_only_from_host():
    """连接 / 凭据只从工厂参数来：目标物类型不对直接拒绝，流程定义里没有任何连接位。"""
    engine = ProcessEngine()
    try:
        engine.register_handler("sql_execute", sql_execute("not-an-engine"))
        _sql_flow(engine, "bad", {"sql": "select 1"})
        with pytest.raises(EngineExecutionError, match="Engine / Connection"):
            _run(engine, "bad")
    finally:
        engine.close()


def test_sql_execute_requires_sql(tmp_path: Path):
    target = _target(tmp_path)
    engine = ProcessEngine()
    try:
        engine.register_handler("sql_execute", sql_execute(target))
        _sql_flow(engine, "nosql", {"write_to": "db"})
        with pytest.raises(EngineExecutionError, match=r"params\.sql"):
            _run(engine, "nosql")
    finally:
        engine.close()
        target.dispose()


def test_sql_execute_emits_no_events(tmp_path: Path):
    """不做留痕：调用器不发任何事件（留痕由宿主自己的 handler 负责）。"""
    target = _target(tmp_path)
    engine = ProcessEngine()
    try:
        engine.register_handler("sql_execute", sql_execute(target))
        _sql_flow(engine, "quiet", {"sql": "select 1 as x", "write_to": "db"})
        iid = _run(engine, "quiet")
        names = {e.event_name for e in engine.history.events(iid, limit=None)}
        assert names <= {"process_started", "node_entered", "node_exited", "process_completed"}
    finally:
        engine.close()
        target.dispose()


# —— http_request ——


def _http_engine(seen: list[httpx.Request], responder: Any, **client_kw: Any) -> Engine:
    transport = httpx.MockTransport(lambda request: (seen.append(request), responder(request))[1])
    client = httpx.Client(transport=transport, **client_kw)
    engine = ProcessEngine()
    engine.register_handler("http_request", http_request(client))
    return engine


def test_http_request_posts_json_with_variables_and_writes_response():
    seen: list[httpx.Request] = []
    engine = _http_engine(
        seen,
        lambda request: httpx.Response(200, json={"ok": True, "echo": json.loads(request.content)}),
    )
    try:
        engine.repository.deploy(
            _flow(
                "http",
                "http_request",
                {
                    "url": "http://internal.example/api/orders",  # 任意 URL，不做白/黑名单
                    "method": "POST",
                    "json": {"order": "$order_id", "note": "literal"},
                    "write_to": "resp",
                },
            ).build()
        )
        iid = _run(engine, "http", {"order_id": 42})
        resp = engine.runtime.variables_of(iid)["resp"]
        assert resp["status_code"] == 200
        assert resp["body"] == {"ok": True, "echo": {"order": 42, "note": "literal"}}
        assert seen[0].method == "POST" and str(seen[0].url) == "http://internal.example/api/orders"
    finally:
        engine.close()


def test_http_request_host_headers_win_over_flow_headers():
    """宿主在 Client 上配的凭据头优先：流程参数里的同名头不能覆盖。"""
    seen: list[httpx.Request] = []
    engine = _http_engine(
        seen,
        lambda request: httpx.Response(200, json={}),
        headers={"X-Auth": "host-secret"},
    )
    try:
        engine.repository.deploy(
            _flow(
                "hdr",
                "http_request",
                {
                    "url": "http://x/",
                    "headers": {"X-Auth": "flow-override", "X-Trace": "t1"},
                },
            ).build()
        )
        _run(engine, "hdr")
        assert seen[0].headers["X-Auth"] == "host-secret"
        assert seen[0].headers["X-Trace"] == "t1"
    finally:
        engine.close()


def test_http_request_non_2xx_fails_unless_told_not_to():
    seen: list[httpx.Request] = []
    engine = _http_engine(seen, lambda request: httpx.Response(503, text="down"))
    try:
        engine.repository.deploy(_flow("http_5xx", "http_request", {"url": "http://x/"}).build())
        with pytest.raises(EngineExecutionError, match="HTTP 503"):
            _run(engine, "http_5xx")
        engine.repository.deploy(
            _flow(
                "http_tol",
                "http_request",
                {"url": "http://x/", "raise_for_status": False, "write_to": "resp"},
            ).build()
        )
        iid = _run(engine, "http_tol")
        resp = engine.runtime.variables_of(iid)["resp"]
        assert resp["status_code"] == 503 and resp["body"] == "down"
    finally:
        engine.close()


def test_http_request_without_httpx_gives_install_hint(monkeypatch: pytest.MonkeyPatch):
    """httpx 缺失（没装 procedo[callers]）：指路安装，不是裸 ImportError。"""
    monkeypatch.setitem(sys.modules, "httpx", None)
    engine = ProcessEngine()
    try:
        engine.register_handler("http_request", http_request(object()))
        engine.repository.deploy(_flow("no_httpx", "http_request", {"url": "http://x/"}).build())
        with pytest.raises(EngineExecutionError, match=r"procedo\[callers\]"):
            _run(engine, "no_httpx")
    finally:
        engine.close()
