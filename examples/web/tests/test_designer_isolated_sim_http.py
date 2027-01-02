"""设计器模拟隔离（HTTP 路由级，framework 化拍板 2 / 批 2）。

用户视角：宿主把设计器 API 挂在生产引擎上后，管理员的「试运行 / 场景」
**不会在生产库留下实例和任务行**——默认走独立模拟会话引擎（内存库）；
想回到旧的直连形态要显式传 `simulation_engine=engine`（文档明示副作用）。
已发布版模拟（`?major=`）同样只落在模拟会话库。
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from examples.web.app import create_designer_app
from procedo.api import EngineConfig, ProcessEngine, load_definition

SPEC: dict = {
    "code": "isolated_route_flow",
    "name": "隔离路由回归流程",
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


def _client(engine: ProcessEngine, tmp_path: Path, **kwargs: object) -> TestClient:
    app = create_designer_app(engine, drafts_dir=tmp_path / ".drafts", **kwargs)  # type: ignore[arg-type]
    return TestClient(app)


def _instances(engine: ProcessEngine) -> int:
    with engine.session_factory() as session:
        return int(session.execute(text("SELECT COUNT(*) FROM wf_process_instance")).scalar_one())


def test_simulate_defaults_to_isolated_engine(tmp_path: Path) -> None:
    """默认（不传 simulation_engine）：模拟跑完 200，生产库实例数**恒为 0**。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(engine, tmp_path)
    resp = client.post(
        "/api/definitions/isolated_route_flow/simulate?start_user=u_bob",
        json={"spec": SPEC, "variables": {}},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["final_state"] == "completed"
    # **什么没发生**：主引擎库零实例行
    assert _instances(engine) == 0


def test_scenario_run_defaults_to_isolated_engine(tmp_path: Path) -> None:
    """场景运行默认同样隔离：主库零实例行。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    client = _client(engine, tmp_path)
    script = {
        "name": "回归",
        "steps": [
            {"node": "approve", "by": "u_bob", "action": "complete"},
        ],
        "assertions": [{"type": "final_state", "equals": "completed"}],
    }
    resp = client.post(
        "/api/definitions/isolated_route_flow/scenarios/run",
        json={"script": script, "spec": SPEC},
    )
    assert resp.status_code == 200, resp.text
    assert _instances(engine) == 0


def test_explicit_shared_engine_restores_direct_mode(tmp_path: Path) -> None:
    """显式传 simulation_engine=engine：旧行为（模拟行落传入引擎的库）。"""
    engine = ProcessEngine(EngineConfig(db_file=str(tmp_path / "main.db")))
    client = _client(engine, tmp_path, simulation_engine=engine)
    resp = client.post(
        "/api/definitions/isolated_route_flow/simulate?start_user=u_bob",
        json={"spec": SPEC, "variables": {}},
    )
    assert resp.status_code == 200
    # 直连形态：模拟实例行落在传入引擎的库（文档明示的副作用）
    assert _instances(engine) == 1


def test_published_version_simulation_is_isolated(tmp_path: Path) -> None:
    """?major= 模拟已发布版：从主库取已发布内容、在模拟会话库跑——主库零实例行。"""
    engine = ProcessEngine(EngineConfig(db_file=":memory:"))
    verdict = engine.repository.deploy(
        load_definition(SPEC, engine.config.node_registry),
        published_by="tester",
    )
    assert verdict.next_major == 1
    client = _client(engine, tmp_path)
    resp = client.post(
        "/api/definitions/isolated_route_flow/simulate?major=1&start_user=u_bob",
        json={"variables": {}},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["final_state"] == "completed"
    # **什么没发生**：主库（含已发布定义的库）零模拟实例行
    assert _instances(engine) == 0
