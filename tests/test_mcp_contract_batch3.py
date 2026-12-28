"""MCP 契约面收尾（全仓 review 2026-12-28 批 3）。

validate_spec 与 deploy 的判定口径对齐 REST（设计时 + 部署期 L3/L4、warnings）；
reject_task 支持 variables；resolve_incident 直调校验动作词表（不再裸 ValueError）。
"""

from __future__ import annotations

import pytest

from flowork.api import FlowBuilder, FloworkError, ProcessEngine, ProcessVariable
from flowork.contrib.mcp.catalog import McpToolError, dispatch
from flowork.definitions.definition import dump_definition


@pytest.fixture()
def engine() -> ProcessEngine:
    return ProcessEngine()


def _spec_with_unregistered_handler(code: str) -> dict:
    return dump_definition(
        FlowBuilder(code)
        .start()
        .service_task("sync", action="no_such_handler")
        .end()
        .connect("start", "sync")
        .connect("sync", "end")
        .build()
    )


def test_validate_spec_includes_deploy_warnings(engine: ProcessEngine) -> None:
    result = dispatch(engine, "validate_spec", {"spec": _spec_with_unregistered_handler("mcp_val")})
    assert any(issue["rule"] == "service_task.handler_unknown" for issue in result["issues"])


def test_deploy_response_carries_warnings(engine: ProcessEngine) -> None:
    result = dispatch(
        engine,
        "deploy",
        {"spec": _spec_with_unregistered_handler("mcp_dep"), "actor": "builder"},
    )
    assert any(w["rule"] == "service_task.handler_unknown" for w in result["warnings"])


def test_reject_task_accepts_variables(engine: ProcessEngine) -> None:
    engine.repository.deploy(
        FlowBuilder("mcp_reject")
        .start()
        .user_task("a", assignee="'u1'", reject_target="start")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="reject_reason", type="string")])
    )
    instance_id = engine.runtime.start_process("mcp_reject", start_user="u1")
    task = dispatch(engine, "list_my_tasks", {"assignee": "u1"})["items"][0]
    assert task["instance_id"] == instance_id
    dispatch(
        engine,
        "reject_task",
        {
            "task_id": task["id"],
            "actor": "u1",
            "comment": "缺发票",
            "variables": {"reject_reason": "缺发票"},
        },
    )
    assert engine.runtime.variables_of(instance_id)["reject_reason"] == "缺发票"


def test_resolve_incident_rejects_unknown_action(engine: ProcessEngine) -> None:
    def explode(ctx, params):  # type: ignore[no-untyped-def]
        raise RuntimeError("炸")

    engine.register_handler("explode", explode)
    engine.repository.deploy(
        FlowBuilder("mcp_inc")
        .start()
        .service_task("boom", action="explode")
        .end()
        .connect("start", "boom")
        .connect("boom", "end")
        .build()
    )
    with pytest.raises(FloworkError):
        engine.runtime.start_process("mcp_inc", start_user="u1")
    incident = dispatch(engine, "list_incidents", {})["items"][0]
    with pytest.raises(McpToolError, match=r"action|动作"):
        dispatch(
            engine,
            "resolve_incident",
            {"incident_id": incident["id"], "action": "bogus", "actor": "ops"},
        )
