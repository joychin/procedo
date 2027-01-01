"""E 引擎接线面：可挂载的纯 JSON 待办/已办/撤回/证据路由与错误映射。

本模块不 import ``app.*`` 或业务单据模块，不读写 ``app.state``，不自行注册全局异常处理器、
``/`` 页面或 StaticFiles——这些全部由 H 组合根显式装配。可整文件同步到参考实现目录使用。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from procedo.api import KNOWN_TASK_ACTIONS, ProcedoError, ProcessEngine, dispatch_task_action
from procedo.contrib import hostkit

CurrentUser = Callable[[Request], str]


def normalize_api_prefix(api_prefix: str) -> str:
    """规范化 E 路由前缀（``"/api/"`` → ``"/api"``；``""`` 或 ``"/"`` → 空前缀）。"""
    prefix = api_prefix.strip().rstrip("/")
    if prefix and not prefix.startswith("/"):
        raise ValueError(f"api_prefix 必须以 / 开头：{api_prefix!r}")
    return prefix


def install_error_handlers(app: FastAPI) -> None:
    """由宿主在顶层 FastAPI 实例上显式调用一次（统一引擎错误与宿主 4xx 的错误体形状）。"""

    @app.exception_handler(ProcedoError)
    async def _engine_err(_: Request, exc: ProcedoError) -> JSONResponse:
        return JSONResponse(
            status_code=hostkit.http_status_for(exc),
            content=hostkit.problem_body(exc),
        )

    @app.exception_handler(HTTPException)
    async def _host_err(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"host.{exc.status_code}",
                    "message": str(exc.detail),
                    "details": {},
                }
            },
        )


def _step(body: dict[str, Any], comment: str) -> dict[str, Any]:
    return {
        "comment": comment,
        "variables": body.get("variables"),
        "target": body.get("target"),
        "to": body.get("to"),
        "users": body.get("users"),
        "opinion": body.get("opinion"),
    }


def build_router(
    engine: ProcessEngine,
    current_user: Callable[[Request], str],
    *,
    allow_withdraw: bool = True,
    api_prefix: str = "/api",
) -> APIRouter:
    """构造纯 JSON 待办路由（不触碰宿主 app 的 state、异常处理器与页面路由）。"""
    base = normalize_api_prefix(api_prefix)
    router = APIRouter()

    @router.get(f"{base}/todos")
    def todos(request: Request) -> dict[str, Any]:
        user = current_user(request)
        return {
            "user": user,
            "items": [i.model_dump(mode="json") for i in hostkit.todo_list(engine, user)],
        }

    @router.post(base + "/todos/{task_id}/{action}")
    def act(task_id: str, action: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        actor = current_user(request)
        if action not in KNOWN_TASK_ACTIONS:
            raise HTTPException(422, f"未知动作：{action}")
        task = engine.task.get_task(task_id)
        if task is None:
            raise HTTPException(404, "任务不存在或已办结")
        decision = hostkit.may_act(task, actor, action)
        if not decision.allowed:
            raise HTTPException(decision.status or 403, decision.reason)
        comment = str(body.get("comment") or "").strip()
        if action == "reject" and not comment:
            raise HTTPException(422, "驳回必须填写理由")
        dispatch_task_action(engine, task_id, action, actor=actor, step=_step(body, comment))
        return {"ok": True}

    @router.get(f"{base}/done")
    def done(request: Request) -> dict[str, Any]:
        user = current_user(request)
        return {
            "user": user,
            "withdraw_enabled": allow_withdraw,
            "items": [i.model_dump(mode="json") for i in hostkit.done_list(engine, user)],
        }

    @router.get(f"{base}/cc")
    def cc(request: Request) -> dict[str, Any]:
        user = current_user(request)
        return {
            "user": user,
            "items": [i.model_dump(mode="json") for i in hostkit.cc_list(engine, user)],
        }

    @router.post(base + "/cc/{cc_id}/read")
    def cc_read(cc_id: str, request: Request) -> dict[str, Any]:
        actor = current_user(request)
        engine.task.mark_cc_read(cc_id, actor)
        return {"ok": True}

    @router.get(base + "/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:
        return hostkit.evidence(engine, instance_id).model_dump(mode="json")

    if allow_withdraw:

        @router.post(base + "/done/{task_id}/withdraw")
        def withdraw(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
            actor = current_user(request)
            engine.task.withdraw(task_id, actor, str(body.get("comment") or "").strip())
            return {"ok": True}

    return router
