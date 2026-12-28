"""REST 运维面收尾批（2026-12-28，多智能体对打 FINDINGS #7/#12/#15）。

修前三处缺口（红态即本文件的断言）：

- 故障单处置只有 MCP 的 resolve_incident 能走，REST 404——独立部署的运维
  遇到挂起实例被迫换通道（FINDINGS #7）；
- deploy 响应看不到设计期/部署期 WARNING，也没有「只校验不发布」端点，
  AI 设计师只能靠内存引擎彩排预取判定（FINDINGS #15）；
- claim/unclaim 是全站唯一不读 X-Flowork-Actor 的动作，只读 body.user，
  漏传时错误消息里的用户名是空的（FINDINGS #12）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flowork.api import FlowBuilder, ProcessEngine
from flowork.contrib.rest.app import create_app
from flowork.definitions.definition import dump_definition


@pytest.fixture()
def env(tmp_path: Path) -> tuple[TestClient, ProcessEngine]:
    app: FastAPI = create_app(db_file=tmp_path / "maintenance.db")
    with TestClient(app) as client:
        yield client, app.state.engine


def _spec(code: str) -> dict[str, Any]:
    definition = (
        FlowBuilder(code)
        .start()
        .user_task("a", assignee="'u1'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    return dump_definition(definition)


def _node_of(spec: dict[str, Any], code: str) -> dict[str, Any]:
    return next(node for node in spec["nodes"] if node["code"] == code)


def _deploy(client: TestClient, spec: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/v2/definitions/deploy", json={"spec": spec})
    assert response.status_code == 200, response.text
    return response.json()


def _start(client: TestClient, code: str) -> str:
    response = client.post("/v2/instances", json={"code": code, "start_user": "u1"})
    assert response.status_code == 200, response.text
    return str(response.json()["instance_id"])


def _suspend_with_incident(env: tuple[TestClient, ProcessEngine]) -> tuple[str, str]:
    """起一个「service 节点 handler 必炸」的实例：办结前驱 → 500 + 故障单。"""
    client, engine = env

    def explode(ctx: Any, params: Any) -> None:
        raise RuntimeError("外部接口炸了")

    engine.register_handler("explode", explode)
    definition = (
        FlowBuilder("inc")
        .start()
        .user_task("a", assignee="'u1'")
        .service_task("boom", action="explode")
        .end()
        .connect("start", "a")
        .connect("a", "boom")
        .connect("boom", "end")
        .build()
    )
    _deploy(client, dump_definition(definition))
    instance_id = _start(client, "inc")
    task = client.post("/v2/tasks/search", json={"filter": {"instance_id": instance_id}}).json()[
        "items"
    ][0]
    failed = client.post(f"/v2/tasks/{task['id']}/complete", json={"actor": "u1"})
    assert failed.status_code == 500  # 技术故障＝500（错误二分契约，非本批改动）
    incidents = client.post(
        "/v2/incidents/search", json={"filter": {"instance_id": instance_id}}
    ).json()["items"]
    return instance_id, str(incidents[0]["id"])


# —— 故障单处置端点（FINDINGS #7） ——


def test_incident_resolve_endpoint(env: tuple[TestClient, ProcessEngine]) -> None:
    client, engine = env
    instance_id, incident_id = _suspend_with_incident(env)
    response = client.post(
        f"/v2/incidents/{incident_id}/resolve",
        json={"action": "cancel"},
        headers={"X-Flowork-Actor": "ops_admin"},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "incident_id": incident_id,
        "action": "cancel",
        "resolved": True,
    }
    assert engine.runtime.get_instance(instance_id).state == "cancelled"
    row = client.post("/v2/incidents/search", json={"filter": {"instance_id": instance_id}}).json()[
        "items"
    ][0]
    assert (row["state"], row["resolution"]) == ("resolved", "cancel")
    resolved = [
        event
        for event in engine.history.events(instance_id)
        if event.event_name == "incident_resolved"
    ]
    assert resolved[-1].payload["actor"] == "ops_admin"  # 身份头归因


def test_incident_resolve_rejects_unknown_action(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    _, incident_id = _suspend_with_incident(env)
    response = client.post(f"/v2/incidents/{incident_id}/resolve", json={"action": "explode"})
    assert response.status_code == 422
    payload = response.json()["error"]
    assert payload["code"] == "RestRequestError"
    assert "resume" in payload["message"]


def test_incident_resolve_missing_incident_404(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    response = client.post("/v2/incidents/nope/resolve", json={"action": "resume"})
    assert response.status_code == 404


# —— 只校验不发布 + deploy 响应告警（FINDINGS #15） ——


def _warning_spec(code: str) -> dict[str, Any]:
    spec = _spec(code)
    _node_of(spec, "a")["assinee"] = "'u1'"  # 字段拼错：node.field.unknown WARNING
    return spec


def test_validate_endpoint_returns_issues_without_publishing(
    env: tuple[TestClient, ProcessEngine],
) -> None:
    client, _ = env
    response = client.post("/v2/definitions/validate", json={"spec": _warning_spec("val_warn")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    issue = next(entry for entry in body["issues"] if entry["rule"] == "node.field.unknown")
    assert issue["level"] == "warning" and issue["node"] == "a"
    listed = client.post(
        "/v2/definitions/search", json={"filter": {"code_prefix": "val_warn"}}
    ).json()["items"]
    assert listed == []  # 只校验不发布


def test_validate_endpoint_ok_false_on_design_error(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    spec = _spec("val_err")
    _node_of(spec, "a")["assignee"] = "u1"  # 裸名＝未声明变量引用：ERROR
    response = client.post("/v2/definitions/validate", json={"spec": spec})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert any(entry["level"] == "error" for entry in body["issues"])


def test_validate_endpoint_includes_deploy_checks(env: tuple[TestClient, ProcessEngine]) -> None:
    """与 deploy 同口径：L3（未注册 handler）也在预演里，不必真发布才看见。"""
    client, _ = env
    definition = (
        FlowBuilder("val_dep")
        .start()
        .service_task("sync", action="not_registered")
        .end()
        .connect("start", "sync")
        .connect("sync", "end")
        .build()
    )
    response = client.post("/v2/definitions/validate", json={"spec": dump_definition(definition)})
    assert response.status_code == 200
    body = response.json()
    assert any(entry["rule"] == "service_task.handler_unknown" for entry in body["issues"])


def test_validate_endpoint_requires_object_spec(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    response = client.post("/v2/definitions/validate", json={"spec": "nope"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RestRequestError"


def test_deploy_response_carries_warnings(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    body = _deploy(client, _warning_spec("dep_warn"))
    assert any(warning["rule"] == "node.field.unknown" for warning in body["warnings"])
    clean = _deploy(client, _spec("dep_clean"))
    assert clean["warnings"] == []


# —— claim/unclaim 走身份头（FINDINGS #12） ——


def _candidate_flow(code: str):
    return (
        FlowBuilder(code)
        .start()
        .user_task("review", candidate_users=["'u_bob'"])
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )


def _pool_task(client: TestClient, code: str) -> str:
    _deploy(client, dump_definition(_candidate_flow(code)))
    _start(client, code)
    rows = client.post("/v2/tasks/search", json={"filter": {"assignee": ""}}).json()["items"]
    return str(rows[0]["id"])


def test_claim_reads_actor_header(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    task_id = _pool_task(client, "claim_hdr")
    claimed = client.post(
        f"/v2/tasks/{task_id}/claim", json={}, headers={"X-Flowork-Actor": "u_bob"}
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["assignee"] == "u_bob"
    released = client.post(
        f"/v2/tasks/{task_id}/unclaim", json={}, headers={"X-Flowork-Actor": "u_bob"}
    )
    assert released.status_code == 200, released.text
    assert released.json()["assignee"] == ""


def test_claim_without_actor_is_422(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    task_id = _pool_task(client, "claim_none")
    response = client.post(f"/v2/tasks/{task_id}/claim", json={})
    assert response.status_code == 422
    payload = response.json()["error"]
    assert payload["code"] == "RestRequestError"
    assert "X-Flowork-Actor" in payload["message"]
    assert "body.user" in payload["message"]
