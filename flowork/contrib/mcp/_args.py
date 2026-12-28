"""MCP 工具入参形状守卫（2026-12-28 修复后复查 M1–M3）。

与 REST 同口径、三面各写一份（跨插件 import 会被公开面纪律拦）：ID/名/文本
字段须为字符串（对象/数组一律 McpToolError），对象字段须为 dict，整数严格
（bool/小数/字符串/越界都拒）。修前 publish/reject/start/complete/signal
的坏形状直达内核，抛 TypeError 或数据库绑定错——协议级错误，不走 isError
统一通道。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from flowork.contrib.mcp.catalog import McpToolError

__all__ = ["datetime_or_none", "dict_or_none", "int_or_none", "text", "text_or_none"]


def text_or_none(args: dict[str, Any], key: str) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, str):
        raise McpToolError(f"{key} 须为字符串或 null，收到 {type(value).__name__}")
    return value


def text(args: dict[str, Any], key: str, *, required: bool = False) -> str:
    """字符串入参（缺省空串；required 时空串也拒）。"""
    value = text_or_none(args, key)
    if required and not value:
        raise McpToolError(f"{key} 必填（非空字符串）")
    return "" if value is None else value


def dict_or_none(args: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise McpToolError(f"{key} 须为对象（{{name: value}}），收到 {type(value).__name__}")
    return value


def datetime_or_none(args: dict[str, Any], key: str) -> datetime | None:
    """时间入参：ISO 8601 字符串或 null（其余 McpToolError）；带时区折 naive UTC。"""
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, str):
        raise McpToolError(f"{key} 须为 ISO 8601 字符串或 null，收到 {type(value).__name__}")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise McpToolError(f"{key} 不是合法时间：{value!r}") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def int_or_none(args: dict[str, Any], key: str) -> int | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise McpToolError(f"{key} 须为整数或 null，收到 {type(value).__name__}")
    if abs(value) > 2**63 - 1:
        raise McpToolError(f"{key} 超出整数范围：{value}")
    return value
