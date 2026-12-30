"""REST /v2 instances 面：发起（含同步调用）/搜索/动作/实例级 signal/变量/结果查询。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from procedo.api import InstanceInfo, InstanceResult, NotFoundError, ProcessEngine
from procedo.contrib.rest._common import (
    RestConflictError,
    RestRequestError,
    actor_of,
    bool_or,
    dict_of,
    dump,
    encode_offset,
    int_or_none,
    page_request,
    reuse_of,
    str_or_none,
    text_of,
)
from procedo.contrib.rest._responses import (
    CursorPage,
    InstanceAck,
    InstanceCreated,
    SignalReceipt,
)

__all__ = ["register_instance_routes", "signal_waiting_instance"]

# 实例状态词表（InstanceState 值集）：拼错即 422，不静默空列表
_INSTANCE_STATES = (
    "running",
    "paused",
    "suspended",
    "completed",
    "cancelled",
    "terminated",
    "failed",
)


def register_instance_routes(app: FastAPI, engine: ProcessEngine) -> None:
    runtime = engine.runtime
    history = engine.history

    @app.post(
        "/v2/instances",
        response_model=InstanceCreated,
        responses={
            202: {
                "model": InstanceResult,
                "description": "sync=true 且流程未在启动命令内跑完（含人工任务/等待）："
                "返回 instance_id/state（result=null），按 result 端点轮询",
            }
        },
        description=(
            "发起实例。缺省异步：200 返回 `{instance_id}`。body.sync=true 请求同步调用："
            "流程在启动命令内跑完则 200 返回 InstanceResult（带 result 信封），"
            "否则 202 返回 InstanceResult（state=running，result=null）；"
            "定义声明 invocation=async 时同步请求 422。"
        ),
    )
    def start_instance(request: Request, body: dict[str, Any]) -> Any:
        code = str_or_none(body.get("code"), "code")
        if not code:
            raise RestRequestError("body.code 必填（流程定义编码）")
        variables = body.get("variables")
        if variables is not None and not isinstance(variables, dict):
            raise RestRequestError(
                f"variables 须为对象（{{name: value}}），收到 {type(variables).__name__}"
            )
        start_user = str_or_none(body.get("start_user"), "start_user") or actor_of(request, body)
        major = int_or_none(body.get("major"), "major")
        revision = int_or_none(body.get("revision"), "revision")
        idempotency_key = str_or_none(body.get("idempotency_key"), "idempotency_key")
        reuse = reuse_of(body.get("reuse"))
        business_key = str_or_none(body.get("business_key"), "business_key")
        if not bool_or(body.get("sync"), "body.sync", False):
            instance_id = runtime.start_process(
                code,
                start_user=start_user,
                variables=variables,
                business_key=business_key,
                major=major,
                revision=revision,
                idempotency_key=idempotency_key,
                reuse=reuse,
            )
            return {"instance_id": instance_id}
        # 同步调用：不等待、不开线程——启动命令同步跑到静止，终态即带结果
        # 返回 200；仍在跑（auto 流程含人工任务/等待）202 交调用方轮询 result 端点
        result = runtime.start_process_result(
            code,
            start_user=start_user,
            variables=variables,
            business_key=business_key,
            major=major,
            revision=revision,
            idempotency_key=idempotency_key,
            reuse=reuse,
            sync=True,
        )
        return JSONResponse(
            status_code=200 if result.result is not None else 202, content=dump(result)
        )

    @app.get("/v2/instances/{instance_id}/result", response_model=InstanceResult)
    def instance_result(instance_id: str) -> Any:
        """结果查询：状态 + 结果信封（completed 恒有 result；未完成为 null）。"""
        return dump(runtime.instance_result(instance_id))

    @app.post("/v2/instances/search", response_model=CursorPage[InstanceInfo])
    def instances_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        offset, limit = page_request(body.get("page"))
        # limit+1 余量探测：修前取数窗口恰好 offset+limit，
        # has_more 恒 False——next_cursor 恒 None，第二页数据不可达
        state = flt.get("state")
        if state is not None and state not in _INSTANCE_STATES:
            raise RestRequestError(
                f"filter.state 不合法：{state!r}（可选 {', '.join(_INSTANCE_STATES)} 或 null）"
            )
        rows = history.instances(
            state=state,
            definition_code=str_or_none(flt.get("definition_code"), "filter.definition_code"),
            offset=offset,
            limit=limit + 1,
            include_simulated=bool_or(
                flt.get("include_simulated"), "filter.include_simulated", False
            ),
        )
        has_more = len(rows) > limit
        return {
            "items": [dump(row) for row in rows[:limit]],
            "next_cursor": encode_offset(offset + limit) if has_more else None,
        }

    @app.get("/v2/instances/{instance_id}", response_model=InstanceInfo)
    def instance_detail(instance_id: str) -> Any:
        return dump(runtime.get_instance(instance_id))

    def _state_action(action: str) -> None:
        method = getattr(runtime, f"{action}_process")

        def handler(request: Request, instance_id: str, body: dict[str, Any]) -> dict[str, Any]:
            method(
                instance_id,
                actor=actor_of(request, body),
                reason=text_of(body.get("reason"), "body.reason"),
            )
            return {"instance_id": instance_id, "action": action}

        app.post(f"/v2/instances/{{instance_id}}/{action}", response_model=InstanceAck)(handler)

    for _action in ("pause", "resume", "cancel", "terminate"):
        _state_action(_action)

    @app.post("/v2/instances/{instance_id}/signal", response_model=SignalReceipt)
    def signal(instance_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return signal_waiting_instance(engine, instance_id, body)

    @app.get("/v2/instances/{instance_id}/variables")
    def variables_of(instance_id: str) -> dict[str, Any]:
        return runtime.variables_of(instance_id)

    @app.patch("/v2/instances/{instance_id}/variables")
    def update_variables(
        request: Request, instance_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        updates = body.get("updates")
        if not isinstance(updates, dict):
            updates = {k: v for k, v in body.items() if k not in ("actor", "reason")}
        try:
            return runtime.update_variables(
                instance_id,
                updates,
                actor=actor_of(request, body),
                reason=text_of(body.get("reason"), "body.reason"),
            )
        except NotFoundError as exc:
            # 终态/暂停拒绝以 InstanceNotFoundError 表达：
            # 实例其实存在——重查区分真 404 与状态冲突 409
            try:
                runtime.get_instance(instance_id)
            except NotFoundError:
                raise
            raise RestConflictError(str(exc)) from exc

    @app.get(
        "/v2/instances/{instance_id}/variables/history",
        response_model=CursorPage[dict[str, Any]],
    )
    def variable_history(
        instance_id: str, name: str | None = None, after: str | None = None, limit: int = 50
    ) -> dict[str, Any]:
        offset, size = page_request({"after": after, "limit": limit})
        rows = [
            dump(row)
            for row in runtime.variable_history(
                instance_id, name=name, limit=size + 1, offset=offset
            )
        ]
        has_more = len(rows) > size
        return {
            "items": rows[:size],
            "next_cursor": encode_offset(offset + size) if has_more else None,
        }


def signal_waiting_instance(
    engine: ProcessEngine, instance_id: str, body: dict[str, Any]
) -> dict[str, Any]:
    """实例级 signal：按本实例 open 订阅的 (name, key) 同步关联，回执核验防串单。"""
    runtime = engine.runtime
    # 形状守卫：payload 传数组/字符串、message_id
    # 传对象在修前直达内核裸 500（dict(payload or {}) 炸、SQL 绑定错）——
    # 与同能力的 messages/publish 同口径先 422。
    name = str_or_none(body.get("name"), "body.name")
    correlation_key = str_or_none(body.get("correlation_key"), "body.correlation_key")
    payload = None if body.get("payload") is None else dict_of(body.get("payload"), "body.payload")
    message_id = str_or_none(body.get("message_id"), "body.message_id")
    runtime.get_instance(instance_id)  # 不存在 → InstanceNotFoundError（404）
    if not name:
        # 缺必填字段是 422 语义（修前 404+NotFoundError 误导
        # 「实例/订阅不存在」——同文件 start_instance 缺 code 即 422）
        raise RestRequestError("body.name 必填（等待的消息名）")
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
        instance_id=instance_id,  # 实例定向（防串单）：只消费本实例的订阅
    )
    if receipt is None or receipt.get("instance_id") != instance_id:
        # 定向关联下正常不会进此分支；剩余可达路径＝message_id 已被其他实例
        # 消费后的幂等回放——回执核验照旧拦截，错误带上实际消费者
        raise RestConflictError(
            f"消息 {name!r} 未被实例 {instance_id} 消费（回执：{receipt or '无人在等'}）"
        )
    return receipt
