"""设计器定义面：节点类型元数据 / 定义 CRUD / 发布 / 校验 / 语义 diff / 版本判定预演。

``register_definition_routes(app, engine)`` 把这一族挂到应用上，无独立状态。
发布预检（``POST /api/definitions/{code}/verdict``）与 deploy 内部同一份判定——
编辑期就能看到「这次改动会被判成 major 还是 minor、有没有破坏性变更」，
发布动作本身留给流水线。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from procedo.api import (
    InvalidDefinition,
    IssueLevel,
    ProcedoError,
    ProcessEngine,
    load_definition,
    semantic_diff,
)

from ._helpers import issues_payload, parse_spec

__all__ = ["FORM_EXCLUDE", "register_definition_routes"]

# 属性面板不渲染的基础字段：code 由设计器生成、kind 固定、
# hooks/properties 属于高级用法（Spec JSON Tab 直接编辑）
FORM_EXCLUDE = ("code", "kind", "hooks", "properties")


def register_definition_routes(app: FastAPI, engine: ProcessEngine) -> None:
    drafts = app.state.drafts

    @app.get("/api/node-kinds")
    def node_kinds() -> list[dict[str, Any]]:
        """节点类型元数据：registry ui + Spec 的 JSON Schema（表单由此自动生成）。"""
        result: list[dict[str, Any]] = []
        for kind in engine.config.node_registry.kinds():
            registration = engine.config.node_registry.registration(kind)
            result.append(
                {
                    "kind": kind,
                    "ui": registration.ui,
                    "form_exclude": list(FORM_EXCLUDE),
                    "schema": registration.spec.model_json_schema(),
                }
            )
        return result

    @app.get("/api/definitions")
    def list_definitions() -> list[dict[str, Any]]:
        """已发布定义摘要与文件草稿合并（draft_version 由草稿文件 seq 提供）。"""
        items: dict[str, dict[str, Any]] = {}
        for row in engine.repository.list_summaries():
            items[row["code"]] = {
                "code": row["code"],
                "name": row["name"],
                "draft_version": None,
                "published_version": row.get("published_version"),
                "updated_at": row.get("updated_at") or "",
            }
        for d in drafts.list_drafts():
            code = str(d["code"])
            prev = items.get(code)
            items[code] = {
                "code": code,
                "name": str(d.get("name") or (prev["name"] if prev else "") or code),
                "draft_version": int(d["seq"]),
                "published_version": prev.get("published_version") if prev else None,
                "updated_at": str(
                    d.get("updated_at") or (prev.get("updated_at") if prev else "") or ""
                ),
            }
        return [items[k] for k in sorted(items)]

    @app.get("/api/definitions/{code}")
    def get_definition(code: str, source: str = "auto") -> dict[str, Any]:
        """取定义内容。``source=published`` 强制取已发布版——导出去 git 的唯一正确
        来源：drift 按发布版本内容哈希对账，导出草稿会让该 code 恒显示为未部署。
        """
        if source == "published":
            try:
                spec = engine.repository.get_definition_json(code)
                definition = engine.repository.get_definition(code)
            except ProcedoError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            return {
                "code": code,
                "name": definition.name,
                "draft_version": None,
                "published_version": definition.major,
                "spec": spec,
            }
        published_version = _latest_published_version(engine, code)
        draft = drafts.get(code)
        if draft is not None:
            # 布局分离：草稿文件 spec 与 layout 分字段存，响应时合回设计器期望的形状
            spec = {**draft["spec"], "layout": draft.get("layout") or {}}
            return {
                "code": code,
                "name": draft.get("name") or code,
                "draft_version": draft["seq"],
                "published_version": published_version,
                "spec": spec,
            }
        # 无草稿：返回已发布内容作为新草稿的基底
        try:
            spec = engine.repository.get_definition_json(code)
        except ProcedoError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "code": code,
            "name": spec.get("name", code),
            "draft_version": None,
            "published_version": published_version,
            "spec": spec,
        }

    @app.put("/api/definitions/{code}")
    def save_draft(code: str, body: dict[str, Any]) -> dict[str, Any]:
        """保存草稿到文件存储（文件在则覆盖保留 seq，发布删文件后重存从 1 起）。"""
        body = {**body, "code": code}
        definition = parse_spec(engine, body)
        version = drafts.save(definition)
        return {"code": code, "version": version, "status": "draft"}

    @app.post("/api/definitions/{code}/publish")
    def publish(
        code: str,
        body: dict[str, Any] | None = None,
        published_by: str | None = None,
    ) -> dict[str, Any]:
        """发布（deploy：校验＋版本判定＋落库＋事件；422＝校验不过）。

        两种入口（framework 化拍板 2，2027-01-02）：

        - 带 body ``{"spec": <定义 JSON>}``：**当前内存 spec 直发**——解析、
          校验后直接 ``engine.repository.deploy``，**不读也不写 ``.drafts``**
          （同 code 旧草稿文件保持不动，语义最简单可预测）；发布的是屏幕上
          这份内容，不再是服务器上的旧草稿。
        - 无 body：旧行为——读 ``.drafts`` 草稿发布，成功后删草稿文件。

        ``?published_by=``（或宿主网关注入）作发布归因；缺省 ``designer``。
        受信部署中宿主应以服务端会话身份为准，避免任何人伪造归因头。
        """
        raw_spec = body.get("spec") if isinstance(body, dict) else None
        if raw_spec is not None:
            if not isinstance(raw_spec, dict):
                raise HTTPException(status_code=422, detail="body.spec 必须是流程定义 JSON 对象")
            spec = {**raw_spec, "code": code}
            definition = parse_spec(engine, spec)
            try:
                verdict = engine.repository.deploy(
                    definition, published_by=published_by or "designer"
                )
            except InvalidDefinition as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "校验未通过，禁止发布",
                        "issues": issues_payload(exc.issues),
                    },
                ) from exc
        else:
            try:
                verdict = drafts.publish(code, engine, published_by=published_by or "designer")
            except InvalidDefinition as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "校验未通过，禁止发布",
                        "issues": issues_payload(exc.issues),
                    },
                ) from exc
            except ProcedoError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
        payload = verdict.as_event_payload()
        return {
            "code": code,
            "version": verdict.next_major,
            "revision": verdict.next_revision,
            "breaking": verdict.breaking,
            # 版本判定全貌：破坏性明细在 triggered_rules（breaking 只是布尔）；
            # identical_to 非 None ＝ 内容与该已发布版本相同（幂等去重，未落库）
            "triggered_rules": payload["triggered_rules"],
            "identical_to": payload["identical_to"],
            "status": "published",
        }

    @app.post("/api/validate")
    def validate(body: dict[str, Any], deploy: bool = False) -> dict[str, Any]:
        """设计时校验（不落库）。body 即模板 JSON。

        ``?deploy=true`` 追加部署期校验预演（编辑期前移）：L3 引用完整性 +
        L4 目录实体存在性，把「点发布才炸」提前到编辑期以 WARNING 呈现。
        """
        definition = parse_spec(engine, body)
        issues = engine.repository.validate(definition)
        if deploy:
            issues = issues + engine.repository.validate_deploy_preview(definition)
        errors = sum(1 for issue in issues if issue.level == IssueLevel.ERROR)
        return {"ok": errors == 0, "issues": issues_payload(issues)}

    @app.post("/api/definitions/{code}/diff")
    def diff_with_published(code: str, body: dict[str, Any]) -> dict[str, Any]:
        """把请求体里的 Spec 与最新已发布版本做语义 diff（layout/版本号忽略）。

        无已发布版本时返回 first_publish=true（变更清单留空，前端按全量展示）。
        """
        definition = parse_spec(engine, body)
        try:
            base_json = engine.repository.get_definition_json(code)
        except ProcedoError:
            return {"base_version": None, "first_publish": True, "has_changes": True, "changes": []}
        base = load_definition(base_json, engine.config.node_registry)
        changes = semantic_diff(base, definition)
        return {
            "base_version": base.major,
            "first_publish": False,
            "has_changes": bool(changes),
            "changes": changes,
        }

    @app.post("/api/definitions/{code}/verdict")
    def verdict_preview(code: str, body: dict[str, Any]) -> dict[str, Any]:
        """版本判定预演（只判定不落库）：下一版号 / 破坏性规则 / 幂等去重。

        CI 里「提交会发生什么」与设计器里「这份改动会被判成什么」同一份结果——
        编辑期把发布的后果前移，发布动作本身留给流水线。
        """
        definition = parse_spec(engine, body)
        try:
            preview = engine.repository.verdict(definition)
        except ProcedoError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return dict(preview.as_event_payload())


def _latest_published_version(engine: ProcessEngine, code: str) -> int | None:
    try:
        return engine.repository.get_definition(code).major
    except ProcedoError:
        return None
