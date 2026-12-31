"""MCP stdio 传输壳示例（examples.mcp.server）的 isError 错误通道测试。"""

from __future__ import annotations

from typing import Any

import pytest
from mcp.types import CallToolResult

import examples.mcp.server as server_mod
from examples.mcp.server import call_tool_result
from procedo.api import FlowBuilder, ProcessEngine


def _engine() -> ProcessEngine:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mcperr")
        .start()
        .user_task("a", assignee="'u1'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    return engine


def test_business_error_returns_is_error_true():
    """业务错误（不存在的实例）＝isError=True＋统一 JSON（修前 isError=False）。"""
    engine = _engine()
    result = call_tool_result(engine, "query_instance", {"instance_id": "ghost"})
    assert isinstance(result, CallToolResult)
    assert result.isError is True
    import json

    payload = json.loads(result.content[0].text)
    assert payload["error"]["code"] == "InstanceNotFoundError"


def test_param_error_returns_is_error_true_with_stable_code():
    engine = _engine()
    result = call_tool_result(engine, "list_my_tasks", {})
    assert isinstance(result, CallToolResult)
    assert result.isError is True
    import json

    payload = json.loads(result.content[0].text)
    assert payload["error"]["code"] == "McpToolError"


def test_success_path_stays_plain_content():
    engine = _engine()
    result = call_tool_result(
        engine, "start_instance", {"code": "mcperr", "actor": "u1", "start_user": "u1"}
    )
    assert not isinstance(result, CallToolResult)  # 正常路径仍为 list[TextContent]
    assert len(result) == 1


def test_unexpected_exception_goes_through_is_error_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非业务异常（修前以协议级错误穿出）走 isError=True 的统一错误体，不带内部细节。"""

    engine = _engine()

    def boom(engine_: ProcessEngine, name: str, arguments: Any) -> Any:
        raise TypeError("cannot convert dictionary update sequence")

    monkeypatch.setattr(server_mod, "dispatch", boom)
    result = call_tool_result(engine, "publish_message", {})
    assert getattr(result, "isError", False) is True
    text = result.content[0].text  # type: ignore[union-attr,index]
    assert '"InternalError"' in text
    assert "TypeError" not in text and "cannot convert" not in text  # 内部细节不外泄
    engine.close()
