"""MCP stdio 传输壳参考实现（示例侧，不进 wheel；21 工具契约核在 procedo.contrib.mcp）。"""

from .server import build_server, call_tool_result, create_engine, main

__all__ = ["build_server", "call_tool_result", "create_engine", "main"]
