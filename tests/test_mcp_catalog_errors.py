"""MCP 工具契约（catalog）错误面测试：未知工具、参数必填、类型错与 actor 守卫。

留主套件：不 import mcp SDK 与 server 传输壳；server 的 isError 通道测试在 examples/mcp/tests/。
"""

from __future__ import annotations

import pytest

from procedo.api import FlowBuilder, ProcedoError, ProcessEngine
from procedo.contrib.mcp.catalog import McpToolError, UnknownToolError, dispatch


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


def test_unknown_tool_raises_dedicated_error():
    engine = _engine()
    with pytest.raises(UnknownToolError) as exc_info:
        dispatch(engine, "no_such_tool", {})
    assert isinstance(exc_info.value, LookupError)  # 旧兼容：仍是 LookupError 子类
    assert "已知 21 个" in str(exc_info.value)


def test_param_error_is_mcp_tool_error_not_lookup():
    engine = _engine()
    with pytest.raises(McpToolError, match="assignee 必填"):
        dispatch(engine, "list_my_tasks", {})


def test_procedo_error_still_recognized():
    """内核业务错误类型不被吞：McpToolError/UnknownToolError 均为 ProcedoError/LookupError 家族。"""
    assert issubclass(McpToolError, ProcedoError)
    engine = _engine()
    with pytest.raises(ProcedoError):
        dispatch(engine, "start_instance", {})


def test_typed_spec_error_is_tool_error_not_protocol_error():
    """节点字段类型错走统一错误通道（2026-10-21 内核 review P1-13 回归）。

    修前 _load 不接 pydantic ValidationError：裸异常穿出 call_tool_result
    → mcp lowlevel 转 JSON-RPC 协议错 code=0 + 数 KB pydantic 转储。
    """

    engine = _engine()
    from procedo.api import DefinitionError

    data = engine.repository.get_definition("mcperr").model_dump(mode="json")
    data["nodes"][1]["assignee"] = 123  # 类型错
    # 内核归一为 DefinitionError 族 → call_tool_result 的 ProcedoError 通道
    # （isError=True + error.code），不再是裸 pydantic 协议错
    with pytest.raises(DefinitionError, match="节点结构不合法"):
        dispatch(engine, "validate_spec", {"spec": data})


def test_resolve_incident_requires_actor():
    """resolve_incident 缺 actor 拒绝（2026-10-21 内核 review P1-14 回归）。

    修前缺省 "mcp"——唯一没走 require_actor 的写工具，审计归因退化为常量。
    """
    from procedo.contrib.mcp.catalog import McpToolError

    engine = _engine()
    with pytest.raises(McpToolError, match="actor 必填"):
        dispatch(engine, "resolve_incident", {"incident_id": "ghost", "action": "resume"})
