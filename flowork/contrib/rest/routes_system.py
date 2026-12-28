"""REST /v2 系统面：messages / jobs（含长轮询）/ incidents / events。"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool

from flowork.api import EventInfo, JobClaim, ProcessEngine
from flowork.contrib.rest._common import (
    RestRequestError,
    actor_of,
    dict_of,
    dump,
    encode_offset,
    float_or_none,
    int_or_none,
    page_payload,
    page_request,
    str_list,
    str_or_none,
    text_of,
)
from flowork.contrib.rest._responses import (
    CursorPage,
    IncidentAck,
    JobsAck,
    JobStateAck,
    PublishAck,
)

__all__ = ["register_system_routes"]

_MAX_POLL_SECONDS = 30.0

# resolve_incident 五动作（内核 ValueError 会落 500——路由层先按词表 422）
_RESOLVE_ACTIONS = ("resume", "cancel", "retry", "skip", "fail")
# worker Job 状态词表（list_jobs 只暴露 job_kind=worker）
_JOB_STATES = ("scheduled", "running", "done", "dead_letter")


def _bounded_int(value: Any, default: int, lo: int, hi: int, name: str) -> int:
    """整型入参归一（2026-12-28 修复后复查 S4–S6）：严格整数＋界。

    修前 ``int()`` 收下 "10" 字符串与 2.9（静默截断），1e400 则 OverflowError
    裸 500；现与 int_or_none 同口径——非 int 一律 422。
    """
    number = int_or_none(value, name)
    if number is None:
        return default
    if not lo <= number <= hi:
        raise RestRequestError(f"{name} 越界（{lo}~{hi}）：{number}")
    return number


def _claim_json(claim: JobClaim) -> dict[str, Any]:
    return {
        "job_id": claim.job_id,
        "job_type": claim.job_type,
        "payload": claim.payload,
        "max_retries": claim.max_retries,
    }


def register_system_routes(app: FastAPI, engine: ProcessEngine) -> None:
    messages = engine.messages
    worker_jobs = engine.worker_jobs
    runtime = engine.runtime
    history = engine.history

    @app.post("/v2/messages/publish", response_model=PublishAck)
    def publish(body: dict[str, Any]) -> dict[str, Any]:
        name = str_or_none(body.get("name"), "body.name")
        if not name:
            raise RestRequestError("body.name 必填（消息名，非空字符串）")
        optional: dict[str, Any] = {}
        message_id = str_or_none(body.get("message_id"), "body.message_id")
        if message_id:
            optional["message_id"] = message_id
        if body.get("ttl_seconds") is not None:
            ttl = int_or_none(body.get("ttl_seconds"), "body.ttl_seconds")
            if ttl is None or ttl <= 0:
                raise RestRequestError("body.ttl_seconds 须为正整数秒数")
            optional["ttl_seconds"] = ttl
        payload = (
            None if body.get("payload") is None else dict_of(body.get("payload"), "body.payload")
        )
        matched = messages.publish_message(
            name,
            correlation_key=str_or_none(body.get("correlation_key"), "body.correlation_key") or "",
            payload=payload,
            **optional,
        )
        return {"name": name, "matched": matched}

    @app.post("/v2/messages/search", response_model=CursorPage[dict[str, Any]])
    def messages_search(body: dict[str, Any]) -> dict[str, Any]:
        """消息检索：filter={name?,
        correlation_key?（前缀）, kind: buffer|subscription?, state?（仅订阅源 open/matched）}。"""
        flt = dict_of(body.get("filter"), "filter")
        offset, limit = page_request(body.get("page"))
        kind = str_or_none(flt.get("kind"), "filter.kind")
        if kind is not None and kind not in ("buffer", "subscription"):
            raise RestRequestError("filter.kind 不合法：可选 buffer/subscription 或 null")
        state = str_or_none(flt.get("state"), "filter.state")
        if state is not None and state not in ("open", "matched"):
            raise RestRequestError("filter.state 不合法：可选 open/matched 或 null（仅订阅源）")
        rows = messages.list_messages(
            name=str_or_none(flt.get("name"), "filter.name"),
            correlation_key=str_or_none(flt.get("correlation_key"), "filter.correlation_key"),
            kind=kind,
            state=state,
            offset=offset,
            limit=limit,
        )
        # 内核返回的是「从头合并的前缀」，offset 由本层切片（review T1：
        # 修前 offset 只放大 SQL LIMIT、未切片——第二页恒第一页、游标不终止）
        return page_payload(rows, offset, limit)

    @app.post("/v2/jobs/activate", response_model=JobsAck)
    async def activate(body: dict[str, Any]) -> dict[str, Any]:
        """长轮询领活：request_timeout 秒内无活则轮询等待（上限 30s，0=立即返回）。"""
        job_types = str_list(body.get("job_types"), "body.job_types")
        worker_id = text_of(body.get("worker_id"), "body.worker_id")
        if not worker_id:
            raise RestRequestError("body.worker_id 必填")
        # float_or_none 已拒 NaN/inf（修前 min(nan,30)=nan → while 永不退出、
        # 每请求占死一个线程池线程的请求级 DoS）
        timeout = min(
            float_or_none(body.get("request_timeout"), "body.request_timeout") or 0.0,
            _MAX_POLL_SECONDS,
        )
        max_claims = _bounded_int(body.get("max"), 10, 1, 1000, "body.max")
        visibility = _bounded_int(
            body.get("visibility_timeout_seconds"),
            300,
            1,
            86_400,
            "body.visibility_timeout_seconds",
        )
        deadline = time.monotonic() + timeout
        while True:
            # 同步写命令移线程池：activate_jobs 走 engine.execute（写事务），
            # SQLite 锁竞争时在事件循环线程上会卡死全部 /v2 请求（review T7）
            claims = await run_in_threadpool(
                worker_jobs.activate_jobs,
                job_types,
                worker_id=worker_id,
                max=max_claims,
                visibility_timeout_seconds=visibility,
            )
            if claims or time.monotonic() >= deadline:
                return {"jobs": [_claim_json(claim) for claim in claims]}
            await asyncio.sleep(0.5)  # async 等待：修前同步 sleep 占死线程池

    @app.post("/v2/jobs/{job_id}/complete", response_model=JobStateAck)
    def complete_job(job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        # 形状守卫（修复后复查 S4）：output 传数组/字符串修前直达 dict(output) 裸 500
        output = None if body.get("output") is None else dict_of(body.get("output"), "body.output")
        worker_jobs.complete_job(
            job_id, worker_id=text_of(body.get("worker_id"), "body.worker_id"), output=output
        )
        return {"job_id": job_id, "state": "done"}

    @app.post("/v2/jobs/{job_id}/fail", response_model=JobStateAck)
    def fail_job(job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        # 形状守卫（修复后复查 S7/S8）：修前 retries 收下 "3"/2.9、1e400 的
        # retries/backoff_seconds 裸 500（int() 的 OverflowError、timedelta(inf)）
        state = worker_jobs.fail_job(
            job_id,
            worker_id=text_of(body.get("worker_id"), "body.worker_id"),
            error=text_of(body.get("error"), "body.error"),
            retries=int_or_none(body.get("retries"), "body.retries"),
            backoff_seconds=float_or_none(body.get("backoff_seconds"), "body.backoff_seconds"),
        )
        return {"job_id": job_id, "state": state}

    @app.post("/v2/jobs/search", response_model=CursorPage[dict[str, Any]])
    def jobs_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        offset, limit = page_request(body.get("page"))
        state = str_or_none(flt.get("state"), "filter.state")
        if state is not None and state not in _JOB_STATES:
            raise RestRequestError(
                f"filter.state 不合法：{state!r}（可选 {', '.join(_JOB_STATES)} 或 null）"
            )
        rows = engine.worker_jobs.list_jobs(
            state=state,
            job_type=str_or_none(flt.get("job_type"), "filter.job_type"),
            instance_id=str_or_none(flt.get("instance_id"), "filter.instance_id"),
            offset=offset,
            limit=limit + 1,
        )
        has_more = len(rows) > limit
        return {
            "items": rows[:limit],
            "next_cursor": encode_offset(offset + limit) if has_more else None,
        }

    @app.post("/v2/incidents/search", response_model=CursorPage[dict[str, Any]])
    def incidents_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        rows = runtime.list_incidents(str_or_none(flt.get("instance_id"), "filter.instance_id"))
        offset, limit = page_request(body.get("page"))
        return page_payload(rows, offset, limit)

    @app.post("/v2/incidents/{incident_id}/resolve", response_model=IncidentAck)
    def incident_resolve(
        request: Request, incident_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        """处置故障单（五动作）——此前只有 MCP 能走，REST 运维被迫换通道。

        动作词表在路由层收敛：未知动作给 422 指路（内核 ValueError 会落 500）。
        注意两个语义边界（与 MCP 工具描述/手册 07 同文）：skip 会取消故障节点
        前驱/同节点上仍在办的待办（by=incident:skip）；首节点失败产生的孤儿
        故障单（实例未落库）只有 resume/retry 能关。
        """
        action = str_or_none(body.get("action"), "body.action") or "resume"
        if action not in _RESOLVE_ACTIONS:
            raise RestRequestError(
                f"body.action 不合法：{action!r}（可选 {', '.join(_RESOLVE_ACTIONS)}）"
            )
        runtime.resolve_incident(incident_id, action=action, actor=actor_of(request, body))
        return {"incident_id": incident_id, "action": action, "resolved": True}

    @app.post("/v2/events/search", response_model=CursorPage[EventInfo])
    def events_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        offset, limit = page_request(body.get("page"))
        # limit+1 余量探测：修前 next_cursor 恒 None（同 instances）
        rows = history.events(
            str_or_none(flt.get("instance_id"), "filter.instance_id"),
            limit=limit + 1,
            offset=offset,
        )
        has_more = len(rows) > limit
        return {
            "items": [dump(row) for row in rows[:limit]],
            "next_cursor": encode_offset(offset + limit) if has_more else None,
        }
