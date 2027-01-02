"""设计器 /publish 可选 body spec 直发（framework 化拍板 2 / 批 2）。

用户视角：在设计器里改完图（内存 spec），点「发布」发布的必须正是屏幕上
这份内容；宿主进程内宿主也可以跳过草稿文件直接发布。带 body spec 时
**不读也不写 `.drafts`**（旧草稿文件保持不动）；不带 body 走旧行为
（读草稿发布，成功删文件）；校验失败 422 且库和草稿目录都不留痕迹。
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from examples.web.app import create_designer_app
from procedo.api import EngineConfig, ProcessEngine

SPEC: dict = {
    "code": "publish_body_flow",
    "name": "直发回归流程",
    "nodes": [
        {"code": "start", "name": "发起", "kind": "start"},
        {"code": "approve", "name": "审批", "kind": "user_task", "assignee": "'u_bob'"},
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "approve"},
        {"source": "approve", "target": "end"},
    ],
    "layout": {},
}

BAD_SPEC: dict = {
    "code": "publish_body_flow",
    "name": "直发回归流程",
    "nodes": [
        {"code": "start", "name": "发起", "kind": "start"},
        {
            "code": "approve",
            "name": "审批",
            "kind": "user_task",
            "assignee": "manager_of(",  # 非法 CEL：设计期 ERROR，deploy 拒绝
        },
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "approve"},
        {"source": "approve", "target": "end"},
    ],
    "layout": {},
}


def _client(tmp_path: Path, engine: ProcessEngine) -> TestClient:
    app = create_designer_app(engine, drafts_dir=tmp_path / ".drafts")
    return TestClient(app)


def _definition_rows(engine: ProcessEngine) -> int:
    from sqlalchemy import text

    with engine.session_factory() as session:
        return int(session.execute(text("SELECT COUNT(*) FROM wf_process_definition")).scalar_one())


def test_publish_with_body_spec_publishes_screen_content_without_touching_drafts(
    tmp_path: Path,
) -> None:
    """带 body spec 直发：发布的就是送来的这份内容；草稿目录零写入。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(tmp_path, engine)

    resp = client.post(
        "/api/definitions/publish_body_flow/publish",
        json={"spec": SPEC},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["version"] == 1
    assert payload["status"] == "published"

    # 主库确有这份定义
    assert _definition_rows(engine) == 1
    versions = engine.repository.published_versions("publish_body_flow")
    assert len(versions) == 1
    # **什么没发生**：草稿目录里没有出现这个 code 的文件（body 直发不落 .drafts）
    assert not (tmp_path / ".drafts").exists() or not list(
        (tmp_path / ".drafts").glob("publish_body_flow*")
    )


def test_publish_without_body_keeps_draft_roundtrip(tmp_path: Path) -> None:
    """不带 body：旧行为保持——读 .drafts 发布，成功后草稿文件删除。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(tmp_path, engine)

    saved = client.put("/api/definitions/publish_body_flow", json=SPEC)
    assert saved.status_code == 200
    draft_file = tmp_path / ".drafts" / "publish_body_flow.json"
    assert draft_file.exists()

    resp = client.post("/api/definitions/publish_body_flow/publish")
    assert resp.status_code == 200
    assert resp.json()["version"] == 1
    # 旧行为：发布成功即删草稿文件
    assert not draft_file.exists()


def test_publish_body_spec_validation_failure_leaves_no_trace(tmp_path: Path) -> None:
    """校验失败 422：**什么都没发生**——定义表零行、草稿目录零写入。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(tmp_path, engine)

    resp = client.post("/api/definitions/publish_body_flow/publish", json={"spec": BAD_SPEC})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert "issues" in detail

    assert _definition_rows(engine) == 0
    assert not (tmp_path / ".drafts").exists() or not list((tmp_path / ".drafts").glob("*"))


def test_publish_body_spec_records_published_by(tmp_path: Path) -> None:
    """发布归因：?published_by= 进版本记录；缺省仍是 designer。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(tmp_path, engine)

    resp = client.post(
        "/api/definitions/publish_body_flow/publish?published_by=u_admin",
        json={"spec": SPEC},
    )
    assert resp.status_code == 200
    versions = engine.repository.published_versions("publish_body_flow")
    assert versions[0]["published_by"] == "u_admin"

    resp2 = client.post(
        "/api/definitions/publish_body_flow/publish",
        json={
            "spec": {
                **SPEC,
                "nodes": [
                    *SPEC["nodes"][:1],
                    dict(SPEC["nodes"][1], name="审批二"),
                    *SPEC["nodes"][2:],
                ],
            }
        },
    )
    assert resp2.status_code == 200
    versions = engine.repository.published_versions("publish_body_flow")
    assert versions[0]["published_by"] == "designer"  # 缺省归因不丢
