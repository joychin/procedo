# procedo-reference: feishu_card@0.4.0
"""飞书卡片 + 移动审批 H5 参考实现（不进 wheel，随 sdist 分发；拷进你的项目再改）。

跑起来（仓库根目录）：
    uv run uvicorn examples.feishu_card.feishu_card:app --port 8022

包含：
- 飞书卡片 webhook 回调 ``POST /api/cards/callback``（验签 / open_id 映射 / may_act / 3 秒回执 /
  迟到与过期引导 / 先回执后更新 token 卡）与 outbox 推卡泵 ``FeishuCardAdapter.pump()``；
- 响应式 H5：``/m``（移动待办列表）与 ``/task/{task_id}``（审批详情页，动作按钮来自引擎
  ``available_actions``，承接驳回理由 / 转办 / 卡片过期等复杂交互）；
- 与待办中心同契约的 JSON 三面 + 已办/撤回 + ``POST /api/claims`` 业务发起，因此可直接跑满
  conformance 14 条判例（含 C13 卡片回调）。
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from examples.feishu_card.adapter import FeishuCardAdapter
from examples.feishu_card.h5_pages import MOBILE_INDEX_HTML, TASK_DETAIL_HTML
from procedo.api import (
    KNOWN_TASK_ACTIONS,
    EngineConfig,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    dispatch_task_action,
    load_definition,
)
from procedo.contrib import cel_vocabulary, hostkit

ORG: dict[str, Any] = {
    "users": {
        "u_zhang": {"manager": "u_bob", "department": "d_eng", "roles": ["employee"]},
        "u_bob": {"manager": "u_ceo", "department": "d_eng", "roles": ["manager"]},
        "u_fin1": {"manager": "u_ceo", "department": "d_fin", "roles": ["finance"]},
        "u_fin2": {"manager": "u_ceo", "department": "d_fin", "roles": ["finance"]},
        "u_ceo": {"department": "d_all", "roles": ["ceo"]},
    },
    "departments": {
        "d_eng": {"head": "u_bob", "parent": "d_all"},
        "d_fin": {"head": "u_ceo", "parent": "d_all"},
        "d_all": {"head": "u_ceo"},
    },
    "admins": ["u_ceo"],
}

FLOW: dict[str, Any] = {
    "code": "mobile_expense",
    "name": "移动报销审批",
    "variables": [
        {"name": "amount", "type": "number", "label": "金额"},
        {"name": "reject_reason", "type": "string", "label": "驳回理由"},
    ],
    "input": {
        "type": "object",
        "properties": {"amount": {"type": "number"}},
        "required": ["amount"],
    },
    "nodes": [
        {"code": "start", "name": "提交报销", "kind": "start"},
        {
            "code": "manager",
            "name": "经理审批",
            "kind": "user_task",
            "assignee": "manager_of(initiator)",
            "reject_target": "start",
        },
        {"code": "route", "name": "金额分流", "kind": "branch", "route_mode": "first_match"},
        {
            "code": "finance",
            "name": "财务复核（候选池）",
            "kind": "user_task",
            "candidate_groups": ["'role:finance'"],
        },
        {"code": "notify", "name": "结果知会", "kind": "cc_task", "recipients": ["initiator"]},
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "manager"},
        {"source": "manager", "target": "route"},
        {"source": "route", "target": "finance", "condition": "amount > 5000"},
        {"source": "route", "target": "notify", "is_default": True},
        {"source": "finance", "target": "notify"},
        {"source": "notify", "target": "end"},
    ],
}

# 演示：候选池收件人展开（真实宿主按 role/org 候选组查自己的组织目录展开）
POOL_RECIPIENTS = ["u_fin1", "u_fin2"]


def create_app(
    db_dir: str | Path | None = None,
    *,
    allow_withdraw: bool = True,
    encrypt_key: str = "",
    open_id_to_user: dict[str, str] | None = None,
    user_to_open_id: dict[str, str] | None = None,
    allow_unmapped_passthrough: bool = True,
    h5_base_url: str = "http://127.0.0.1:8022",
) -> FastAPI:
    work = Path(db_dir or tempfile.mkdtemp(prefix="feishu_card_"))
    org = StaticOrgDirectory.from_dict(ORG)
    engine = ProcessEngine(
        EngineConfig(
            db_file=str(work / "procedo.db"), org=org, expression_functions=cel_vocabulary(org)
        )
    )
    engine.repository.deploy(load_definition(json.dumps(FLOW), create_registry()))

    # 默认演示身份映射：ou_<user> ↔ <user>；宿主可传 open_id_to_user 覆盖为自己的绑定表
    default_o2u = {f"ou_{u}": u for u in ORG["users"]}
    adapter = FeishuCardAdapter(
        engine,
        h5_base_url=h5_base_url,
        encrypt_key=encrypt_key,
        open_id_to_user={**default_o2u, **(open_id_to_user or {})},
        user_to_open_id=user_to_open_id or {u: f"ou_{u}" for u in ORG["users"]},
        pool_recipients=lambda _data: list(POOL_RECIPIENTS),
        allow_unmapped_passthrough=allow_unmapped_passthrough,
    )

    claims: dict[str, dict[str, Any]] = {}
    seq = {"n": 0}
    app = FastAPI(title="procedo 飞书卡片 + 移动 H5 参考实现")
    app.state.engine = engine
    app.state.card_adapter = adapter

    def _current_user(request: Request) -> str:
        user = request.query_params.get("as") or request.headers.get("X-Actor") or ""
        if user not in ORG["users"]:
            raise HTTPException(401, "未登录（演示：?as=<用户>）")
        return user

    @app.exception_handler(ProcedoError)
    async def _engine_error(_: Request, exc: ProcedoError) -> JSONResponse:
        return JSONResponse(
            status_code=hostkit.http_status_for(exc), content=hostkit.problem_body(exc)
        )

    @app.exception_handler(HTTPException)
    async def _host_error(_: Request, exc: HTTPException) -> JSONResponse:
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

    @app.get("/")
    def root_page() -> HTMLResponse:
        return HTMLResponse(MOBILE_INDEX_HTML)

    @app.get("/m")
    def mobile_todos() -> HTMLResponse:
        return HTMLResponse(MOBILE_INDEX_HTML)

    @app.get("/task/{task_id}")
    def mobile_detail_page(task_id: str) -> HTMLResponse:
        return HTMLResponse(TASK_DETAIL_HTML)

    @app.get("/api/tasks/{task_id}")
    def task_detail(task_id: str, request: Request) -> dict[str, Any]:
        _current_user(request)
        task = engine.task.get_task(task_id)
        if task is None:
            return {"task": None, "actions": [], "instance_state": "finished"}
        specs = hostkit.describe_actions(task.available_actions)
        return {
            "task": {
                "id": task.id,
                "instance_id": task.instance_id,
                "name": task.name,
                "activity_code": task.activity_code,
                "assignee": task.assignee,
                "available_actions": list(task.available_actions),
            },
            "actions": [s.model_dump(mode="json") for s in specs],
            "instance_state": next(
                (i.state for i in engine.history.instances() if i.id == task.instance_id),
                "finished",
            ),
        }

    @app.get("/api/todos")
    def todos(request: Request) -> dict[str, Any]:
        user = _current_user(request)
        items = [i.model_dump(mode="json") for i in hostkit.todo_list(engine, user)]
        return {"user": user, "items": items}

    @app.post("/api/todos/{task_id}/{action}")
    def act(task_id: str, action: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _current_user(request)
        if action not in KNOWN_TASK_ACTIONS:
            raise HTTPException(422, f"未知动作：{action}")
        task = engine.task.get_task(task_id)
        if task is None:
            raise HTTPException(404, "任务不存在或已办结")
        decision = hostkit.may_act(task, user, action)
        if not decision.allowed:
            raise HTTPException(decision.status or 403, decision.reason)
        comment = str(body.get("comment") or "").strip()
        if action == "reject" and not comment:
            raise HTTPException(422, "驳回必须填写理由")
        dispatch_task_action(engine, task_id, action, actor=user, step=_step(body, comment))
        adapter.pump()
        return {"ok": True}

    @app.get("/api/done")
    def done(request: Request) -> dict[str, Any]:
        user = _current_user(request)
        return {
            "user": user,
            "withdraw_enabled": allow_withdraw,
            "items": [i.model_dump(mode="json") for i in hostkit.done_list(engine, user)],
        }

    if allow_withdraw:

        @app.post("/api/done/{task_id}/withdraw")
        def withdraw(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
            user = _current_user(request)
            engine.task.withdraw(task_id, user, str(body.get("comment") or "").strip())
            return {"ok": True}

    @app.get("/api/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:
        return hostkit.evidence(engine, instance_id).model_dump(mode="json")

    @app.post("/api/claims")
    def create_claim(body: dict[str, Any], request: Request) -> dict[str, Any]:
        applicant = _current_user(request)
        try:
            amount = float(body.get("amount") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "金额须为数字") from exc
        reason = str(body.get("reason") or "").strip()
        if not math.isfinite(amount) or amount <= 0 or not reason:
            raise HTTPException(422, "金额与事由必填")
        seq["n"] += 1
        claim_no = f"BX-{seq['n']:04d}"
        iid = engine.runtime.start_process(
            FLOW["code"],
            start_user=applicant,
            variables={"amount": amount, "reject_reason": ""},
            business_key=claim_no,
        )
        claims[claim_no] = {"claim_no": claim_no, "instance_id": iid}
        adapter.pump()
        return {"claim_no": claim_no, "instance_id": iid}

    @app.post("/api/cards/callback")
    async def card_callback(request: Request, background_tasks: BackgroundTasks) -> JSONResponse:
        raw = await request.body()
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            return JSONResponse(status_code=400, content={"error": "invalid json"})
        status, resp_json, defer = adapter.handle_callback(payload, raw, dict(request.headers))
        if defer is not None:
            # 先回执后更新：FastAPI BackgroundTasks 在 HTTP 响应发出后才执行
            background_tasks.add_task(defer)
        adapter.pump()
        return JSONResponse(status_code=status, content=resp_json)

    return app


def __getattr__(name: str) -> Any:
    """uvicorn examples.feishu_card.feishu_card:app 惰性默认应用（import 不建库）。"""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
