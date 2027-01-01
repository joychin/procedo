# procedo-reference: todo_center@0.6.0
"""待办中心参考实现（H 宿主面组装 + 同目录 E 路由模块 + 外置静态页面）。

跑起来：``uv run uvicorn examples.todo_center.todo_center:app --port 8021``（仓库根目录）
或 ``uv run python examples/todo_center/todo_center.py``。

文件分工（拍板 A，见 docs/product/todo-center-mountable-design.md）：
- 本文件是 **H 宿主面**：演示登录（或注入 ``current_user``）、演示单据表、发起校验、
  ``input``/``form_layout`` 拼装、实例详情业务字段合并与 HTML 壳渲染；
- 同目录 ``procedo_host.py`` 是 **E 引擎路由模块**，与脚手架模板 ``app/procedo_host.py``
  逐字节一致（守卫测试禁止两份漂移），提供 ``build_router`` / ``install_error_handlers``；
- 同目录 ``procedo_designer.py`` 是 **E 设计器挂载助手**（与模板 ``app/procedo_designer.py``
  逐字节一致）：宿主显式传入设计器后端注册函数与前端产物目录，挂出只读设计器；
- ``static/todo-center/``、``static/designer/`` 与 ``static/pui/`` 是外置前端页面与共享 UI 基座。

待办中心六条契约（逐条落实，测试 tests/test_todo_center_example.py）：
1. 待办按登录人过滤；2. 按钮只取 available_actions；3. 候选池先 claim 再办；
4. 驳回必须带理由（回写 reject_reason 变量供重报回显）；5. actor 取自登录态；
6. 越权一律 403（引擎不拦，应用经 hostkit.may_act 拦）。
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from procedo.api import (
    EngineConfig,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition,
)
from procedo.contrib import cel_vocabulary, hostkit

STATIC_DIR = Path(__file__).resolve().parent / "static"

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
    "sections": [{"key": "base", "title": "费用与事由", "keys": ["amount", "reason"]}],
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


def _host_module() -> Any:
    """按文件位置加载同目录 E 模块（不依赖 sys.path 或包上下文，拷到哪都能跑）。"""
    path = Path(__file__).resolve().with_name("procedo_host.py")
    spec = importlib.util.spec_from_file_location("todo_center_procedo_host", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _designer_module() -> Any:
    """加载同目录设计器挂载助手（E 模块，与模板逐字节一致）。"""
    path = Path(__file__).resolve().with_name("procedo_designer.py")
    spec = importlib.util.spec_from_file_location("todo_center_procedo_designer", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _default_designer_register() -> Callable[[FastAPI, ProcessEngine], Any] | None:
    """仓库内默认设计器后端（examples/web）；参考实现拷出后可用 designer_register 注入。"""
    # 以脚本方式运行（python examples/todo_center/todo_center.py）时 sys.path[0] 是脚本目录，
    # 仓库根不在路径上——先补上，否则同一文件两种启动方式一边有设计器一边没有。
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "examples" / "web" / "app.py").is_file() and str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    try:
        from examples.web.app import register_designer_routes
    except ImportError:
        return None
    return register_designer_routes


def _current_user(request: Request) -> str:
    user = request.query_params.get("as") or request.headers.get("X-Actor") or ""
    if user not in ORG["users"]:
        raise HTTPException(401, "未登录（演示：?as=<用户>，真实应用接你的登录态）")
    return user


def _iso(moment: datetime | None) -> str:
    return moment.isoformat() if moment is not None else ""


def _detail_from_compiled(compiled: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """详情页（只读单据）用设计器表单：input 沿用编译产物并补宿主业务字段 reject_reason
    （驳回理由回显是宿主契约，不要求设计器表单里画这一列；PUIForm 会把不在 sections 里的
    字段归入「其他信息」组）。"""
    base = compiled["input"]
    props = dict(base.get("properties") or {})
    props.setdefault("reject_reason", {"type": "string", "title": "上次驳回理由"})
    return {**base, "type": "object", "properties": props}, compiled["form_layout"]


def _compiled_form_for(flow_code: str, engine: ProcessEngine) -> dict[str, Any] | None:
    """绑定该流程的表单的运行时产物（compiled）。没有/不可用返回 None（调用方回退硬编码表单）。

    表单目录解析与设计器子应用同源（``examples.web.form_routes.resolve_forms_dir``）：
    引擎库是文件时落库旁 ``.forms``（参考实现 create_app 的 DB 在 work 目录下）；内存库时
    设计器自己落临时目录、宿主看不见——按「未绑定」处理，不猜也不泄漏目录。
    """
    try:
        from examples.web.form_routes import resolve_forms_dir
    except ImportError:
        return None
    session_db = str(engine.config.db_file or engine.config.db_url or "")
    memory = session_db in (":memory:", "sqlite:///:memory:") or "mode=memory" in session_db
    if not session_db or memory:
        return None
    root = resolve_forms_dir(None, None, session_db)
    if not root.is_dir():
        return None
    candidates: list[tuple[str, dict[str, Any]]] = []
    for path in sorted(root.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get("flow_code") != flow_code:
            continue
        compiled = record.get("compiled")
        if (
            isinstance(compiled, dict)
            and isinstance(compiled.get("input"), dict)
            and isinstance(compiled.get("form_layout"), dict)
        ):
            candidates.append((str(record.get("updated_at") or ""), compiled))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _render_page(
    api_prefix: str,
    normalize_prefix: Callable[[str], str],
    page: str = "index.html",
    designer: dict[str, str] | None = None,
) -> str:
    prefix = normalize_prefix(api_prefix)
    boot = {
        "users": list(ORG["users"]),
        "user_roles": {u: v["roles"] for u, v in ORG["users"].items()},
        "action_meta": {
            k: {"label": v.label, "group": v.group} for k, v in hostkit.ACTION_SPECS.items()
        },
        "node_names": {n["code"]: n["name"] for n in FLOW["nodes"]},
        "node_kinds": {n["code"]: n["kind"] for n in FLOW["nodes"]},
        "node_order": [n["code"] for n in FLOW["nodes"]],
        "flow_code": FLOW["code"],
        "flow_name": FLOW["name"],
        "claim_title": "发起费用报销",
        "claim_button": "发起报销",
        "claim_submit_text": "提交报销",
        "show_user_switcher": True,
        "routes": {
            "todos": f"{prefix}/todos",
            "done": f"{prefix}/done",
            "cc": f"{prefix}/cc",
            "evidence": f"{prefix}/evidence",
            "claims": "/api/claims",
            "my_instances": "/api/my-instances",
            "form_model": "/api/form-model",
            "instance_detail": "/api/instance-detail",
        },
        "designer": designer,
    }
    boot_json = json.dumps(boot, ensure_ascii=False).replace("<", "\\u003c")
    html = (STATIC_DIR / "todo-center" / page).read_text(encoding="utf-8")
    return html.replace("__BOOT_JSON__", boot_json).replace("__STATIC_PREFIX__", "/static")


def create_app(
    db_dir: str | Path | None = None,
    *,
    allow_withdraw: bool = True,
    api_prefix: str = "/api",
    engine: ProcessEngine | None = None,
    current_user: Callable[[Request], str] | None = None,
    designer: bool = True,
    designer_register: Callable[[FastAPI, ProcessEngine], Any] | None = None,
    designer_lib_dir: str | Path | None = None,
    designer_api_prefix: str = "/designer",
) -> FastAPI:
    """组装 H 应用；传入外部 ``engine`` 时调用方负责已部署流程与引擎生命周期。

    ``designer``（缺省开）把设计器挂成独立子应用 ``/designer``，详情页出现「查看流程图」
    只读入口；``designer_register`` 缺省用仓库内 ``examples/web``，参考实现拷出后由宿主注入；
    ``designer_lib_dir``（或 ``PROCEDO_DESIGNER_LIB``）是前端产物目录，没有则不挂页面/链接。
    """
    host = _host_module()
    designer_host = _designer_module()
    if engine is None:
        work = Path(db_dir or tempfile.mkdtemp(prefix="todo_center_"))
        org = StaticOrgDirectory.from_dict(ORG)
        active_engine = ProcessEngine(
            EngineConfig(
                db_file=str(work / "procedo.db"),
                org=org,
                expression_functions=cel_vocabulary(org),
            )
        )
        active_engine.repository.deploy(load_definition(json.dumps(FLOW), create_registry()))
    else:
        active_engine = engine
    auth = current_user or _current_user
    claims: dict[str, dict[str, Any]] = {}  # 玩具单据表；真实应用=业务库（SKILL 蓝图）
    seq = {"n": 0}

    app = FastAPI(title="procedo 待办中心参考实现")

    @app.post("/api/claims")
    def create_claim(body: dict[str, Any], request: Request) -> dict[str, Any]:
        applicant = auth(request)
        try:
            amount = float(body.get("amount") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "金额须为数字") from exc
        reason = str(body.get("reason") or "").strip()
        if not math.isfinite(amount) or amount <= 0 or not reason:
            raise HTTPException(422, "金额与事由必填")
        seq["n"] += 1
        claim_no = f"BX-{seq['n']:04d}"
        iid = active_engine.runtime.start_process(
            FLOW["code"],
            start_user=applicant,
            variables={"amount": amount, "reject_reason": ""},  # 变量只放判断字段
            business_key=claim_no,
        )
        claims[claim_no] = {
            "instance_id": iid,
            "applicant": applicant,
            "amount": amount,
            "reason": reason,
        }
        return {"claim_no": claim_no, "instance_id": iid}

    @app.get("/api/form-model")
    def form_model() -> dict[str, Any]:
        # 设计器里绑定本流程并保存过的表单 → 用它的运行时产物（input + form_layout）；
        # 没有绑定表单则回退参考实现自带的硬编码表单（旧行为不变）
        compiled = _compiled_form_for(FLOW["code"], active_engine)
        if compiled is not None:
            return {
                "flow_code": FLOW["code"],
                "input": compiled["input"],
                "form_layout": compiled["form_layout"],
            }
        return {
            "flow_code": FLOW["code"],
            "input": START_FORM_INPUT,
            "form_layout": FORM_LAYOUT,
        }

    @app.get("/api/instance-detail/{instance_id}")
    def instance_detail(instance_id: str, request: Request) -> dict[str, Any]:
        auth(request)
        info = active_engine.runtime.get_instance(instance_id)
        variables = active_engine.runtime.variables_of(instance_id) or {}
        claim = next((c for c in claims.values() if c["instance_id"] == instance_id), None)
        compiled = _compiled_form_for(FLOW["code"], active_engine)
        if compiled is not None:
            detail_input, detail_layout = _detail_from_compiled(compiled)
        else:
            detail_input, detail_layout = DETAIL_FORM_INPUT, DETAIL_LAYOUT
        return {
            "instance_id": instance_id,
            "business_key": info.business_key or (claim or {}).get("claim_no", ""),
            "input": detail_input,
            "form_layout": detail_layout,
            "value": {
                "amount": variables.get("amount", (claim or {}).get("amount")),
                "reason": (claim or {}).get("reason", variables.get("reason", "")),
                "reject_reason": variables.get("reject_reason") or "",
            },
            "instance": {
                "state": info.state,
                "start_user": info.start_user,
                "started_at": _iso(info.started_at),
                "finished_at": _iso(info.finished_at),
                "business_key": info.business_key or (claim or {}).get("claim_no", ""),
                "definition_code": info.definition_code,
            },
            # 令牌面：会签票数进度（approve_count/item_count）与未完结当前节点
            "tokens": [
                token.model_dump(mode="json") for token in active_engine.history.tokens(instance_id)
            ],
            # 未完结待办（会签待投名单 / 当前节点办理人）；冻结态同样列出（动作表为空）
            "pending": [
                {
                    "task_id": task.id,
                    "activity_code": task.activity_code,
                    "name": task.name,
                    "task_type": task.task_type,
                    "assignee": task.assignee,
                }
                for task in active_engine.task.list_tasks(instance_id=instance_id)
            ],
        }

    @app.get("/api/my-instances")
    def my_instances(request: Request) -> dict[str, Any]:
        """我发起的（H 侧按登录人过滤：实例列表 API 无 start_user 过滤维）。"""
        user = auth(request)
        items: list[dict[str, Any]] = []
        for info in active_engine.history.instances(limit=200):
            if info.start_user != user:
                continue
            claim = next((c for c in claims.values() if c["instance_id"] == info.id), None)
            pending = active_engine.task.list_tasks(instance_id=info.id)
            items.append(
                {
                    "instance_id": info.id,
                    "business_key": info.business_key or (claim or {}).get("claim_no", ""),
                    "applicant": info.start_user,
                    "state": info.state,
                    "started_at": _iso(info.started_at),
                    "finished_at": _iso(info.finished_at),
                    "current_nodes": [
                        {"code": task.activity_code, "name": task.name} for task in pending
                    ],
                    "amount": (claim or {}).get("amount"),
                }
            )
            if len(items) >= 50:
                break
        return {"user": user, "items": items}

    @app.get("/")
    def index() -> HTMLResponse:
        return HTMLResponse(
            _render_page(api_prefix, host.normalize_api_prefix, designer=designer_boot)
        )

    @app.get("/m")
    def mobile_page() -> HTMLResponse:
        """移动端 H5 入口（同一 BOOT / 同一 JSON 端点，仅页面壳不同）。"""
        return HTMLResponse(
            _render_page(
                api_prefix, host.normalize_api_prefix, "mobile.html", designer=designer_boot
            )
        )

    host.install_error_handlers(app)
    app.include_router(
        host.build_router(active_engine, auth, allow_withdraw=allow_withdraw, api_prefix=api_prefix)
    )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    register = designer_register
    if designer and register is None:
        register = _default_designer_register()
    designer_boot = (
        designer_host.mount_designer(
            app,
            active_engine,
            register_routes=register,
            lib_dir=designer_lib_dir,
            static_dir=STATIC_DIR,
            api_prefix=designer_api_prefix,
        )
        if designer
        else None
    )
    return app


def __getattr__(name: str) -> Any:
    """``uvicorn examples.todo_center.todo_center:app`` 惰性默认应用（import 不建库）。"""
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)


if __name__ == "__main__":
    import uvicorn

    print("待办中心参考实现 → http://127.0.0.1:8021 （身份按钮即演示登录）")
    uvicorn.run(create_app(), host="127.0.0.1", port=8021)
