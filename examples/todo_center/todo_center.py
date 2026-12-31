# procedo-reference: todo_center@0.5.0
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
from fastapi.staticfiles import StaticFiles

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


# 表单展示契约（form_layout 归宿主展示层，与 definition.input 语义契约分离；前端 PUIForm 合并下发）
START_FORM_INPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "amount": {"type": "number", "title": "报销金额"},
        "reason": {"type": "string", "title": "报销事由"},
    },
    "required": ["amount", "reason"],
}
DETAIL_FORM_INPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "amount": {"type": "number", "title": "报销金额"},
        "reason": {"type": "string", "title": "报销事由"},
        "reject_reason": {"type": "string", "title": "上次驳回理由"},
    },
}
FORM_LAYOUT: dict[str, Any] = {
    "version": 1,
    "labelPosition": "top",
    "sections": [
        {"key": "base", "title": "费用与事由", "keys": ["amount", "reason", "reject_reason"]}
    ],
    "fields": {
        "amount": {"widget": "amount", "span": 12, "placeholder": "0.00"},
        "reason": {"widget": "textarea", "span": 24, "placeholder": "请填写报销事由"},
    },
}

DETAIL_LAYOUT: dict[str, Any] = {
    "version": 1,
    "labelPosition": "top",
    "sections": [
        {"key": "base", "title": "费用与事由", "keys": ["amount", "reason", "reject_reason"]}
    ],
    "fields": {
        "amount": {"widget": "amount", "span": 12},
        "reason": {"widget": "input", "span": 12},
        "reject_reason": {"widget": "input", "span": 24},
    },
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

    @app.get("/api/form-model")
    def form_model() -> dict[str, Any]:
        """合并下发语义 input + 展示 form_layout（演示 A 分离存储）。"""
        return {
            "flow_code": FLOW["code"],
            "input": START_FORM_INPUT,
            "form_layout": FORM_LAYOUT,
        }

    @app.get("/api/instance-detail/{instance_id}")
    def instance_detail(instance_id: str) -> dict[str, Any]:
        """详情页只读单据：合并引擎变量与宿主单据业务字段（只读展示不污染引擎变量）。"""
        variables = engine.runtime.variables_of(instance_id)
        claim = next((c for c in claims.values() if c["instance_id"] == instance_id), None)
        biz_key = next((k for k, c in claims.items() if c["instance_id"] == instance_id), None)
        return {
            "instance_id": instance_id,
            "business_key": biz_key,
            "input": DETAIL_FORM_INPUT,
            "form_layout": DETAIL_LAYOUT,
            "value": {
                "amount": variables.get("amount") if variables else (claim or {}).get("amount"),
                "reason": (claim or {}).get("reason", ""),
                "reject_reason": (variables or {}).get("reject_reason") or "",
            },
        }

    @app.get("/api/evidence/{instance_id}")
    def evidence(instance_id: str) -> dict[str, Any]:  # 证据页三面
        return hostkit.evidence(engine, instance_id).model_dump(mode="json")

    @app.get("/")
    def index() -> HTMLResponse:
        page = (
            HTML.replace("__USERS_JSON__", json.dumps(list(ORG["users"]), ensure_ascii=False))
            .replace(
                "__USER_ROLES_JSON__",
                json.dumps({u: v["roles"] for u, v in ORG["users"].items()}, ensure_ascii=False),
            )
            .replace(
                "__ACTION_META_JSON__",
                json.dumps(
                    {
                        k: {"label": v.label, "group": v.group}
                        for k, v in hostkit.ACTION_SPECS.items()
                    },
                    ensure_ascii=False,
                ),
            )
            .replace(
                "__NODE_NAMES_JSON__",
                json.dumps({n["code"]: n["name"] for n in FLOW["nodes"]}, ensure_ascii=False),
            )
        )
        return HTMLResponse(page)

    app.mount(
        "/static",
        StaticFiles(directory=Path(__file__).resolve().parent / "static"),
        name="static",
    )
    return app


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Procedo 待办中心 · 参考实现</title>
<link rel="stylesheet" href="/static/pui/tokens.css">
<link rel="stylesheet" href="/static/pui/components.css">
<link rel="stylesheet" href="/static/pui/flow.css">
<link rel="stylesheet" href="/static/todo-center.css">
</head>
<body class="procedo-ui">
<header class="tc-topbar">
  <div class="tc-brand">
    <span class="tc-logo">
      <svg class="pui-icon" width="16" height="16" viewBox="0 0 16 16" style="stroke:#fff">
        <rect x="2" y="2" width="12" height="4" rx="1.2"></rect>
        <rect x="2" y="10" width="12" height="4" rx="1.2"></rect>
      </svg>
    </span>
    <span class="tc-title">Procedo 待办中心</span>
    <span class="pui-tag pui-tag-gray pui-mono">todo_center</span>
  </div>
  <div class="tc-top-right">
    <span class="pui-muted" style="font-size:12.5px">演示登录</span>
    <select id="userSelect" class="pui-select"
      style="width:196px;height:30px;font-size:13px"></select>
    <span class="pui-tag pui-tag-blue" id="roleTag">employee</span>
  </div>
</header>
<div class="tc-body">
  <aside class="tc-sider">
    <div class="tc-nav-sec">工作台</div>
    <button class="tc-nav on" data-nav="todo">
      <svg class="pui-icon" viewBox="0 0 16 16">
        <path d="M3 2.5h10v11H3z"></path><path d="M5.5 6h5M5.5 9h5"></path>
      </svg>
      <span>我的待办</span><span class="tc-cnt" id="cntTodo">0</span>
    </button>
    <button class="tc-nav" data-nav="done">
      <svg class="pui-icon" viewBox="0 0 16 16">
        <circle cx="8" cy="8" r="5.5"></circle><path d="M5.5 8l1.8 1.8L10.8 6"></path>
      </svg>
      <span>我的已办</span><span class="tc-cnt" id="cntDone">0</span>
    </button>
    <div class="tc-nav-sec">单据与审计</div>
    <button class="tc-nav" id="btnNewClaim">＋ 发起报销</button>
    <button class="tc-nav" data-nav="evidence">流程证据检索</button>
    <div class="tc-side-note">
      <div style="font-weight:600;color:var(--pui-text);margin-bottom:4px">宿主六条契约</div>
      按登录人过滤待办；按钮仅取 available_actions；候选池先认领再办；驳回必填理由；
      actor 认登录态；越权一律 403。
    </div>
  </aside>
  <main class="tc-main">
    <div class="tc-pagehd">
      <div>
        <h1 id="pageTitle">我的待办</h1>
        <p class="tc-sub" id="pageSub">assigned ∪ claimable，由服务端按当前登录人过滤</p>
      </div>
      <div class="tc-hd-right" id="listToolbar">
        <input id="kw" class="pui-input" style="width:220px;height:30px;font-size:13px"
          placeholder="搜索节点名 / 编码 / instance_id">
        <button class="pui-btn pui-btn-sm" id="btnRefresh" style="height:30px">刷新</button>
      </div>
    </div>

    <div class="tc-workspace" id="listView">
      <section class="pui-card tc-list-pane">
        <div class="tc-list-tabs" id="listFilterTabs">
          <button class="tc-pill on" data-filter="all">全部</button>
          <button class="tc-pill" data-filter="pool">候选池</button>
        </div>
        <div id="listItems" class="tc-items"></div>
      </section>
      <section class="pui-card tc-detail-pane" id="detailPane">
        <div class="pui-empty" style="padding-top:180px">在左侧选择记录查看单据、流程与证据</div>
      </section>
    </div>

    <div class="pui-card" id="evView" hidden>
      <div class="pui-card-hd">按 instance_id 检索运行证据</div>
      <div class="pui-card-bd">
        <div style="display:flex;gap:10px;max-width:560px">
          <input id="iidInput" class="pui-input pui-mono"
            placeholder="例如 01J...（也可在待办详情中直接查看）">
          <button class="pui-btn pui-btn-primary" id="btnLoadEv">查询</button>
        </div>
        <div id="evResult" style="margin-top:16px"></div>
      </div>
    </div>
  </main>
</div>
<div id="modalRoot" class="procedo-ui"></div>
<div id="toastRoot" class="procedo-ui pui-toast-wrap"></div>

<script src="/static/pui/form.js"></script>
<script>
const USERS = __USERS_JSON__;
const USER_ROLES = __USER_ROLES_JSON__;
const ACTION_META = __ACTION_META_JSON__;
const NODE_NAMES = __NODE_NAMES_JSON__;
// 同源约定：HTML 面只消费同一 JSON 端点 /api/todos（C14 surface.same_source）
const ROUTES = { todos: "/api/todos", done: "/api/done", claims: "/api/claims" };

const initAs = new URLSearchParams(location.search).get('as');
let me = USERS.includes(initAs) ? initAs : (USERS[0] || 'u_zhang');
let nav = 'todo';
let filter = 'all';
let todosCache = [];
let doneCache = [];
let withdrawEnabled = true;
let curItems = [];
let selectedKey = null;
let detailState = null;
let loadedDetailKey = '';
let detailTab = 'form';
let reqSeq = 0;
let claimFormModel = null;

const $ = (id) => document.getElementById(id);
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}
function toast(msg) {
  const el = document.createElement('div');
  el.className = 'pui-toast';
  el.textContent = msg;
  $('toastRoot').appendChild(el);
  setTimeout(() => el.remove(), 2800);
}
async function api(path, opts) {
  opts = opts || {};
  const headers = Object.assign({ 'X-Actor': me }, opts.headers || {});
  if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  const r = await fetch(path, Object.assign({}, opts, { headers }));
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error((j.error && j.error.message) || j.detail || ('HTTP ' + r.status));
  }
  return r.json();
}
function stateTag(st) {
  const map = {
    running: ['blue', '运行中'], completed: ['green', '已完成'], paused: ['orange', '已暂停'],
    suspended: ['red', '技术挂起'], terminated: ['gray', '已终止'], cancelled: ['gray', '已取消'],
    failed: ['red', '失败']
  };
  const v = map[st] || ['gray', st];
  return `<span class="pui-tag pui-tag-${v[0]}">${esc(v[1])}</span>`;
}
function outcomeTag(out) {
  if (out === 'agree') return '<span class="pui-tag pui-tag-green">同意</span>';
  if (out === 'reject') return '<span class="pui-tag pui-tag-red">驳回</span>';
  if (out === 'withdrawn' || out === 'revoked')
    return '<span class="pui-tag pui-tag-orange">已撤回</span>';
  return `<span class="pui-tag pui-tag-gray">${esc(out || '已处理')}</span>`;
}

function initUsers() {
  $('userSelect').innerHTML = USERS.map((u) => {
    const sel = u === me ? ' selected' : '';
    return `<option value="${esc(u)}"${sel}>${esc(u)}（${esc(USER_ROLES[u][0])}）</option>`;
  }).join('');
  $('roleTag').textContent = USER_ROLES[me].join(' / ');
  $('userSelect').onchange = () => {
    me = $('userSelect').value;
    loadedDetailKey = '';
    $('roleTag').textContent = USER_ROLES[me].join(' / ');
    selectedKey = null;
    detailState = null;
    loadAll();
  };
}

async function loadAll() {
  try {
    const [t, d] = await Promise.all([
      api(ROUTES.todos + '?as=' + encodeURIComponent(me)),
      api(ROUTES.done + '?as=' + encodeURIComponent(me))
    ]);
    todosCache = t.items;
    doneCache = d.items;
    withdrawEnabled = d.withdraw_enabled;
    $('cntTodo').textContent = String(todosCache.length);
    $('cntDone').textContent = String(doneCache.length);
    if (nav !== 'evidence') renderList();
  } catch (e) {
    toast('加载失败：' + e.message);
  }
}

function renderList() {
  $('listView').hidden = false;
  $('evView').hidden = true;
  $('listToolbar').style.visibility = 'visible';
  const kw = $('kw').value.trim().toLowerCase();
  const base = nav === 'done' ? doneCache : todosCache;
  curItems = base.filter((it) => {
    if (nav === 'todo' && filter === 'pool' && !it.claimable) return false;
    if (!kw) return true;
    return [it.name, it.activity_code, it.instance_id, it.task_id, it.comment]
      .filter(Boolean).some((s) => String(s).toLowerCase().includes(kw));
  });
  if (!curItems.length) {
    $('listItems').innerHTML = '<div class="pui-empty">暂无符合条件的记录</div>';
    $('detailPane').innerHTML =
      '<div class="pui-empty" style="padding-top:180px">当前列表为空</div>';
    detailState = null;
    loadedDetailKey = '';
    return;
  }
  if (!curItems.some((it) => itemKey(it) === selectedKey)) selectedKey = itemKey(curItems[0]);
  $('listItems').innerHTML = curItems.map((it, i) => {
    const on = itemKey(it) === selectedKey ? ' on' : '';
    const shortId = esc(String(it.instance_id).slice(0, 10)) + '…';
    const meta = `<div class="tc-item-meta">${esc(it.activity_code)} · ${shortId}</div>`;
    if (nav === 'done') {
      const note = it.comment ? esc(it.comment)
        : ('由 ' + esc(it.acted_by || it.assignee) + ' 办理');
      return `<button class="tc-item${on}" data-idx="${i}">
        <div class="tc-item-hd">
          <span class="tc-item-name">${esc(it.name)}</span>${outcomeTag(it.outcome)}
        </div>
        ${meta}<div class="tc-item-note">${note}</div></button>`;
    }
    const tag = it.claimable
      ? '<span class="pui-tag pui-tag-blue">候选池</span>'
      : (it.available_actions.length ? '' : '<span class="pui-tag pui-tag-orange">待外部</span>');
    const note = !it.available_actions.length
      ? '暂无可做动作：可能在等咨询意见交回'
      : (it.claimable
        ? '候选池任务，认领后可办理'
        : ('指定办理 · 共 ' + it.available_actions.length + ' 项可用动作'));
    return `<button class="tc-item${on}" data-idx="${i}">
      <div class="tc-item-hd"><span class="tc-item-name">${esc(it.name)}</span>${tag}</div>
      ${meta}<div class="tc-item-note">${esc(note)}</div></button>`;
  }).join('');
  const curIdx = curItems.findIndex((it) => itemKey(it) === selectedKey);
  if (selectedKey !== loadedDetailKey) openDetail(Math.max(0, curIdx));
}
function itemKey(it) { return nav === 'done' ? ('d:' + it.history_id) : ('t:' + it.task_id); }

$('listItems').addEventListener('click', (ev) => {
  const btn = ev.target.closest('[data-idx]');
  if (!btn) return;
  const it = curItems[Number(btn.dataset.idx)];
  selectedKey = itemKey(it);
  Array.prototype.forEach.call($('listItems').children, (c) => c.classList.remove('on'));
  btn.classList.add('on');
  openDetail(curItems.indexOf(it));
});

async function openDetail(idx) {
  const item = curItems[idx];
  if (!item) return;
  const seq = ++reqSeq;
  loadedDetailKey = selectedKey;
  try {
    const [ev, fi] = await Promise.all([
      api('/api/evidence/' + encodeURIComponent(item.instance_id)),
      api('/api/instance-detail/' + encodeURIComponent(item.instance_id))
    ]);
    if (seq !== reqSeq) return;
    detailState = { item, kind: nav, ev, fi };
    renderDetail();
  } catch (e) {
    $('detailPane').innerHTML = `<div class="pui-empty">加载详情失败：${esc(e.message)}</div>`;
  }
}

function buildSteps(d) {
  const nodes = [];
  d.ev.task_history.forEach((h) => {
    if (!nodes.some((n) => n.code === h.node)) nodes.push({ code: h.node, done: true });
  });
  const curCode = d.kind === 'todo' ? d.item.activity_code : '';
  if (curCode && !nodes.some((n) => n.code === curCode)) nodes.push({ code: curCode, done: false });
  return nodes.map((n) => ({
    label: NODE_NAMES[n.code] || n.code,
    st: (curCode && n.code === curCode) ? 'current' : (n.done ? 'done' : 'current')
  }));
}
function stepsHtml(d) {
  const list = buildSteps(d);
  if (!list.length) return '';
  return '<div class="pui-steps">' + list.map((s, i) => {
    const dot = s.st === 'done' ? '✓' : (i + 1);
    const line = i < list.length - 1 ? '<span class="pui-step-line"></span>' : '';
    return `<div class="pui-step is-${s.st}"><span class="pui-step-dot">${dot}</span>` +
      `<span class="pui-step-label">${esc(s.label)}</span>${line}</div>`;
  }).join('') + '</div>';
}

function renderDetail() {
  const d = detailState;
  const it = d.item;
  let tags = stateTag(d.ev.state);
  if (d.kind === 'todo' && it.claimable) tags += '<span class="pui-tag pui-tag-blue">候选池</span>';
  if (d.kind === 'done') tags += outcomeTag(it.outcome);
  const actions = [];
  if (d.kind === 'todo') {
    it.available_actions.forEach((a) => {
      let cls = '';
      if (a === 'complete' || a === 'claim') cls = ' pui-btn-primary';
      if (a === 'reject') cls = ' pui-btn-outline-danger';
      const label = (ACTION_META[a] || {}).label || a;
      actions.push(
        `<button class="pui-btn${cls}" data-act="${esc(a)}" title="${esc(a)}">`
          + `${esc(label)}</button>`
      );
    });
  } else if (withdrawEnabled && it.withdrawable) {
    actions.push('<button class="pui-btn" data-wd="1">撤回此票</button>');
  }
  const actionHtml = actions.length
    ? actions.join('')
    : '<span class="pui-faint" style="font-size:12.5px">无可执行动作</span>';
  $('detailPane').innerHTML = `<div class="tc-d-hd">
    <div class="tc-d-hd-top">
      <div class="tc-d-title">${esc(it.name)} ${tags}</div>
      <div class="tc-d-actions" id="detailActions">${actionHtml}</div>
    </div>
    <div class="tc-d-meta">
      <span>节点编码 <b class="pui-mono">${esc(it.activity_code)}</b></span>
      <span>单据号 <b class="pui-mono">${esc(d.fi.business_key || '—')}</b></span>
      <span>实例 <b class="pui-mono">${esc(it.instance_id)}</b></span>
    </div>
  </div>
  <div class="tc-d-body">
    <div class="tc-steps-box">${stepsHtml(d)}</div>
    <div class="pui-tabs" id="detailTabs" style="margin-bottom:14px">
      <button class="pui-tab${detailTab === 'form' ? ' on' : ''}" data-dtab="form">单据信息</button>
      <button class="pui-tab${detailTab === 'flow' ? ' on' : ''}"
        data-dtab="flow">流程与路由</button>
      <button class="pui-tab${detailTab === 'history' ? ' on' : ''}" data-dtab="history">` +
      `审批记录（${d.ev.task_history.length}）</button>
    </div>
    <div id="detailBody"></div>
  </div>`;
  $('detailActions').addEventListener('click', (ev) => {
    const b = ev.target.closest('button');
    if (!b) return;
    if (b.dataset.wd) return openWithdrawModal();
    if (b.dataset.act) triggerAction(b.dataset.act);
  });
  $('detailTabs').addEventListener('click', (ev) => {
    const t = ev.target.closest('[data-dtab]');
    if (!t) return;
    detailTab = t.dataset.dtab;
    renderDetail();
  });
  renderDetailBody();
}

function renderDetailBody() {
  const d = detailState;
  const box = $('detailBody');
  if (detailTab === 'form') {
    box.innerHTML = '<div id="roFormBox"></div><div id="rejAlert" style="margin-top:14px"></div>';
    window.PUIForm.mount($('roFormBox'), {
      input: d.fi.input, form_layout: d.fi.form_layout, mode: 'readonly', value: d.fi.value
    });
    const rr = d.fi.value && d.fi.value.reject_reason;
    if (rr) {
      $('rejAlert').innerHTML = '<div class="pui-alert pui-alert-err"><div>' +
        `<b>上次驳回理由</b>：${esc(rr)}<br>` +
        '<span class="pui-muted">重报后此字段保留追溯。</span></div></div>';
    }
    return;
  }
  if (detailTab === 'flow') {
    const rd = d.ev.route_decisions || [];
    let html = '<div class="pui-muted" style="font-size:12.5px;margin-bottom:10px">' +
      '每条对应一次真实路由计算（edges 仅含条件边；求值技术异常落故障单而非审计行）。</div>';
    if (!rd.length) {
      html += '<div class="pui-empty" style="border:1px dashed var(--pui-border)">' +
        '尚未触发条件分支求值</div>';
    } else {
      html += '<div class="pui-table-wrap"><table class="pui-table"><thead><tr>' +
        '<th style="width:54px">轮次</th><th>条件边判定</th>' +
        '<th style="width:190px">选中线</th></tr></thead><tbody>';
      rd.forEach((r, i) => {
        const es = (r.edges || []).map((e) => {
          const res = e.result || '';
          const cls = res === 'true' ? 'green' : (res === 'no_fact' ? 'orange' : 'gray');
          return `<span class="pui-mono">${esc(e.flow || '')}</span> ` +
            `<span class="pui-tag pui-tag-${cls}">${esc(res)}</span>`;
        }).join('<br>') || '<span class="pui-faint">无条件边</span>';
        const sel = (r.selected || [])
          .map((s) => `<span class="pui-tag pui-tag-blue">${esc(s)}</span>`).join(' ');
        html += `<tr><td class="pui-mono">#${i + 1}</td><td>${es}</td><td>${sel || '—'}</td></tr>`;
      });
      html += '</tbody></table></div>';
    }
    box.innerHTML = html;
    return;
  }
  const hist = d.ev.task_history || [];
  const tl = hist.length ? '<ul class="pui-tl">' + hist.map((h) => {
    const cls = h.outcome === 'agree' ? 'is-ok' : (h.outcome === 'reject' ? 'is-err' : 'is-brand');
    const comment = h.comment ? esc(h.comment) : '无审批意见';
    const tid = `<span class="pui-mono" style="margin-left:8px">${esc(h.task_id || '')}</span>`;
    return `<li class="pui-tl-item ${cls}"><div class="pui-tl-hd">` +
      `<span>${esc(h.node)} · ${esc(h.assignee)} ${outcomeTag(h.outcome)}</span>` +
      `<span class="pui-tl-time">${esc(h.at)}</span></div>` +
      `<div class="pui-tl-bd">${comment}${tid}</div></li>`;
  }).join('') + '</ul>' : '<div class="pui-empty">尚无已办记录</div>';
  const evs = (d.ev.events || []).slice(-8).reverse().map((e) => {
    return `<div class="pui-mono" style="padding:2px 0">${esc(e.at || '')} · ${esc(e.name)}</div>`;
  }).join('');
  box.innerHTML = tl +
    `<div class="tc-ev-box" style="margin-top:16px">` +
    `<b>最近领域事件（${d.ev.events.length} 条）</b><div style="margin-top:6px">${evs}</div></div>`;
}

function openModal(opts) {
  const root = $('modalRoot');
  root.innerHTML = `<div class="pui-modal-mask" id="mMask">` +
    `<div class="pui-modal" style="width:${opts.width || 500}px">` +
    `<div class="pui-modal-hd"><span>${esc(opts.title)}</span>` +
    '<button class="tc-modal-x" id="mCloseX" aria-label="关闭">' +
    '<svg class="pui-icon" viewBox="0 0 16 16"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7"></path></svg>' +
    '</button></div>' +
    `<div class="pui-modal-bd">` +
    '<div id="mErr" class="pui-alert pui-alert-err" hidden></div>' + opts.bodyHtml + '</div>' +
    '<div class="pui-modal-ft">' +
    '<button class="pui-btn" id="mCancel">取消</button>' +
    `<button class="pui-btn ${opts.danger ? 'pui-btn-danger' : 'pui-btn-primary'}" id="mOk">` +
    `${esc(opts.okText || '确定')}</button></div></div></div>`;
  const close = () => { root.innerHTML = ''; };
  $('mMask').onclick = (ev) => { if (ev.target.id === 'mMask') close(); };
  $('mCloseX').onclick = close;
  $('mCancel').onclick = close;
  $('mOk').onclick = async () => {
    const btn = $('mOk');
    btn.disabled = true;
    $('mErr').hidden = true;
    try {
      await opts.onOk();
      close();
      await loadAll();
    } catch (e) {
      $('mErr').textContent = e.message;
      $('mErr').hidden = false;
      btn.disabled = false;
    }
  };
  return close;
}
function otherUsers() { return USERS.filter((u) => u !== me); }

function triggerAction(action) {
  const d = detailState;
  if (!d) return;
  const taskId = d.item.task_id;
  const label = (ACTION_META[action] || {}).label || action;
  const send = async (body) => {
    const url = `/api/todos/${encodeURIComponent(taskId)}/${encodeURIComponent(action)}`;
    await api(url, { method: 'POST', body: JSON.stringify(body) });
    toast(`「${label}」已提交`);
  };
  if (action === 'claim' || action === 'unclaim') {
    send({ comment: '' }).then(loadAll).catch((e) => toast('操作被拒：' + e.message));
    return;
  }
  let extra = '';
  if (action === 'transfer') {
    const opts = otherUsers().map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('');
    extra = '<div class="pui-fitem" style="margin-bottom:12px">' +
      '<div class="pui-lb">转办给谁<span class="pui-req">*</span></div>' +
      `<select id="m_to" class="pui-select">${opts}</select></div>`;
  } else if (['assist', 'consult', 'add_countersigner'].includes(action)) {
    const cks = otherUsers().map((u) =>
      `<label class="tc-check"><input type="checkbox" class="m_user_ck" value="${esc(u)}">`
      + `${esc(u)}</label>`
    ).join('');
    extra = '<div class="pui-fitem" style="margin-bottom:12px">' +
      '<div class="pui-lb">选择办理人（可多选）<span class="pui-req">*</span></div>' +
      `<div class="tc-checks">${cks}</div></div>`;
  } else if (action === 'complete_consult') {
    extra = '<div class="pui-fitem" style="margin-bottom:12px"><div class="pui-lb">咨询结论</div>' +
      '<select id="m_opinion" class="pui-select">' +
      '<option value="agree">agree（同意）</option>' +
      '<option value="reject">reject（反对）</option></select></div>';
  }
  const isRej = action === 'reject';
  const ph = isRej ? '请写明驳回原因（同步写入 reject_reason）' : '填写审批意见';
  const lbl = isRej ? '驳回理由<span class="pui-req">*</span>' : '审批意见（选填）';
  const initText = action === 'complete' ? '同意' : '';
  const bodyHtml = extra + `<div class="pui-fitem"><div class="pui-lb">${lbl}</div>` +
    `<textarea id="m_comment" class="pui-textarea" placeholder="${esc(ph)}">` +
    `${initText}</textarea>` +
    '<div class="pui-field-err" id="m_comment_err"></div></div>';
  openModal({
    title: `${label} · ${d.item.name}`,
    bodyHtml,
    danger: isRej,
    okText: `确认${label}`,
    onOk: async () => {
      const comment = $('m_comment').value.trim();
      if (isRej && !comment) {
        $('m_comment').classList.add('is-error');
        $('m_comment_err').textContent = '契约 4：驳回必须填写理由';
        throw new Error('请先填写驳回理由');
      }
      const body = { comment };
      if (action === 'transfer') body.to = $('m_to').value;
      if (['assist', 'consult', 'add_countersigner'].includes(action)) {
        body.users = Array.prototype.map.call(
          document.querySelectorAll('.m_user_ck:checked'), (c) => c.value);
        if (!body.users.length) throw new Error('请至少选择一名人员');
      }
      if (action === 'complete_consult') body.opinion = $('m_opinion').value;
      if (isRej) body.variables = { reject_reason: comment };
      await send(body);
    }
  });
}

function openWithdrawModal() {
  const d = detailState;
  if (!d) return;
  openModal({
    title: `撤回已办 · ${d.item.name}`,
    bodyHtml: '<div class="pui-alert pui-alert-info" style="margin-bottom:12px">' +
      '撤回为「追加记录 + 重跑」，原记录保留留痕；仅本人有效的 approval+agree 票可撤。</div>' +
      '<div class="pui-fitem"><div class="pui-lb">撤回说明（选填）</div>' +
      '<textarea id="w_comment" class="pui-textarea" placeholder="填写撤回原因"></textarea></div>',
    okText: '确认撤回',
    onOk: async () => {
      await api(`/api/done/${encodeURIComponent(d.item.task_id)}/withdraw`, {
        method: 'POST', body: JSON.stringify({ comment: $('w_comment').value.trim() })
      });
      toast('已提交撤回');
    }
  });
}

async function openClaimModal() {
  if (!claimFormModel) claimFormModel = await api('/api/form-model');
  openModal({
    title: '发起费用报销',
    width: 560,
    okText: '提交报销',
    bodyHtml: '<div id="claimFormBox"></div>',
    onOk: async () => {
      const box = $('claimFormBox');
      const errs = window.PUIForm.validateRequired(box);
      const vals = window.PUIForm.readValues(box);
      if (vals.amount != null && Number(vals.amount) <= 0) errs.amount = '金额须大于 0';
      window.PUIForm.applyErrors(box, errs);
      if (Object.keys(errs).length) throw new Error('请修正表单中标红的字段后再提交');
      const r = await api(ROUTES.claims + '?as=' + encodeURIComponent(me), {
        method: 'POST', body: JSON.stringify({ amount: vals.amount, reason: vals.reason })
      });
      toast(`已发起报销单 ${r.claim_no}`);
    }
  });
  window.PUIForm.mount($('claimFormBox'), {
    input: claimFormModel.input,
    form_layout: claimFormModel.form_layout,
    mode: 'edit',
    value: { amount: 800 }
  });
}

document.querySelectorAll('[data-nav]').forEach((btn) => {
  btn.onclick = () => {
    document.querySelectorAll('[data-nav]').forEach((b) => b.classList.remove('on'));
    btn.classList.add('on');
    nav = btn.dataset.nav;
    if (nav === 'evidence') {
      $('listView').hidden = true;
      $('evView').hidden = false;
      $('listToolbar').style.visibility = 'hidden';
      $('pageTitle').textContent = '流程证据检索';
      $('pageSub').textContent = 'task_history + route_decisions + events 三面合成';
      return;
    }
    $('pageTitle').textContent = nav === 'done' ? '我的已办' : '我的待办';
    $('pageSub').textContent = nav === 'done'
      ? '审批历史只追加；撤回走下游重跑并保留原记录' : 'assigned ∪ claimable，服务端按登录人过滤';
    $('listFilterTabs').style.display = nav === 'todo' ? 'flex' : 'none';
    detailState = null;
    loadedDetailKey = '';
    renderList();
  };
});
$('listFilterTabs').addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-filter]');
  if (!b) return;
  document.querySelectorAll('[data-filter]').forEach((x) => x.classList.remove('on'));
  b.classList.add('on');
  filter = b.dataset.filter;
  renderList();
});
$('kw').addEventListener('input', renderList);
$('btnRefresh').onclick = loadAll;
$('btnNewClaim').onclick = () => openClaimModal().catch((e) => toast(e.message));
$('btnLoadEv').onclick = async () => {
  const iid = $('iidInput').value.trim();
  if (!iid) return;
  $('evResult').innerHTML = '<div class="pui-empty">加载中…</div>';
  try {
    const [ev, fi] = await Promise.all([
      api('/api/evidence/' + encodeURIComponent(iid)),
      api('/api/instance-detail/' + encodeURIComponent(iid))
    ]);
    $('evResult').innerHTML = '<div style="margin-bottom:12px">实例状态：' + stateTag(ev.state) +
      '</div><div id="evRoBox"></div>';
    window.PUIForm.mount($('evRoBox'), {
      input: fi.input, form_layout: fi.form_layout, mode: 'readonly', value: fi.value
    });
  } catch (e) {
    $('evResult').innerHTML = `<div class="pui-alert pui-alert-err">${esc(e.message)}</div>`;
  }
};

initUsers();
loadAll();
if (location.hash === '#new') openClaimModal();
</script>
</body>
</html>"""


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
