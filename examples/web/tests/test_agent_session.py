"""批 4b：Agent 对话协同宿主会话（spec + seq 防覆盖）与显式确认发布回归。

业务视角：Agent 生成流程时用户也在画布上改图，晚到的 Agent 候选不能把用户刚改的内容盖掉；
未经人确认，预览/候选稿绝不能直接写进生产运行库；发布后老单子仍按发起时快照办完。
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from examples.web.agent_session import (
    AgentDraftSession,
    StaleCandidateError,
    deploy_confirmed,
)
from procedo.api import EngineConfig, ProcessEngine

SPEC: dict[str, Any] = {
    "code": "agent_leave",
    "name": "请假审批",
    "nodes": [
        {"code": "start", "name": "发起", "kind": "start"},
        {"code": "approve", "name": "主管审批", "kind": "user_task", "assignee": "'u_boss'"},
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "approve"},
        {"source": "approve", "target": "end"},
    ],
    "layout": {},
}


def test_late_agent_callback_with_old_base_seq_is_marked_stale_on_arrival() -> None:
    session = AgentDraftSession(SPEC)
    hand_edited = copy.deepcopy(SPEC)
    hand_edited["nodes"][1]["name"] = "人在画布改的主管审批"
    session.edit_from_canvas(hand_edited)  # 用户先改画布：seq 0 -> 1

    # Agent 基于它看到的 seq=0 晚到提交：一到就立即判 stale
    snap = session.submit_candidate({**SPEC, "name": "Agent 改的流程名"}, base_seq=0)
    assert snap["seq"] == 1
    assert snap["candidate_status"] == "stale"

    with pytest.raises(StaleCandidateError):
        session.adopt_candidate()
    still = session.snapshot()
    assert still["seq"] == 1
    assert still["spec"]["nodes"][1]["name"] == "人在画布改的主管审批"  # 手改没被覆盖
    assert still["candidate_status"] == "stale"  # 候选仍在待人处理

    forced = session.adopt_candidate(force=True)
    assert forced["seq"] == 2
    assert forced["candidate_status"] == "none"
    assert forced["spec"]["name"] == "Agent 改的流程名"


def test_snapshot_returns_copies_and_rejects_partial_or_cross_code_specs() -> None:
    session = AgentDraftSession(SPEC)
    snap = session.snapshot()
    snap["spec"]["nodes"][0]["name"] = "外部乱改"
    assert session.snapshot()["spec"]["nodes"][0]["name"] == "发起"

    with pytest.raises(ValueError, match="完整"):
        session.submit_candidate({"code": "agent_leave", "nodes": []})
    with pytest.raises(ValueError, match="不一致"):
        session.edit_from_canvas({**SPEC, "code": "another_code"})
    with pytest.raises(ValueError, match="不在本会话近期历史"):
        session.submit_candidate(SPEC, base_seq=99)


def test_deploy_confirmed_requires_human_confirm_and_keeps_running_instance_snapshot() -> None:
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    first = deploy_confirmed(engine, SPEC, published_by="admin", confirm=True)
    assert first["version"] == 1

    iid = engine.runtime.start_process("agent_leave", start_user="u_boss", variables={})

    with pytest.raises(ValueError, match="confirm=True"):
        deploy_confirmed(
            engine, {**SPEC, "name": "未确认的版本"}, published_by="admin", confirm=False
        )
    with pytest.raises(ValueError, match="published_by"):
        deploy_confirmed(engine, {**SPEC, "name": "缺归因"}, published_by="", confirm=True)

    # 两个拒绝发布都没有产生新版本；显式确认后才发 v2
    with engine.session_factory() as s:
        assert s.execute(text("SELECT COUNT(*) FROM wf_process_definition")).scalar_one() == 1
    # 改显示名只进同一 major 的修订 v1.1：不升主版本，但仍是新修订
    minor = deploy_confirmed(
        engine, {**SPEC, "name": "改名后的修订版"}, published_by="admin", confirm=True
    )
    assert minor["version"] == 1 and minor["revision"] > first["revision"]

    # 删审批节点（start 直连 end）属破坏性变更：升 major 到 v2；在跑老实例仍钉在 v1 快照
    breaking_spec: dict[str, Any] = {
        **SPEC,
        "nodes": [SPEC["nodes"][0], SPEC["nodes"][2]],
        "flows": [{"source": "start", "target": "end"}],
    }
    second = deploy_confirmed(engine, breaking_spec, published_by="admin", confirm=True)
    assert second["version"] == 2
    assert second["breaking"] is True

    with engine.session_factory() as s:
        row = s.execute(text("SELECT definition_major FROM wf_process_instance")).fetchone()
        assert row is not None and int(row[0]) == 1
    engine.close()
    assert iid


def test_admin_subapp_dependencies_actually_guard_designer_routes(
    tmp_path: Path,
) -> None:
    """鉴权示范：把 dependencies 挂在承载设计器路由的那个子 FastAPI 上才真的拦截。

    反例（不要在文档/代码里教错）：在父 FastAPI(dependencies=...) 上挂依赖再 mount 子应用，
    挂载的子应用路由不经过父路由器依赖，会绕过鉴权。
    """
    from fastapi import Depends, FastAPI, Header, HTTPException
    from fastapi.testclient import TestClient

    from examples.web.app import register_designer_routes

    def require_admin(x_actor: str | None = Header(default=None)) -> str:
        if x_actor != "u_admin":
            raise HTTPException(status_code=403, detail="需要流程管理员权限")
        return x_actor

    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    sub = FastAPI(dependencies=[Depends(require_admin)])
    register_designer_routes(sub, engine, drafts_dir=tmp_path / ".drafts")
    outer = FastAPI()
    outer.mount("/designer", sub)

    with TestClient(outer) as client:
        # 即使前端偷偷把 capabilities.publish 打开，后端无管理员身份照样 403
        assert client.get("/designer/api/health").status_code == 403
        assert client.post("/designer/api/definitions/agent_leave/publish").status_code == 403
        # 管理员凭据可通过（非空 JSON 数组/列表语义随接口而定）
        assert client.get("/designer/api/health", headers={"X-Actor": "u_admin"}).status_code == 200
        pub = client.post(
            "/designer/api/definitions/agent_leave/publish?published_by=u_admin",
            json={"spec": SPEC},
            headers={"X-Actor": "u_admin"},
        )
        assert pub.status_code == 200, pub.text
    engine.close()
