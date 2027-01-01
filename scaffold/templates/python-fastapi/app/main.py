"""{{project_name}} 入口（H＝host-owned）：登录占位、业务发起、表单/详情与页面组装。"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.business import create_claim_record, get_by_instance
from app.procedo_designer import mount_designer
from app.procedo_engine import ROOT, create_engine
from app.procedo_host import CurrentUser, build_router, install_error_handlers, normalize_api_prefix
from procedo.api import ProcessEngine
from procedo.contrib import hostkit

FLOW_CODE = "expense_claim"


def _iso(moment: datetime | None) -> str:
    return moment.isoformat() if moment is not None else ""


def _org_users() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / "conformance" / "org.yaml").read_text(encoding="utf-8"))
    return (data or {}).get("users") or {}


def _current_user(request: Request) -> str:
    """演示假登录（接你的真实认证；body.actor 永不采信）。"""
    user = request.query_params.get("as") or request.headers.get("X-Actor") or ""
    if user not in _org_users():
        raise HTTPException(401, "未登录（演示：?as=<org.yaml 用户>）")
    return user


def _flow_spec() -> dict[str, Any]:
    flow_path = ROOT / "flows" / f"{FLOW_CODE}.json"
    return json.loads(flow_path.read_text(encoding="utf-8"))


def _flow_input() -> dict[str, Any]:
    """从已部署的流程定义 JSON 读取语义契约 input（JSON Schema）。"""
    return _flow_spec().get("input") or {"type": "object", "properties": {}}


def _claim_form_input() -> dict[str, Any]:
    """H 发起表单契约：语义 input + 宿主业务字段 reason（reason 进业务表，不塞流程变量）。"""
    base = _flow_input()
    props = dict(base.get("properties") or {})
    props["reason"] = {"type": "string", "title": "报销事由"}
    required = list(dict.fromkeys([*(base.get("required") or []), "amount", "reason"]))
    return {**base, "type": "object", "properties": props, "required": required}


def _detail_form_input() -> dict[str, Any]:
    base = _claim_form_input()
    props = {
        **(base.get("properties") or {}),
        "reject_reason": {"type": "string", "title": "上次驳回理由"},
    }
    return {**base, "properties": props}


def _designer_form_dirs(db_file: str | Path | None) -> list[Path]:
    """设计器表单记录的候选目录（与宿主挂载设计器的方式对齐）：
    ``flows/forms``（设计器 definitions_dir 配成 flows 目录）或库旁 ``.forms``。"""
    dirs = [ROOT / "flows" / "forms"]
    raw = str(db_file or "")
    if raw and raw not in (":memory:", "sqlite:///:memory:") and "mode=memory" not in raw:
        dirs.append(Path(raw).expanduser().resolve().parent / ".forms")
    return [directory for directory in dirs if directory.is_dir()]


def _read_form_record(path: Path) -> dict[str, Any] | None:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def _compiled_of(record: dict[str, Any] | None) -> dict[str, Any] | None:
    compiled = record.get("compiled") if record else None
    if isinstance(compiled, dict) and isinstance(compiled.get("input"), dict) \
            and isinstance(compiled.get("form_layout"), dict):
        return compiled
    return None


def _node_form_code(node: str | None) -> str | None:
    """节点绑定的表单 code：``?node=<code>`` 取该节点，否则取 start 节点（发起表单）。
    绑定存节点扩展字段 ``properties.form``（设计器「发起/任务表单」卡写入 flows/*.json）。"""
    spec = _flow_spec()
    nodes = spec.get("nodes") or []
    if node:
        target = next((n for n in nodes if n.get("code") == node), None)
    else:
        target = next((n for n in nodes if n.get("kind") == "start"), None)
    if not isinstance(target, dict):
        return None
    props = target.get("properties")
    form = props.get("form") if isinstance(props, dict) else None
    return form if isinstance(form, str) and form else None


def _designer_compiled_form(node: str | None, db_file: str | Path | None) -> dict[str, Any] | None:
    """设计器绑定表单的运行时产物（compiled）：先按节点 properties.form 精确取，
    再按 flow_code 匹配取最新一张；都没有返回 None（调用方回退宿主表单）。"""
    dirs = _designer_form_dirs(db_file)
    code = _node_form_code(node)
    if code:
        for directory in dirs:
            path = directory / f"{code}.json"
            if path.is_file():
                compiled = _compiled_of(_read_form_record(path))
                if compiled is not None:
                    return compiled
    if node:
        return None  # 任务表单只认节点 properties.form 精确绑定，不模糊兜底
    # 发起表单（不带 node）：没有节点绑定再按 flow_code 匹配最新一张（兼容旧式流程）
    candidates: list[tuple[str, dict[str, Any]]] = []
    for directory in dirs:
        for path in sorted(directory.glob("*.json")):
            record = _read_form_record(path)
            if not record or record.get("flow_code") != FLOW_CODE:
                continue
            compiled = _compiled_of(record)
            if compiled is not None:
                candidates.append((str(record.get("updated_at") or ""), compiled))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _check_form_layout(layout: dict[str, Any] | None) -> None:
    """form_layout 只能编排表单 input.properties 已有字段，widget 只认规格词表。"""
    if layout is None:
        return
    if not isinstance(layout, dict):
        raise HTTPException(422, "form_layout 须为 JSON 对象或 null")
    if layout.get("labelPosition", "top") not in ("top", "left"):
        raise HTTPException(422, "labelPosition 仅支持 top / left")
    allowed = set((_claim_form_input().get("properties") or {}).keys())
    used = set((layout.get("fields") or {}).keys())
    for sec in layout.get("sections") or []:
        used.update(sec.get("keys") or [])
    extra = sorted(used - allowed)
    if extra:
        raise HTTPException(422, f"form_layout 引用了 input.properties 之外的字段：{extra}")
    widgets = {
        "input",
        "textarea",
        "amount",
        "number",
        "select",
        "radio",
        "switch",
        "date",
        "user",
        "file",
        "subtable",
    }
    bad = sorted(
        key
        for key, cfg in (layout.get("fields") or {}).items()
        if isinstance(cfg, dict) and cfg.get("widget") not in (None, *widgets)
    )
    if bad:
        raise HTTPException(422, f"form_layout.widget 只认规格词表，这些字段超表：{bad}")


def _render_page(
    api_prefix: str, page: str = "index.html", designer: dict[str, str] | None = None
) -> str:
    """渲染 H 页面壳（桌面 / 移动共用一个 BOOT）：注入身份展示与各端点 URL（C14 同源）。"""
    prefix = normalize_api_prefix(api_prefix)
    users = _org_users()
    spec = _flow_spec()
    nodes = spec.get("nodes") or []
    boot = {
        "users": list(users),
        "user_roles": {k: (v or {}).get("roles") or [] for k, v in users.items()},
        "action_meta": {
            k: {"label": v.label, "group": v.group} for k, v in hostkit.ACTION_SPECS.items()
        },
        "node_names": {n["code"]: n["name"] for n in nodes},
        "node_kinds": {n["code"]: n["kind"] for n in nodes},
        "node_order": [n["code"] for n in nodes],
        "flow_code": FLOW_CODE,
        "flow_name": spec.get("name") or FLOW_CODE,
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
        # 只读设计器入口：宿主配了后端+前端产物才有值（见 create_app 的 designer_* 参数）
        "designer": designer,
    }
    boot_json = json.dumps(boot, ensure_ascii=False).replace("<", "\\u003c")
    html = (ROOT / "static" / "todo-center" / page).read_text(encoding="utf-8")
    return html.replace("__BOOT_JSON__", boot_json).replace("__STATIC_PREFIX__", "/static")


def create_app(
    db_file: str | Path | None = None,
    *,
    allow_withdraw: bool = True,
    api_prefix: str = "/api",
    engine: ProcessEngine | None = None,
    current_user: CurrentUser | None = None,
    designer_register: Callable[[FastAPI, ProcessEngine], Any] | None = None,
    designer_lib_dir: str | Path | None = None,
    designer_api_prefix: str = "/designer",
) -> FastAPI:
    """组装 H 应用；可选把只读设计器挂成独立子应用。

    ``designer_register``：设计器后端注册函数（``(app, engine)`` 签名；拷入 ``examples/web``
    后按实际包路径导入 ``register_designer_routes``，需要时可先 ``functools.partial`` 固定
    ``definitions_dir`` 等参数）；``designer_lib_dir``（或 ``PROCEDO_DESIGNER_LIB``）：
    ``designer/dist-lib`` 前端产物目录。两者都给才在详情页露出「查看流程图」入口，
    页面为 ``/designer-view?code=<定义 code>``。
    """
    active_engine = engine if engine is not None else create_engine(db_file)
    active_db = str(db_file or getattr(active_engine.config, "db_file", "") or "")
    auth = current_user or _current_user
    app = FastAPI(title="{{project_name}}")
    form_layout_store: dict[str, dict[str, Any]] = {}  # 宿主展示层独立存储（不写入引擎定义表）
    designer_boot: dict[str, str] | None = None

    @app.get("/api/form-model")
    def get_form_model(node: str | None = None) -> dict[str, Any]:
        """合并下发发起 / 任务表单（未配置 form_layout 时 null 前端自动布局）。

        设计器里绑定过表单（节点 ``properties.form``，或按 flow_code 匹配到有 compiled
        的表单记录）→ 直接下发它的运行时产物 ``input + form_layout``；没有 → 回退宿主
        自己的 input + form_layout_store。``?node=<code>`` 取该节点的任务表单，不带取
        start 节点的发起表单。宿主业务字段（如 reason）与业务校验口径仍归本文件。
        """
        compiled = _designer_compiled_form(node, active_db)
        if compiled is not None:
            return {
                "flow_code": FLOW_CODE,
                "input": compiled["input"],
                "form_layout": compiled["form_layout"],
            }
        return {
            "flow_code": FLOW_CODE,
            "input": _claim_form_input(),
            "form_layout": form_layout_store.get(FLOW_CODE),
        }

    @app.put("/api/form-layout")
    def put_form_layout(body: dict[str, Any], request: Request) -> dict[str, Any]:
        auth(request)
        layout = body.get("form_layout")
        _check_form_layout(layout)
        if layout is None:
            form_layout_store.pop(FLOW_CODE, None)
        else:
            form_layout_store[FLOW_CODE] = layout
        return {"ok": True, "form_layout": layout}

    @app.post("/api/claims")
    def create_claim(body: dict[str, Any], request: Request) -> dict[str, Any]:
        applicant = auth(request)
        raw_amount = body.get("amount")
        try:
            amount = float(raw_amount or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "金额须为数字") from exc
        reason = str(body.get("reason") or "").strip()
        if not math.isfinite(amount) or amount <= 0 or not reason:
            raise HTTPException(422, "金额与事由必填")
        iid = active_engine.runtime.start_process(
            FLOW_CODE,
            start_user=applicant,
            variables={"amount": amount, "reject_reason": ""},
        )
        row = create_claim_record(iid, applicant, amount, reason)
        return {"claim_no": row["claim_no"], "instance_id": iid}

    @app.get("/api/instance-detail/{instance_id}")
    def instance_detail(instance_id: str, request: Request) -> dict[str, Any]:
        auth(request)
        info = active_engine.runtime.get_instance(instance_id)
        variables = active_engine.runtime.variables_of(instance_id) or {}
        claim = get_by_instance(instance_id) or {}
        return {
            "instance_id": instance_id,
            "business_key": info.business_key or claim.get("claim_no"),
            "input": _detail_form_input(),
            "form_layout": form_layout_store.get(FLOW_CODE),
            "value": {
                "amount": variables.get("amount", claim.get("amount")),
                "reason": claim.get("reason", variables.get("reason", "")),
                "reject_reason": variables.get("reject_reason") or "",
            },
            "instance": {
                "state": info.state,
                "start_user": info.start_user,
                "started_at": _iso(info.started_at),
                "finished_at": _iso(info.finished_at),
                "business_key": info.business_key or claim.get("claim_no") or "",
                "definition_code": info.definition_code,
            },
            # 令牌面：会签票数进度（approve_count/item_count）与未完结当前节点
            "tokens": [
                token.model_dump(mode="json")
                for token in active_engine.history.tokens(instance_id)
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
            claim = get_by_instance(info.id) or {}
            pending = active_engine.task.list_tasks(instance_id=info.id)
            items.append(
                {
                    "instance_id": info.id,
                    "business_key": info.business_key or claim.get("claim_no") or "",
                    "applicant": info.start_user,
                    "state": info.state,
                    "started_at": _iso(info.started_at),
                    "finished_at": _iso(info.finished_at),
                    "current_nodes": [
                        {"code": task.activity_code, "name": task.name} for task in pending
                    ],
                    "amount": claim.get("amount"),
                }
            )
            if len(items) >= 50:
                break
        return {"user": user, "items": items}

    @app.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse(_render_page(api_prefix, designer=designer_boot))

    @app.get("/m")
    def mobile_page() -> HTMLResponse:
        """移动端 H5 入口（同一 BOOT / 同一 JSON 端点，仅页面壳不同）。"""
        return HTMLResponse(_render_page(api_prefix, "mobile.html", designer=designer_boot))

    install_error_handlers(app)
    app.include_router(
        build_router(active_engine, auth, allow_withdraw=allow_withdraw, api_prefix=api_prefix)
    )
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    designer_boot = mount_designer(
        app,
        active_engine,
        register_routes=designer_register,
        lib_dir=designer_lib_dir,
        static_dir=ROOT / "static",
        api_prefix=designer_api_prefix,
    )
    return app


def __getattr__(name: str) -> Any:
    """``uvicorn app.main:app`` 惰性默认应用（import 本模块不自动建库）。"""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
