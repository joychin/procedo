"""REST /v2 definitions 面：search / deploy / get / retire（purge 仅 CLI）。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request

from flowork.api import IssueLevel, ProcessEngine, load_definition
from flowork.contrib.rest._common import (
    RestRequestError,
    actor_of,
    bool_or,
    dict_of,
    dump,
    int_or_none,
    page_payload,
    page_request,
    str_or_none,
    text_of,
)
from flowork.contrib.rest._responses import CursorPage, DeployAck, IssuesResponse, RetireAck

__all__ = ["register_definition_routes"]


def _issues_payload(issues: list[Any]) -> list[dict[str, Any]]:
    """校验结果出参（与错误体 details.issues 同形状：规则编码 + 定位）。"""
    return [
        {
            "level": str(issue.level),
            "rule": issue.rule,
            "message": issue.message,
            "node": issue.node,
            "flow": issue.flow,
        }
        for issue in issues
    ]


def register_definition_routes(app: FastAPI, engine: ProcessEngine) -> None:
    repository = engine.repository

    @app.post("/v2/definitions/search", response_model=CursorPage[dict[str, Any]])
    def definitions_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        # 形状守卫（修复后复查）：修前 str()/原样比较——数组/对象静默空列表
        rows = repository.list_definitions(
            code_prefix=str_or_none(flt.get("code_prefix"), "filter.code_prefix") or "",
            latest_only=bool_or(flt.get("latest_only"), "filter.latest_only", True),
        )
        status = str_or_none(flt.get("status"), "filter.status")
        if status:
            rows = [row for row in rows if row.get("status") == status]
        offset, limit = page_request(body.get("page"))
        return page_payload(rows, offset, limit)

    @app.post("/v2/definitions/validate", response_model=IssuesResponse)
    def validate_spec(body: dict[str, Any]) -> dict[str, Any]:
        """只校验不发布：设计时 + 部署期 L3/L4 一次看全（不落库）。

        与 deploy 同入参同严格度——发布时会拦的 ERROR 与只留痕的 WARNING
        都在这里出现；AI 设计师不必先起内存引擎彩排。
        """
        spec = body.get("spec")
        if not isinstance(spec, dict):
            raise RestRequestError("body.spec 必须是流程定义 JSON 对象")
        definition = load_definition(spec, engine.config.node_registry)
        issues = repository.pre_deploy_issues(definition)
        errors = sum(1 for issue in issues if issue.level == IssueLevel.ERROR)
        return {"ok": errors == 0, "issues": _issues_payload(issues)}

    @app.post("/v2/definitions/deploy", response_model=DeployAck)
    def deploy(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        spec = body.get("spec")
        if not isinstance(spec, dict):
            raise RestRequestError("body.spec 必须是流程定义 JSON 对象")
        definition = load_definition(spec, engine.config.node_registry)
        # 发布前预演回传 WARNING：字段拼错/未注册 handler/目录查无此人
        # 此前在 REST 发布通道静默——设计师只能离线 validate 才看得见
        warnings = [
            issue
            for issue in repository.pre_deploy_issues(definition)
            if issue.level == IssueLevel.WARNING
        ]
        verdict = repository.deploy(
            definition,
            published_by=actor_of(request, body),
            target_major=int_or_none(body.get("target_major"), "body.target_major"),
            force_major_reason=text_of(body.get("force_major_reason"), "body.force_major_reason"),
            allow_minor_reason=text_of(body.get("allow_minor_reason"), "body.allow_minor_reason"),
        )
        return {
            "code": definition.code,
            **dump(verdict),
            "warnings": _issues_payload(warnings),
        }

    @app.get("/v2/definitions/{code}")
    def get_definition(code: str, major: int | None = None, revision: int | None = None) -> Any:
        return repository.get_definition_json(code, major=major, revision=revision)

    @app.post("/v2/definitions/{code}/retire", response_model=RetireAck)
    def retire(request: Request, code: str, body: dict[str, Any]) -> dict[str, Any]:
        retired = repository.retire(
            code,
            actor=actor_of(request, body),
            reason=text_of(body.get("reason"), "body.reason"),
        )
        return {"code": code, "retired": retired}
