"""{{project_name}} 入口（H＝host-owned）：登录占位、业务发起端点、路由挂载。"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException, Request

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


def create_app(db_file: str | Path | None = None, *, allow_withdraw: bool = True) -> FastAPI:
    engine: ProcessEngine = create_engine(db_file)
    app = FastAPI(title="{{project_name}}")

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
    return app


def __getattr__(name: str) -> Any:
    """``uvicorn app.main:app`` 惰性默认应用（import 本模块不自动建库）。"""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
