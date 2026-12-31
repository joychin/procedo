"""同步调用的 MCP 与 CLI 投影（2026-12-30，同步调用 + 流程响应契约批；三面同构）。

MCP：`start_instance` 加 `sync` 入参（工具数冻结 21 不变）、`query_instance` 返回加
`result`；CLI：`procedo instance start --sync` / `procedo instance result`。
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from procedo.api import FlowResponse, ProcessEngine, ProcessVariable
from procedo.cli.app import app
from procedo.contrib.mcp.catalog import McpToolError, dispatch
from procedo.definitions.builder import FlowBuilder as Builder
from procedo.definitions.definition import ProcessDefinition, dump_definition
from procedo.engine.pipeline.config import EngineConfig

runner = CliRunner()


def _calc(code: str) -> ProcessDefinition:
    return (
        Builder(code)
        .start()
        .branch("check")
        .end("ok", response_code="APPROVED")
        .end("no", outcome="failure", response_code="REJECTED")
        .connect("start", "check")
        .flow("check", "ok", condition="amount <= 5000")
        .flow("check", "no", default=True)
        .build(
            variables=[ProcessVariable(name="amount", type="number")],
            invocation="sync",
            response=FlowResponse(mappings={"amount": "amount"}),
        )
    )


def test_mcp_start_instance_sync_and_query_result():
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_calc("mcp_calc"))
        plain = dispatch(
            engine,
            "start_instance",
            {"code": "mcp_calc", "actor": "u_ai", "variables": {"amount": 1}},
        )
        assert set(plain) == {"instance_id"}  # 非同步形状不变

        ok = dispatch(
            engine,
            "start_instance",
            {"code": "mcp_calc", "actor": "u_ai", "variables": {"amount": 1}, "sync": True},
        )
        assert ok["state"] == "completed" and ok["result"]["code"] == "APPROVED"
        rejected = dispatch(
            engine,
            "start_instance",
            {"code": "mcp_calc", "actor": "u_ai", "variables": {"amount": 9000}, "sync": True},
        )
        assert rejected["result"]["outcome"] == "failure"
        view = dispatch(engine, "query_instance", {"instance_id": rejected["instance_id"]})
        assert view["result"] == rejected["result"]

        try:
            dispatch(engine, "start_instance", {"code": "mcp_calc", "actor": "u_ai", "sync": "yes"})
        except McpToolError as exc:
            assert "sync" in str(exc)
        else:
            raise AssertionError("sync 非布尔须报参数错")
    finally:
        engine.close()


def test_mcp_query_instance_result_null_while_running():
    engine = ProcessEngine()
    try:
        engine.repository.deploy(
            Builder("mcp_human")
            .start()
            .user_task("a", assignee="'u1'")
            .end()
            .connect("start", "a")
            .connect("a", "end")
            .build()
        )
        instance_id = dispatch(
            engine, "start_instance", {"code": "mcp_human", "actor": "u_ai", "sync": True}
        )["instance_id"]
        view = dispatch(engine, "query_instance", {"instance_id": instance_id})
        assert view["result"] is None
    finally:
        engine.close()


def test_cli_instance_start_sync_and_result(tmp_path: Path):
    db = tmp_path / "cli.db"
    engine = ProcessEngine(EngineConfig(db_file=db))
    engine.repository.deploy(_calc("cli_calc"))
    engine.close()

    done = runner.invoke(
        app,
        [
            "instance",
            "start",
            "cli_calc",
            "--as",
            "u_cli",
            "--var",
            "amount=100",
            "--sync",
            "--db",
            str(db),
        ],
    )
    assert done.exit_code == 0, done.output
    assert json.loads(done.output[done.output.index("{") :])["result"]["code"] == "APPROVED"

    query = runner.invoke(
        app,
        [
            "instance",
            "result",
            json.loads(done.output[done.output.index("{") :])["instance_id"],
            "--db",
            str(db),
        ],
    )
    assert query.exit_code == 0, query.output
    assert json.loads(query.output)["result"]["outcome"] == "success"

    running = runner.invoke(
        app,
        ["instance", "start", "cli_calc", "--as", "u_cli", "--var", "amount=1", "--db", str(db)],
    )
    assert running.exit_code == 0 and "实例已发起" in running.output


def test_cli_sync_on_flow_with_human_task_exit_2(tmp_path: Path):
    db = tmp_path / "cli2.db"
    engine = ProcessEngine(EngineConfig(db_file=db))
    engine.repository.deploy(
        Builder("cli_human")
        .start()
        .user_task("a", assignee="'u1'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    engine.close()
    result = runner.invoke(
        app, ["instance", "start", "cli_human", "--as", "u_cli", "--sync", "--db", str(db)]
    )
    assert result.exit_code == 2 and "仍在跑" in result.output


def test_spec_roundtrip_keeps_invocation_and_response():
    """JSON 单一事实源：新字段往返无损（部署走 dump_definition）。"""
    spec = dump_definition(_calc("rt"))
    assert spec["invocation"] == "sync"
    assert spec["response"]["mappings"] == {"amount": "amount"}
    # 缺省值不落盘（success 省略）：读回按 EndSpec 默认值补齐
    assert {
        n["code"]: n.get("outcome", "success") for n in spec["nodes"] if n["kind"] == "end"
    } == {"ok": "success", "no": "failure"}
