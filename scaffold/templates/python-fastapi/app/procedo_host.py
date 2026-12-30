"""hostkit 接线（E＝engine-owned）：待办/办理/已办/撤回/证据/错误映射。

登录态函数 ``current_user(request)`` 由宿主（H＝app/main.py）注入；
所有路由以 JSON 返回，HTML 只是消费同一 JSON 的外壳（C14 同源）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from procedo.api import KNOWN_TASK_ACTIONS, ProcedoError, ProcessEngine, dispatch_task_action
from procedo.contrib import hostkit

INDEX_HTML = """<!doctype html><html><meta charset="utf-8"><title>procedo 应用</title>
<body>
<h3>待办（页面只调 /api/todos JSON）</h3>
身份：<input id="me" value="u_bob"> <button onclick="loadTodos()">刷新</button>
<pre id="out"></pre>
<script>
async function loadTodos(){
  const me = document.getElementById('me').value;
  const r = await fetch('/api/todos?as=' + encodeURIComponent(me));
  document.getElementById('out').textContent = JSON.stringify(await r.json(), null, 2);
}
loadTodos();
</script></body></html>"""


def install_error_handlers(app: FastAPI) -> None:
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
) -> APIRouter:
    router = APIRouter()

    @router.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse(INDEX_HTML)

    @router.get("/api/todos")
    def todos(request: Request) -> dict[str, Any]:
        user = current_user(request)
        return {
            "user": user,
            "items": [i.model_dump(mode="json") for i in hostkit.todo_list(engine, user)],
        }

    @router.post("/api/todos/{task_id}/{action}")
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

    @router.get("/api/done")
    def done(request: Request) -> dict[str, Any]:
        user = current_user(request)
        return {
            "user": user,
            "withdraw_enabled": allow_withdraw,
            "items": [i.model_dump(mode="json") for i in hostkit.done_list(engine, user)],
        }

    @router.get("/api/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:
        return hostkit.evidence(engine, instance_id).model_dump(mode="json")

    if allow_withdraw:

        @router.post("/api/done/{task_id}/withdraw")
        def withdraw(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
            actor = current_user(request)
            engine.task.withdraw(task_id, actor, str(body.get("comment") or "").strip())
            return {"ok": True}

    return router
