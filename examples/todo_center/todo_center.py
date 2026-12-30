# procedo-reference: todo_center@0.4.0
"""待办中心参考实现（单文件，给 AI/开发者抄改的起点；shadcn 式分源码不装包）。

跑起来：``uv run uvicorn examples.todo_center.todo_center:app --port 8021``（仓库根目录）
或 ``uv run python examples/todo_center/todo_center.py``。

本文件**只留宿主面**（登录、单据表、页面、路由）；引擎面知识（待办/已办组合、动作
标签与入参、越权判据、证据三面、错误→HTTP 映射）全部走 ``procedo.contrib.hostkit``
——端点因此只有几行，改引擎面行为不必改这里。文件首行版本戳由
tests/test_todo_center_example.py 钉住与包版本一致（scaffold 靠它判断要不要提示更新）。

待办中心六条契约（逐条在本文件落实，测试 tests/test_todo_center_example.py）：
1. 待办按登录人过滤——assigned ∪ claimable，永远服务端过滤；
2. 动作按钮只从 ``available_actions`` 渲染（服务端算好的事实，别自己推状态机）；
3. 候选池任务先 claim 再办（引擎守卫拦未认领的 complete）；
4. 驳回必须带理由（本示例还经 variables 回写 reject_reason 供重报回显）；
5. ``actor`` 来自登录态（本文件 ``_current_user`` 是演示假登录，接你的真实认证）；
6. 越权（办事的人≠被指派的人）一律 403——引擎按设计不拦，应用必须拦。

已办 / 撤回面（拍板⑦）：``GET /api/done`` + ``POST /api/done/{task_id}/withdraw``；
``allow_withdraw=False`` 时不暴露撤回端点、页面也不出按钮。撤回＝下游重跑（非直线
路径），外部副作用的幂等补偿是宿主的事，本示例不做。

证据页（/api/evidence）：task_history + route_decisions + events 三面合成
「谁在什么时候批的、条件为什么走这条边」，即「流程真跑通」的证据。
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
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
    load_definition,
)
from procedo.contrib import cel_vocabulary, hostkit

# 演示组织（真实应用：StaticOrgDirectory.from_yaml 接你的组织源）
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

# 流程定义（JSON 是唯一格式）：经理审批 → 大额进财务候选池（先认领再办） → 知会
FLOW: dict[str, Any] = {
    "code": "expense_claim",
    "name": "费用报销（待办中心示例）",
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


def _step(body: dict[str, Any], comment: str) -> dict[str, Any]:
    """body → 引擎 step 入参（键名即动作规格：comment/variables/target/to/users/opinion）。"""
    return {
        "comment": comment,
        "variables": body.get("variables"),
        "target": body.get("target"),
        "to": body.get("to"),
        "users": body.get("users"),
        "opinion": body.get("opinion"),
    }


def create_app(db_dir: str | Path | None = None, *, allow_withdraw: bool = True) -> FastAPI:
    work = Path(db_dir or tempfile.mkdtemp(prefix="todo_center_"))
    org = StaticOrgDirectory.from_dict(ORG)
    engine = ProcessEngine(
        EngineConfig(
            db_file=str(work / "procedo.db"), org=org, expression_functions=cel_vocabulary(org)
        )
    )
    engine.repository.deploy(load_definition(json.dumps(FLOW), create_registry()))
    claims: dict[str, dict[str, Any]] = {}  # 玩具单据表；真实应用=业务库（SKILL 蓝图）
    seq = {"n": 0}

    def _current_user(request: Request) -> str:
        user = request.query_params.get("as") or request.headers.get("X-Actor") or ""
        if user not in ORG["users"]:
            raise HTTPException(401, "未登录（演示：?as=<用户>，真实应用接你的登录态）")
        return user

    app = FastAPI(title="procedo 待办中心参考实现")

    @app.exception_handler(ProcedoError)
    async def _engine_error(_: Request, exc: ProcedoError) -> JSONResponse:
        """引擎错误按类型分型（404/409/422…），错误体与 REST /v2 同形状。"""
        return JSONResponse(
            status_code=hostkit.http_status_for(exc), content=hostkit.problem_body(exc)
        )

    @app.exception_handler(HTTPException)
    async def _host_error(_: Request, exc: HTTPException) -> JSONResponse:
        """宿主自拦的错误（401/403/404/422）走同一个错误体，前端只认一种形状。"""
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

    @app.post("/api/claims")
    def create_claim(body: dict[str, Any], request: Request) -> dict[str, Any]:
        applicant = _current_user(request)
        raw_amount = body.get("amount")
        try:
            amount = float(raw_amount or 0)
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
            variables={"amount": amount, "reject_reason": ""},  # 变量只放判断字段（蓝图纪律1）
            business_key=claim_no,
        )
        claims[claim_no] = {
            "instance_id": iid,
            "applicant": applicant,
            "amount": amount,
            "reason": reason,
            "status": "running",
        }
        return {"claim_no": claim_no, "instance_id": iid}

    @app.get("/api/todos")
    def todos(request: Request) -> dict[str, Any]:
        user = _current_user(request)
        items = hostkit.todo_list(engine, user)  # 契约1：assigned ∪ claimable（服务端过滤）
        return {"user": user, "items": [item.model_dump(mode="json") for item in items]}

    @app.post("/api/todos/{task_id}/{action}")
    def act(task_id: str, action: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        actor = _current_user(request)  # 契约5：actor 只认登录态，body.actor 不采信
        if action not in KNOWN_TASK_ACTIONS:
            raise HTTPException(422, f"未知动作：{action}（可选 {sorted(KNOWN_TASK_ACTIONS)}）")
        task = engine.task.get_task(task_id)
        if task is None:
            raise HTTPException(404, "任务不存在或已办结")
        decision = hostkit.may_act(task, actor, action)  # 契约6：越权 403（未认领放行给引擎）
        if not decision.allowed:
            raise HTTPException(decision.status or 403, decision.reason)
        comment = str(body.get("comment") or "").strip()
        if action == "reject" and not comment:  # 契约4：驳回理由必填（宿主策略）
            raise HTTPException(422, "驳回必须填写理由")
        dispatch_task_action(engine, task_id, action, actor=actor, step=_step(body, comment))
        return {"ok": True}

    @app.get("/api/done")
    def done(request: Request) -> dict[str, Any]:
        user = _current_user(request)
        items = hostkit.done_list(engine, user)
        return {
            "user": user,
            "withdraw_enabled": allow_withdraw,
            "items": [item.model_dump(mode="json") for item in items],
        }

    if allow_withdraw:

        @app.post("/api/done/{task_id}/withdraw")
        def withdraw(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
            actor = _current_user(request)
            # 引擎按「仅本人 approval+agree、一票一撤」拒绝（TaskNotAvailableError→409）；
            # 撤回后下游重跑，外部副作用的幂等补偿归宿主。
            engine.task.withdraw(task_id, actor, str(body.get("comment") or "").strip())
            return {"ok": True}

    @app.get("/api/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:  # 证据页三面
        return hostkit.evidence(engine, instance_id).model_dump(mode="json")

    @app.get("/")
    def index() -> HTMLResponse:
        return HTMLResponse(HTML.replace("__USERS_JSON__", json.dumps(list(ORG["users"]))))

    return app


HTML = """<!doctype html><html><meta charset="utf-8"><title>procedo 待办中心（参考实现）</title>
<style>
body{font:14px/1.6 system-ui;margin:24px;max-width:860px}h3{margin:18px 0 6px}
button{margin:2px 4px;padding:2px 10px;cursor:pointer}
.card{border:1px solid #ddd;border-radius:6px;padding:8px 12px;margin:6px 0}
.muted{color:#888}
.panel{background:#f7f7f7;border-radius:6px;padding:8px 12px;margin-top:8px;white-space:pre-wrap}
input{padding:3px 6px;margin-right:6px}
</style><body>
<h2>procedo 待办中心（参考实现）</h2>
<div>身份（演示假登录，真实应用接你的登录态）：<span id="users"></span></div>
<h3>发起报销</h3>
金额 <input id="amount" type="number" value="800"> 事由 <input id="reason" value="团队午餐">
<button onclick="submitClaim()">提交</button> <span id="msg" class="muted"></span>
<h3>我的待办</h3><div id="todos"><span class="muted">先选身份</span></div>
<h3>我的已办</h3><div id="done"><span class="muted">先选身份</span></div>
<h3>证据</h3><input id="iid" placeholder="instance_id">
<button onclick="showEvidence()">查看</button>
<div id="ev" class="panel" hidden></div>
<script>
let me = '';
const USERS = __USERS_JSON__;
document.getElementById('users').innerHTML = USERS.map(u =>
  `<button onclick="pick('${u}')">${u}</button>`).join('');
function pick(u){ me = u; load(); loadDone(); }
async function api(path, opts){ const r = await fetch(path, opts);
  if(!r.ok){ const j = await r.json().catch(() => ({}));
    throw new Error((j.error && j.error.message) || j.detail || r.status); }
  return r.json(); }
async function load(){
  if(!me) return;
  const data = await api('/api/todos?as=' + me);
  document.getElementById('todos').innerHTML = data.items.length ? data.items.map(t => {
    const note = t.available_actions.length ? '' : '（暂无可做动作：可能在等咨询意见交回）';
    const tags = t.claimable ? ' <span class="muted">[候选池]</span>' : '';
    const btns = t.available_actions.map(
      a => `<button onclick="act('${t.task_id}','${a}')">${a}</button>`).join('');
    const back = `<button class="muted" onclick="showEvidenceOf('${t.instance_id}')">证据</button>`;
    const code = `<span class="muted">${t.activity_code} · ${t.instance_id.slice(0,8)}</span>`;
    const head = `<b>${t.name}</b> ${code}`;
    return `<div class="card">${head}${tags}${note}<br>${btns}${back}</div>`;
  }).join('') : '<span class="muted">没有待办</span>';
}
async function loadDone(){
  if(!me) return;
  const data = await api('/api/done?as=' + me);
  document.getElementById('done').innerHTML = data.items.length ? data.items.map(h => {
    const btn = (data.withdraw_enabled && h.withdrawable)
      ? `<button onclick="withdraw('${h.task_id}')">撤回</button>` : '';
    const note = h.comment ? `（${h.comment}）` : '';
    return `<div class="card"><b>${h.name}</b> <span class="muted">${h.activity_code} · ` +
      `${h.outcome}${note}</span><br>${btn}</div>`;
  }).join('') : '<span class="muted">没有已办</span>';
}
async function withdraw(taskId){
  const comment = prompt('撤回理由（可空）') || '';
  try{
    await api(`/api/done/${taskId}/withdraw?as=` + me, {method:'POST',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify({comment: comment})});
  }catch(e){ alert('被拒：' + e.message); }
  load(); loadDone();
}
const PROMPTS = { reject:'驳回理由（必填）', transfer:'转办给谁', complete_assist:null,
  assist:'协办人（逗号分隔）', consult:'咨询谁（逗号分隔）',
  add_countersigner:'加签人（逗号分隔）' };
async function act(taskId, action){
  const body = { comment: '' };
  const ask = PROMPTS[action];
  if(ask !== undefined && ask !== null){
    const v = prompt(ask); if(v===null) return;
    body.comment = action==='reject' ? v : '';
    if(action==='transfer') body.to = v;
    else if(ask.includes('人')) body.users = v.split(',').map(s=>s.trim());
  }
  if(action === 'complete') body.comment = prompt('审批意见（可空）') || '同意';
  if(action === 'complete_consult'){
    body.opinion = prompt('意见 agree/reject','agree') || 'agree';
    body.comment = prompt('备注（可空）') || '';
  }
  if(action === 'reject'){
    if(!body.comment){ alert('驳回必须填理由'); return; }
    body.variables = { reject_reason: body.comment };
  }
  try{
    await api(`/api/todos/${taskId}/${action}`, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({actor: me, ...body})});
  }catch(e){ alert('被拒：' + e.message); }
  load(); loadDone();
}
async function submitClaim(){
  const amount = document.getElementById('amount').value;
  const reason = document.getElementById('reason').value;
  try{
    const r = await api('/api/claims', {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({amount: +amount, reason: reason})});
    document.getElementById('msg').textContent = '已发起：' + r.claim_no;
  }catch(e){ document.getElementById('msg').textContent = '失败：' + e.message; }
  load(); loadDone();
}
async function showEvidenceOf(iid){ document.getElementById('iid').value = iid; showEvidence(); }
async function showEvidence(){
  const iid = document.getElementById('iid').value.trim(); if(!iid) return;
  const ev = document.getElementById('ev'); ev.hidden = false;
  try{
    const d = await api('/api/evidence/' + iid);
    const done = d.task_history.map(h =>
      `  ${h.at} ${h.node} ${h.assignee} → ${h.outcome}${h.comment ? '（' + h.comment + '）' : ''}`
    ).join('\\n');
    const routes = d.route_decisions.map(r =>
      `  ${JSON.stringify(r.edges)} 选中 ${JSON.stringify(r.selected)}`).join('\\n');
    const tail = `\\n\\n事件 ${d.events.length} 条`;
    ev.textContent = `状态 ${d.state}\\n\\n已办：\\n${done}\\n\\n路由：\\n${routes}${tail}`;
  }catch(e){ ev.textContent = '失败：' + e.message; }
}
</script></body></html>"""


def __getattr__(name: str) -> Any:
    """``uvicorn examples.todo_center.todo_center:app`` 的惰性默认应用。

    import 本模块不建引擎/临时库——测试 import 时不再多建一个实例。
    """
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)


if __name__ == "__main__":
    import uvicorn

    print("待办中心参考实现 → http://127.0.0.1:8021 （身份按钮即演示登录）")
    uvicorn.run(create_app(), host="127.0.0.1", port=8021)
