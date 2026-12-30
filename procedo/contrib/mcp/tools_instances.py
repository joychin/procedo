"""MCP 实例组工具：发起/查询/signal/暂停/恢复/取消/终止/变量（8 个）。

`cancel_instance` / `terminate_instance` 与 REST /v2 对齐：AI 经 MCP 发起的
实例走错，经 MCP 自己就能收尾。实例工具从 tools_runtime 拆出。
"""

from __future__ import annotations

from typing import Any, Literal, cast

from procedo.api import NotFoundError, ProcessEngine
from procedo.contrib.mcp._args import dict_or_none, int_or_none, text, text_or_none
from procedo.contrib.mcp.catalog import McpConflictError, McpToolError, ToolSpec, require_actor

__all__ = ["instance_tools"]


def _signal_instance(engine: ProcessEngine, instance_id: str, args: dict[str, Any]) -> Any:
    """实例级 signal：按本实例 open 订阅关联 + 回执核验（与 REST /v2 同语义；
    三面互不复用代码，故在此重复实现——跨插件 import 会被公开面纪律拦）。"""
    # 形状守卫：payload/message_id/name/
    # correlation_key 修前直达内核（dict(payload) 炸、SQL 绑定错）
    name = text(args, "name", required=True)
    correlation_key = text_or_none(args, "correlation_key")
    payload = dict_or_none(args, "payload")
    message_id = text_or_none(args, "message_id")
    engine.runtime.get_instance(instance_id)  # 不存在 → InstanceNotFoundError
    subscriptions = [
        row for row in engine.messages.waiting(name=name) if row["instance_id"] == instance_id
    ]
    if not subscriptions:
        raise NotFoundError(f"实例 {instance_id} 没有等待消息 {name!r} 的 open 订阅")
    key = correlation_key or subscriptions[0]["correlation_key"] or ""
    receipt = engine.messages.correlate_message(
        name,
        correlation_key=key,
        payload=payload,
        message_id=message_id,
        instance_id=instance_id,  # 实例定向（防串单，与 REST /v2 同语义）
    )
    if receipt is None or receipt.get("instance_id") != instance_id:
        # 修前 NotFoundError——冲突被标「不存在」，AI 朝错误方向排查
        raise McpConflictError(
            f"消息 {name!r} 未被实例 {instance_id} 消费（回执：{receipt or '无人在等'}）"
        )
    return receipt


def instance_tools(engine: ProcessEngine) -> list[ToolSpec]:
    runtime = engine.runtime

    def _lifecycle(action: str) -> Any:
        """pause/resume/cancel/terminate 同形：调用 + state 读回。"""
        method = getattr(runtime, f"{action}_process")

        def handler(args: dict[str, Any]) -> Any:
            instance_id = text(args, "instance_id", required=True)
            method(instance_id, require_actor(args), reason=text(args, "reason"))
            return {"instance_id": instance_id, "state": runtime.get_instance(instance_id).state}

        return handler

    def start_instance(args: dict[str, Any]) -> Any:
        code = text(args, "code", required=True)
        reuse = text_or_none(args, "reuse") or "reject"
        if reuse not in ("reject", "return_existing", "allow_duplicate"):
            raise McpToolError(f"reuse 不合法：{reuse!r}（参数错误非不存在）")
        actor = require_actor(args)
        sync = args.get("sync")
        if sync is not None and not isinstance(sync, bool):
            raise McpToolError("sync 须为布尔（true=同步调用：命令内跑完即返回结果信封）")
        if not sync:
            return {
                "instance_id": runtime.start_process(
                    code,
                    start_user=text_or_none(args, "start_user") or actor,
                    variables=dict_or_none(args, "variables"),
                    business_key=text_or_none(args, "business_key"),
                    major=int_or_none(args, "major"),
                    revision=int_or_none(args, "revision"),
                    idempotency_key=text_or_none(args, "idempotency_key"),
                    reuse=cast("Literal['reject', 'return_existing', 'allow_duplicate']", reuse),
                )
            }
        # 同步调用：启动命令跑到静止即返回——state=completed 带 result；仍在跑
        # result=null（按 instance_id 用 query_instance 轮询）
        result = runtime.start_process_result(
            code,
            start_user=text_or_none(args, "start_user") or actor,
            variables=dict_or_none(args, "variables"),
            business_key=text_or_none(args, "business_key"),
            major=int_or_none(args, "major"),
            revision=int_or_none(args, "revision"),
            idempotency_key=text_or_none(args, "idempotency_key"),
            reuse=cast("Literal['reject', 'return_existing', 'allow_duplicate']", reuse),
            sync=True,
        )
        return result.model_dump(mode="json")

    def query_instance(args: dict[str, Any]) -> Any:
        instance_id = text(args, "instance_id", required=True)
        instance = runtime.get_instance(instance_id)
        # 流程响应结果信封（completed 恒有；未完成为 null）
        envelope = runtime.instance_result(instance_id).result
        return {
            "instance": instance.model_dump(mode="json"),
            "variables": runtime.variables_of(instance_id),
            "result": envelope.model_dump(mode="json") if envelope is not None else None,
        }

    def signal_instance(args: dict[str, Any]) -> Any:
        return _signal_instance(engine, text(args, "instance_id", required=True), args)

    def update_instance_variables(args: dict[str, Any]) -> Any:
        updates = args.get("updates")
        if not isinstance(updates, dict):
            raise McpToolError("updates 必填（{name: value} 合并写）")
        return runtime.update_variables(
            text(args, "instance_id", required=True),
            updates,
            actor=require_actor(args),
            reason=text(args, "reason"),
        )

    lifecycle_schema = {
        "type": "object",
        "properties": {
            "instance_id": {"type": "string"},
            "actor": {"type": "string", "description": "操作者（裸 id）"},
            "reason": {"type": "string"},
        },
        "required": ["instance_id", "actor"],
    }
    return [
        ToolSpec(
            name="start_instance",
            description=(
                "发起流程实例（定义快照；幂等三策略）。sync=true 同步调用：纯自动流程"
                "在启动命令内跑完即返回 {instance_id, state, result}（流程响应契约的"
                "结果信封）；含人工任务/等待则 state=running、result=null，按 "
                "query_instance 轮询。定义声明 invocation=async 时同步请求报参数错。"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "actor": {"type": "string"},
                    "start_user": {"type": "string"},
                    "variables": {"type": "object"},
                    "business_key": {"type": "string"},
                    "major": {"type": "integer"},
                    "revision": {"type": "integer"},
                    "idempotency_key": {"type": "string"},
                    "sync": {"type": "boolean"},
                    "reuse": {
                        "type": "string",
                        "enum": ["reject", "return_existing", "allow_duplicate"],
                    },
                },
                "required": ["code", "actor"],
            },
            handler=start_instance,
        ),
        ToolSpec(
            name="query_instance",
            description="实例概要 + 变量值全集 + 结果信封 result（只读；未完成为 null）",
            input_schema={
                "type": "object",
                "properties": {"instance_id": {"type": "string"}},
                "required": ["instance_id"],
            },
            handler=query_instance,
        ),
        ToolSpec(
            name="signal_instance",
            description="向指定实例的等待节点投递消息（回执核验防串单）",
            input_schema={
                "type": "object",
                "properties": {
                    "instance_id": {"type": "string"},
                    "name": {"type": "string"},
                    "correlation_key": {"type": "string"},
                    "payload": {"type": "object"},
                    "message_id": {"type": "string"},
                },
                "required": ["instance_id", "name"],
                # 多实例等同一信号时本工具只消费目标实例（防串单）
            },
            handler=signal_instance,
        ),
        ToolSpec(
            name="pause_instance",
            description="暂停实例（timer 冻结；消息落缓冲）",
            input_schema=lifecycle_schema,
            handler=_lifecycle("pause"),
        ),
        ToolSpec(
            name="resume_instance",
            description="恢复暂停实例（timer 顺延；补消费挂起期缓冲消息）",
            input_schema=lifecycle_schema,
            handler=_lifecycle("resume"),
        ),
        ToolSpec(
            name="cancel_instance",
            description=(
                "取消实例（终态 cancelled；级联撤未完令牌与未结算子实例，"
                "暂停/挂起中一律允许；与 REST /v2/instances/{id}/cancel 同语义）"
            ),
            input_schema=lifecycle_schema,
            handler=_lifecycle("cancel"),
        ),
        ToolSpec(
            name="terminate_instance",
            description=(
                "终止实例（终态 terminated；管理员砍树，级联子实例并联动关闭 open 故障单；"
                "与 REST /v2/instances/{id}/terminate 同语义）"
            ),
            input_schema=lifecycle_schema,
            handler=_lifecycle("terminate"),
        ),
        ToolSpec(
            name="update_instance_variables",
            description="外部受控改值（三门槛：白名单/类型/非终态；发 variables_updated）",
            input_schema={
                "type": "object",
                "properties": {
                    "instance_id": {"type": "string"},
                    "updates": {"type": "object"},
                    "actor": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["instance_id", "updates", "actor"],
            },
            handler=update_instance_variables,
        ),
    ]
