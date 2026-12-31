"""{{project_name}} 入口（H＝host-owned）：登录占位、业务发起端点、路由挂载。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from app.business import create_claim_record
from app.procedo_engine import ROOT, create_engine
from app.procedo_host import build_router, install_error_handlers
from procedo.api import ProcessEngine

FLOW_CODE = "expense_claim"


def _known_users() -> set[str]:
    data = yaml.safe_load((ROOT / "conformance" / "org.yaml").read_text(encoding="utf-8"))
    return set((data or {}).get("users") or {})


def _current_user(request: Request) -> str:
    """演示假登录（接你的真实认证；body.actor 永不采信）。"""
    user = request.query_params.get("as") or request.headers.get("X-Actor") or ""
    if user not in _known_users():
        raise HTTPException(401, "未登录（演示：?as=<org.yaml 用户>）")
    return user


def _flow_input() -> dict[str, Any]:
    """从已部署的流程定义 JSON 读取语义契约 input（JSON Schema）。"""
    flow_path = ROOT / "flows" / f"{FLOW_CODE}.json"
    data = json.loads(flow_path.read_text(encoding="utf-8"))
    return data.get("input") or {"type": "object", "properties": {}}


def _check_form_layout(layout: dict[str, Any] | None) -> None:
    """form_layout 归属主展示层：只能编排 input.properties 里已有的字段，widget 只认规格词表。"""
    if layout is None:
        return
    if not isinstance(layout, dict):
        raise HTTPException(422, "form_layout 须为 JSON 对象或 null")
    if layout.get("labelPosition", "top") not in ("top", "left"):
        raise HTTPException(422, "labelPosition 仅支持 top / left")
    allowed = set((_flow_input().get("properties") or {}).keys())
    used = set((layout.get("fields") or {}).keys())
    for sec in layout.get("sections") or []:
        used.update(sec.get("keys") or [])
    extra = sorted(used - allowed)
    if extra:
        raise HTTPException(422, f"form_layout 引用了 input.properties 之外的字段：{extra}")
    widgets = {"input", "textarea", "amount", "number", "select", "radio",
               "switch", "date", "user", "file", "subtable"}
    bad = sorted(
        key for key, cfg in (layout.get("fields") or {}).items()
        if isinstance(cfg, dict) and cfg.get("widget") not in (None, *widgets)
    )
    if bad:
        raise HTTPException(422, f"form_layout.widget 只认规格词表，这些字段超表：{bad}")


def create_app(db_file: str | Path | None = None, *, allow_withdraw: bool = True) -> FastAPI:
    engine: ProcessEngine = create_engine(db_file)
    app = FastAPI(title="{{project_name}}")
    form_layout_store: dict[str, dict[str, Any]] = {}  # 宿主展示层独立存储（不写入引擎定义表）

    @app.get("/api/form-model")
    def get_form_model() -> dict[str, Any]:
        """合并下发语义契约 input + 展示编排 form_layout（未配置时返回 null 由前端自动降级）。"""
        return {
            "flow_code": FLOW_CODE,
            "input": _flow_input(),
            "form_layout": form_layout_store.get(FLOW_CODE),
        }

    @app.put("/api/form-layout")
    def put_form_layout(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _current_user(request)
        layout = body.get("form_layout")
        _check_form_layout(layout)
        if layout is None:
            form_layout_store.pop(FLOW_CODE, None)
        else:
            form_layout_store[FLOW_CODE] = layout
        return {"ok": True, "form_layout": layout}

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
        iid = engine.runtime.start_process(
            FLOW_CODE,
            start_user=applicant,
            variables={"amount": amount, "reject_reason": ""},
        )
        row = create_claim_record(iid, applicant, amount, reason)
        return {"claim_no": row["claim_no"], "instance_id": iid}

    install_error_handlers(app)
    app.include_router(build_router(engine, _current_user, allow_withdraw=allow_withdraw))
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    return app


def __getattr__(name: str) -> Any:
    """``uvicorn app.main:app`` 惰性默认应用（import 本模块不自动建库）。"""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
