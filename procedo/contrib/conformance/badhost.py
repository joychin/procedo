"""BadHost 自检（§4.5）：8 个典型宿主坏味道开关，证明判例真的能抓坏实现。

每个开关构造一个带缺陷的参考宿主并跑全套判例，断言期望的失败判例集合被精确命中
（集合非空即证明被杀死；精确集合同时证明不误伤无关判例）。BadHost 用 world
流程作为其业务流，因此配置走 ``world.start = "engine"``，真实可复现。
"""

from __future__ import annotations

import tempfile
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from procedo.api import (
    KNOWN_TASK_ACTIONS,
    EngineConfig,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    dispatch_task_action,
    load_definition_file,
)
from procedo.contrib import cel_vocabulary, hostkit
from procedo.contrib.conformance.config import ConformanceConfig
from procedo.contrib.conformance.coverage import resolve_world_dir
from procedo.contrib.conformance.runner import ConformanceReport, run_conformance
from procedo.contrib.conformance.transport import Reply, Transport

BADHOST_SWITCHES: dict[str, str] = {
    "no_user_filter": "待办不按登录人过滤",
    "trust_body_actor": "信任 body.actor 冒充身份",
    "no_403": "越权不返 403",
    "no_reject_reason": "驳回不校验理由",
    "hardcoded_actions": "按钮写死而非来自 available_actions",
    "everything_500": "引擎错误一律吞成 500",
    "pool_includes_claimed": "池列表混入已被他人认领的任务",
    "no_evidence": "证据面缺面/不一致",
    "card_no_authz": "卡片回调不校验点击人是否办理人（越权也办）",
}

# 开关 → 精确预期变红判例 id 集合。7 个开关严格 1 对 1；
# everything_500 同属「引擎错误→HTTP 状态映射」轴，同时击穿 C8 与 C12
# （两者都要求引擎拒绝映射 4xx 而非 500）。
EXPECTED_KILL: dict[str, set[str]] = {
    "no_user_filter": {"todo.filter_by_user"},
    "trust_body_actor": {"actor.not_forgeable"},
    "no_403": {"authz.not_assignee_403"},
    "no_reject_reason": {"reject.reason_required"},
    "hardcoded_actions": {"actions.from_engine"},
    "everything_500": {"errors.typed_mapping", "withdraw.own_only_and_one_vote"},
    "pool_includes_claimed": {"todo.pool_only_unclaimed"},
    "no_evidence": {"evidence.three_faces"},
    "card_no_authz": {"card.callback_safety"},
}

_ORG: dict[str, Any] = {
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


def _todo_dict(task: Any, claimable: bool) -> dict[str, Any]:
    return hostkit.TodoItem(
        task_id=task.id,
        instance_id=task.instance_id,
        activity_code=task.activity_code,
        name=task.name,
        task_type=task.task_type,
        assignee=task.assignee,
        available_actions=list(task.available_actions),
        claimable=claimable,
        priority=task.priority,
        due_at=task.due_at,
    ).model_dump(mode="json")


def create_badhost(db_file: str, switch: str) -> FastAPI:
    if switch != "clean" and switch not in BADHOST_SWITCHES:
        raise ValueError(f"未知 BadHost 开关：{switch}（可选 {sorted(BADHOST_SWITCHES)}）")
    world = resolve_world_dir()
    org = StaticOrgDirectory.from_yaml(world / "org.yaml")
    engine = ProcessEngine(
        EngineConfig(db_file=db_file, org=org, expression_functions=cel_vocabulary(org))
    )
    for path in sorted((world / "flows").glob("*.json")):
        engine.repository.deploy(
            load_definition_file(path, create_registry()), published_by="badhost"
        )

    app = FastAPI(title=f"BadHost({switch})")

    @app.exception_handler(ProcedoError)
    async def _engine_err(_: Request, exc: ProcedoError) -> JSONResponse:
        code = 500 if switch == "everything_500" else hostkit.http_status_for(exc)
        return JSONResponse(
            status_code=code,
            content={"error": {"code": exc.__class__.__name__, "message": str(exc)}},
        )

    def _user(request: Request) -> str:
        u = request.query_params.get("as") or ""
        if u not in _ORG["users"]:
            raise HTTPException(401, "未登录")
        return u

    @app.get("/api/todos")
    def todos(request: Request) -> dict[str, Any]:
        user = _user(request)
        if switch == "no_user_filter":
            items = [_todo_dict(t, False) for t in engine.task.list_tasks() if t.assignee != ""] + [
                _todo_dict(t, True) for t in engine.task.list_tasks(assignee="")
            ]
        else:
            items = [i.model_dump(mode="json") for i in hostkit.todo_list(engine, user)]
        if switch == "pool_includes_claimed":
            known = {i["task_id"] for i in items}
            for t in engine.task.list_tasks(candidate=user):
                if t.id not in known:
                    items.append(_todo_dict(t, True))
                    known.add(t.id)
        payload = []
        for d in items:
            d = dict(d)
            d["available_actions"] = d.get("available_actions", [])
            if switch == "hardcoded_actions":
                d["available_actions"] = ["complete"] if d["available_actions"] else []
            payload.append(d)
        return {"user": user, "items": payload}

    @app.post("/api/todos/{task_id}/{action}")
    def act(task_id: str, action: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        session_user = _user(request)
        effective = (
            str(body.get("actor") or session_user) if switch == "trust_body_actor" else session_user
        )
        if action not in KNOWN_TASK_ACTIONS:
            raise HTTPException(422, f"未知动作：{action}")
        task = engine.task.get_task(task_id)
        if task is None:
            raise HTTPException(404, "任务不存在或已办结")
        decision = hostkit.may_act(task, effective, action)
        if not decision.allowed and switch != "no_403":
            raise HTTPException(decision.status or 403, decision.reason)
        comment = str(body.get("comment") or "").strip()
        if action == "reject" and not comment and switch != "no_reject_reason":
            raise HTTPException(422, "驳回必须填写理由")
        step = {k: body.get(k) for k in ("variables", "target", "to", "users", "opinion")}
        step["comment"] = comment
        dispatch_task_action(engine, task_id, action, actor=effective, step=step)
        return {"ok": True}

    @app.post("/api/done/{task_id}/withdraw")
    def withdraw(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _user(request)
        actor = str(body.get("actor") or user) if switch == "trust_body_actor" else user
        engine.task.withdraw(task_id, actor, str(body.get("comment") or "").strip())
        return {"ok": True}

    @app.get("/api/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:
        data = hostkit.evidence(engine, instance_id).model_dump(mode="json")
        if switch == "no_evidence":
            data.pop("route_decisions", None)
        return data

    @app.post("/api/cards/callback")
    def card_callback(body: dict[str, Any]) -> dict[str, Any]:
        raw_ev = body.get("event")
        ev: dict[str, Any] = raw_ev if isinstance(raw_ev, dict) else {}
        raw_op = ev.get("operator")
        operator: dict[str, Any] = raw_op if isinstance(raw_op, dict) else {}
        open_id = str(body.get("open_id") or operator.get("open_id") or "")
        act_raw = ev.get("action") or body.get("action")
        action_obj: dict[str, Any] = act_raw if isinstance(act_raw, dict) else {}
        raw_val = action_obj.get("value") or body.get("value")
        value: dict[str, Any] = raw_val if isinstance(raw_val, dict) else {}
        task_id = str(value.get("task_id") or "")
        action = str(value.get("action") or "complete")
        task = engine.task.get_task(task_id)
        if task is None:
            return {"toast": {"type": "info", "content": "已处理"}}
        decision = hostkit.may_act(task, open_id, action)
        if not decision.allowed and switch != "card_no_authz":
            return {"toast": {"type": "error", "content": decision.reason}}
        try:
            dispatch_task_action(engine, task_id, action, actor=open_id, step={"comment": ""})
        except ProcedoError as exc:
            return {"toast": {"type": "info", "content": str(exc)}}
        return {"toast": {"type": "success", "content": "已处理"}}

    @app.get("/")
    def index() -> HTMLResponse:
        return HTMLResponse("<script>fetch('/api/todos')</script>")

    return app


def testclient_transport(client: Any) -> Transport:
    """把 FastAPI TestClient 适配成 conformance Transport。"""

    def _send(
        method: str,
        url: str,
        params: dict[str, str],
        headers: dict[str, str],
        json_body: Any,
    ) -> Reply:
        r = client.request(method, url, params=params, headers=headers, json=json_body)
        try:
            body = r.json()
        except Exception:
            body = None
        return Reply(status=r.status_code, body=body, text=r.text)

    return _send


def run_one_badhost(switch: str | None) -> ConformanceReport:
    from fastapi.testclient import TestClient

    tmp = tempfile.mkdtemp(prefix="badhost_")
    db_file = f"{tmp}/procedo.db"
    app = create_badhost(db_file, switch or "clean")
    transport = testclient_transport(TestClient(app))
    cfg = ConformanceConfig.model_validate(
        {
            "app": {
                "base_url": "http://testserver",
                "auth": {"type": "query", "name": "as"},
                "routes": {
                    "todos": ["GET", "/api/todos"],
                    "act": ["POST", "/api/todos/{task_id}/{action}"],
                    "evidence": ["GET", "/api/evidence/{instance_id}"],
                    "done": ["GET", "/api/done"],
                    "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
                    "page": ["GET", "/"],
                    "card": ["POST", "/api/cards/callback"],
                },
            },
            "engine": {"mode": "db", "db_file": db_file},
            "world": {"start": "engine"},
            "allow_withdraw": True,
        }
    )
    return run_conformance(cfg, transport=transport)


def run_badhost_selftest() -> dict[str, Any]:
    """跑基线（应全绿）+ 8 开关（每个失败集 == EXPECTED_KILL）。返回自检报告。"""
    baseline = run_one_badhost(None)
    kills: dict[str, list[str]] = {}
    for switch in BADHOST_SWITCHES:
        rep = run_one_badhost(switch)
        kills[switch] = sorted(r.id for r in rep.failed)
    mismatches = {
        s: {"expected": sorted(EXPECTED_KILL[s]), "got": kills[s]}
        for s in BADHOST_SWITCHES
        if set(kills[s]) != EXPECTED_KILL[s]
    }
    return {
        "ok": baseline.ok and not mismatches,
        "baseline_ok": baseline.ok,
        "baseline_failures": [r.id for r in baseline.failed],
        "kills": kills,
        "mismatches": mismatches,
    }
