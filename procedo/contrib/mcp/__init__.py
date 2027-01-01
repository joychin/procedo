"""MCP 21 工具契约插件（AI 工具面，零 mcp SDK 依赖，留 wheel）。

分层：catalog（ToolSpec 注册与 dispatch，传输无关）留 wheel；
stdio 传输壳参考实现外移至 `examples/mcp/server.py`（随 sdist 分发，不进 wheel）。
全部内核访问经 procedo.api——tests/test_projection_surface.py 与 import-linter 强制。
"""

from __future__ import annotations

from procedo.contrib.mcp.catalog import TOOL_NAMES, ToolSpec, build_tools, dispatch

__all__ = ["TOOL_NAMES", "ToolSpec", "build_tools", "dispatch"]

# 兼容声明：本插件依赖的门面契约版本；测试断言 ≤ procedo.api.API_VERSION。
REQUIRES_PROCEDO_API = "3.0"
