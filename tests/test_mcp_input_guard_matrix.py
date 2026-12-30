"""MCP 工具入参形状守卫矩阵（2026-12-28 修复后复查 M1–M3）。

REST 批修过的坏形状（publish payload/message_id、reject target、start
variables、complete idempotency_key 等）MCP 同能力全没跟上——异常直达内核，
抛 TypeError / 数据库绑定错（协议级错误，不走 isError 统一通道）。本文件用
一张表钉死每个工具的每个入参字段 × 坏形状 → 一律 McpToolError，并加 AST
完整性守卫（tools_*.py / catalog.py 里新出现的读参字段必须进矩阵）。
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable
from procedo.contrib.mcp.catalog import McpToolError, dispatch
from procedo.contrib.mcp.server import call_tool_result
from procedo.definitions.definition import dump_definition

MCP_DIR = Path(__file__).resolve().parents[1] / "procedo" / "contrib" / "mcp"
SCANNED = [MCP_DIR / "catalog.py", *sorted(MCP_DIR.glob("tools_*.py"))]


@dataclass(frozen=True)
class McpCase:
    tool: str
    field: str  # 与 AST 扫描一致：args 的键名
    value: Any
    args: dict[str, Any] = field(default_factory=dict)


def _c(tool: str, field_name: str, value: Any, **args: Any) -> McpCase:
    return McpCase(tool, field_name, value, args)


CASES: list[McpCase] = [
    # 定义组
    _c("validate_spec", "spec", [1]),
    _c("dry_run", "spec", [1]),
    _c("dry_run", "variables", [1], spec="{spec}"),
    _c("deploy", "spec", [1], actor="u"),
    _c("deploy", "target_major", "1", spec="{spec}", actor="u"),
    _c("deploy", "force_major_reason", {"a": 1}, spec="{spec}", actor="u"),
    _c("deploy", "allow_minor_reason", {"a": 1}, spec="{spec}", actor="u"),
    _c("deploy", "actor", {"a": 1}, spec="{spec}"),
    _c("definition_drift", "directory", {"a": 1}),
    _c("list_definitions", "code_prefix", [1]),
    _c("list_definitions", "latest_only", "true"),
    _c("list_definitions", "limit", "5"),
    _c("list_definitions", "offset", -1),
    # 运行时组
    _c("start_instance", "code", {"a": 1}, actor="u"),
    _c("start_instance", "actor", {"a": 1}, code="task_flow"),
    _c("start_instance", "start_user", {"a": 1}, code="task_flow", actor="u"),
    _c("start_instance", "variables", [1], code="task_flow", actor="u"),
    _c("start_instance", "business_key", {"a": 1}, code="task_flow", actor="u"),
    _c("start_instance", "major", "1", code="task_flow", actor="u"),
    _c("start_instance", "revision", "1", code="task_flow", actor="u"),
    _c("start_instance", "idempotency_key", {"a": 1}, code="task_flow", actor="u"),
    _c("start_instance", "reuse", 123, code="task_flow", actor="u"),
    _c("start_instance", "sync", "yes", code="task_flow", actor="u"),  # 同步调用批
    _c("query_instance", "instance_id", {"a": 1}),
    _c("signal_instance", "instance_id", {"a": 1}, name="m"),
    _c("signal_instance", "name", {"a": 1}, instance_id="{wid}"),
    _c("signal_instance", "correlation_key", {"a": 1}, instance_id="{wid}", name="m"),
    _c("signal_instance", "payload", [1], instance_id="{wid}", name="m"),
    _c("signal_instance", "message_id", {"a": 1}, instance_id="{wid}", name="m"),
    _c("pause_instance", "instance_id", {"a": 1}, actor="u"),
    _c("cancel_instance", "instance_id", {"a": 1}, actor="u"),
    _c("cancel_instance", "actor", {"a": 1}, instance_id="{pid}"),
    _c("terminate_instance", "instance_id", {"a": 1}, actor="u"),
    _c("terminate_instance", "reason", {"a": 1}, instance_id="{pid}", actor="u"),
    _c("pause_instance", "reason", {"a": 1}, instance_id="{pid}", actor="u"),
    _c("resume_instance", "instance_id", {"a": 1}, actor="u"),
    _c("resume_instance", "reason", {"a": 1}, instance_id="{pid}", actor="u"),
    _c("update_instance_variables", "instance_id", {"a": 1}, updates={"x": 1}, actor="u"),
    _c(
        "update_instance_variables",
        "reason",
        {"a": 1},
        instance_id="{pid}",
        updates={"x": 1},
        actor="u",
    ),
    _c("update_instance_variables", "updates", [1], instance_id="{pid}", actor="u"),
    _c("publish_message", "name", {"a": 1}),
    _c("publish_message", "correlation_key", {"a": 1}, name="m"),
    _c("publish_message", "payload", [1], name="m"),
    _c("publish_message", "message_id", {"a": 1}, name="m"),
    _c("publish_message", "ttl_seconds", "60", name="m"),
    _c("list_incidents", "instance_id", {"a": 1}),
    _c("resolve_incident", "incident_id", {"a": 1}, actor="u"),
    _c("resolve_incident", "action", 123, incident_id="nope", actor="u"),
    _c("resolve_incident", "actor", {"a": 1}, incident_id="nope"),
    # 任务组
    _c("list_my_tasks", "assignee", 123),
    _c("list_my_tasks", "state", {"a": 1}, assignee="u"),
    _c("list_my_tasks", "candidate", 123, assignee="u"),
    _c("list_my_tasks", "instance_id", 123, assignee="u"),
    _c("list_my_tasks", "flow_code", {"a": 1}, assignee="u"),
    _c("list_my_tasks", "priority", "5", assignee="u"),
    _c("list_my_tasks", "priority", 101, assignee="u"),
    _c("list_my_tasks", "due_before", 123, assignee="u"),
    _c("list_my_tasks", "due_before", "not-a-date", assignee="u"),
    _c("list_my_tasks", "limit", "5", assignee="u"),
    _c("list_my_tasks", "offset", -1, assignee="u"),
    _c("claim_task", "task_id", {"a": 1}, user="u"),
    _c("claim_task", "user", {"a": 1}, task_id="{tid}"),
    _c("complete_task", "task_id", {"a": 1}, actor="u"),
    _c("complete_task", "comment", {"a": 1}, task_id="{tid}", actor="u"),
    _c("complete_task", "variables", [1], task_id="{tid}", actor="u"),
    _c("complete_task", "idempotency_key", {"a": 1}, task_id="{tid}", actor="u"),
    _c("complete_task", "actor", {"a": 1}, task_id="{tid}"),
    _c("reject_task", "task_id", {"a": 1}, actor="u"),
    _c("reject_task", "comment", {"a": 1}, task_id="{tid}", actor="u"),
    _c("reject_task", "target", {"node": "a"}, task_id="{tid}", actor="u"),
    _c("reject_task", "variables", [1], task_id="{tid}", actor="u"),
    _c("anticipate_task", "task_id", {"a": 1}),
    _c("anticipate_task", "outcome", 123, task_id="{tid}"),
]


def _engine() -> tuple[ProcessEngine, dict[str, str]]:
    engine = ProcessEngine()
    wait_spec = dump_definition(
        FlowBuilder("wait_flow")
        .start()
        .wait("w", message={"name": "m"})
        .end()
        .connect("start", "w")
        .connect("w", "end")
        .build()
    )
    task_spec = dump_definition(
        FlowBuilder("task_flow")
        .start()
        .user_task("a", assignee="'u1'", reject_target="start")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="reject_reason", type="string")])
    )
    engine.repository.deploy(
        __import__("procedo.api", fromlist=["load_definition"]).load_definition(
            wait_spec, engine.config.node_registry
        )
    )
    engine.repository.deploy(
        __import__("procedo.api", fromlist=["load_definition"]).load_definition(
            task_spec, engine.config.node_registry
        )
    )
    wid = engine.runtime.start_process("wait_flow", start_user="u1")
    pid = engine.runtime.start_process("task_flow", start_user="u1")
    tid = engine.task.list_tasks(instance_id=pid)[0].id
    # spec 占位用「可重复部署的同一份定义」：只需结构合法，不必新建
    return engine, {"wid": wid, "pid": pid, "tid": tid, "spec": wait_spec}


def _resolve_args(args: dict[str, Any], ids: dict[str, Any]) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    for key, value in args.items():
        if value == "{spec}":
            resolved[key] = ids["spec"]
        elif isinstance(value, str):
            resolved[key] = value.format(**{k: v for k, v in ids.items() if k != "spec"})
        else:
            resolved[key] = value
    return resolved


@pytest.mark.parametrize("case", CASES, ids=[f"{c.tool}:{c.field}" for c in CASES])
def test_bad_arg_shape_raises_mcp_tool_error(case: McpCase) -> None:
    engine, ids = _engine()
    args = _resolve_args(case.args, ids)
    args[case.field] = case.value
    with pytest.raises(McpToolError):
        dispatch(engine, case.tool, args)
    engine.close()


def test_unexpected_exception_goes_through_is_error_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非业务异常（修前以协议级错误穿出）走 isError=True 的统一错误体，不带内部细节。"""
    import procedo.contrib.mcp.server as server_mod

    engine, _ids = _engine()

    def boom(engine_: ProcessEngine, name: str, arguments: Any) -> Any:
        raise TypeError("cannot convert dictionary update sequence")

    monkeypatch.setattr(server_mod, "dispatch", boom)
    result = call_tool_result(engine, "publish_message", {})
    assert getattr(result, "isError", False) is True
    text = result.content[0].text  # type: ignore[union-attr,index]
    assert '"InternalError"' in text
    assert "TypeError" not in text and "cannot convert" not in text  # 内部细节不外泄
    engine.close()


def _arg_fields(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "args"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            found.add(node.args[0].value)
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id == "args"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            found.add(node.slice.value)
    return found


def test_every_tool_arg_field_is_in_the_matrix() -> None:
    covered = {case.field for case in CASES}
    missing: dict[str, set[str]] = {}
    for path in SCANNED:
        gap = _arg_fields(path) - covered
        if gap:
            missing[path.name] = gap
    assert not missing, f"这些工具入参字段没有进守卫矩阵：{missing}"
