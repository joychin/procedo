"""MCP 运行消息/故障单组工具：发布消息、故障单列表与处置（3 个）。"""

from __future__ import annotations

from typing import Any

from procedo.api import ProcessEngine
from procedo.contrib.mcp._args import dict_or_none, text, text_or_none
from procedo.contrib.mcp.catalog import (
    McpToolError,
    ToolSpec,
    page_window,
    require_actor,
)

__all__ = ["runtime_tools"]


def runtime_tools(engine: ProcessEngine) -> list[ToolSpec]:
    runtime = engine.runtime
    messages = engine.messages

    def publish_message(args: dict[str, Any]) -> Any:
        name = text(args, "name", required=True)
        optional: dict[str, Any] = {}
        message_id = text_or_none(args, "message_id")
        if message_id:
            optional["message_id"] = message_id
        if args.get("ttl_seconds") is not None:
            ttl = args["ttl_seconds"]
            if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl <= 0:
                raise McpToolError(f"ttl_seconds 不合法（正整数，秒）：{ttl!r}")
            optional["ttl_seconds"] = ttl
        matched = messages.publish_message(
            name,
            correlation_key=text(args, "correlation_key"),
            payload=dict_or_none(args, "payload"),
            **optional,
        )
        return {"name": name, "matched": matched}

    def list_incidents(args: dict[str, Any]) -> Any:
        return page_window(args, runtime.list_incidents(text_or_none(args, "instance_id")))

    def resolve_incident(args: dict[str, Any]) -> Any:
        incident_id = text(args, "incident_id", required=True)
        action = text_or_none(args, "action") or "resume"
        if action not in ("resume", "cancel", "retry", "skip", "fail"):
            # 直调 dispatch 面不再裸 ValueError（review T6）
            raise McpToolError(f"action 不合法：{action!r}（可选 resume/cancel/retry/skip/fail）")
        runtime.resolve_incident(
            incident_id,
            action=action,
            actor=require_actor(args),  # 修前缺省 "mcp"——唯一没走必填的写工具
        )
        return {"incident_id": incident_id, "resolved": True}

    return [
        ToolSpec(
            name="publish_message",
            description=(
                "发布消息（命中订阅立即关联；否则入缓冲等 TTL）。"
                "correlation_key 表达式求值失败（含载荷缺键）按 publish 技术故障抛错"
                "——发布前先校验载荷"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "correlation_key": {"type": "string"},
                    "payload": {"type": "object"},
                    "message_id": {"type": "string"},
                    "ttl_seconds": {"type": "integer"},
                },
                "required": ["name"],
            },
            handler=publish_message,
        ),
        ToolSpec(
            name="list_incidents",
            description="故障单列表（open/resolved，可按实例过滤；分页返回 items/total）",
            input_schema={
                "type": "object",
                "properties": {
                    "instance_id": {"type": "string"},
                    "limit": {"type": "integer", "description": "1~500，缺省 50"},
                    "offset": {"type": "integer", "description": "非负，缺省 0"},
                },
            },
            handler=list_incidents,
        ),
        ToolSpec(
            name="resolve_incident",
            description=(
                "修复故障单（五动作：resume/cancel/retry/skip/fail）。"
                "skip 会取消故障节点前驱/同节点上仍在办的待办（by=incident:skip）并放行后继；"
                "首节点失败产生的孤儿故障单（实例未落库）只有 resume/retry 能关"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "incident_id": {"type": "string"},
                    "action": {
                        "type": "string",
                        "enum": ["resume", "cancel", "retry", "skip", "fail"],
                    },
                    "actor": {"type": "string"},
                },
                "required": ["incident_id", "actor"],
            },
            handler=resolve_incident,
        ),
    ]
