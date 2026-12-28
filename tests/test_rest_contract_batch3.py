"""REST 契约面收尾（全仓 review 2026-12-28 批 3）。

覆盖：messages/search 翻页、坏输入形状 422（不再裸 500/静默降级）、reject 支持
variables、认领优先级与全站一致、孤儿故障单 skip 409（不再 500）、deploy
target_major 形状守卫。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flowork.api import FlowBuilder, ProcessEngine, ProcessVariable
from flowork.contrib.rest.app import create_app
from flowork.definitions.definition import dump_definition


@pytest.fixture()
def env(tmp_path: Path) -> tuple[TestClient, ProcessEngine]:
    app: FastAPI = create_app(db_file=tmp_path / "contract.db")
    with TestClient(app) as client:
        yield client, app.state.engine


def _spec(code: str) -> dict[str, Any]:
    return dump_definition(
        FlowBuilder(code)
        .start()
        .user_task("a", assignee="'u1'", reject_target="start")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="reject_reason", type="string")])
    )


def _deploy(client: TestClient, code: str) -> None:
    assert client.post("/v2/definitions/deploy", json={"spec": _spec(code)}).status_code == 200


def _start(client: TestClient, code: str) -> str:
    body = client.post("/v2/instances", json={"code": code, "start_user": "u1"})
    assert body.status_code == 200, body.text
    return str(body.json()["instance_id"])


def test_messages_search_pages(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    for i in range(4):
        assert (
            client.post("/v2/messages/publish", json={"name": "m", "payload": {"i": i}}).status_code
            == 200
        )
    page1 = client.post("/v2/messages/search", json={"page": {"limit": 2}}).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"] is not None
    page2 = client.post(
        "/v2/messages/search",
        json={"page": {"limit": 2, "after": page1["next_cursor"]}},
    ).json()
    assert len(page2["items"]) == 2
    assert {row["id"] for row in page1["items"]}.isdisjoint({row["id"] for row in page2["items"]})
    assert page2["next_cursor"] is None


def test_bad_input_shapes_are_422(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    _deploy(client, "shape")
    cases = [
        ("/v2/messages/publish", {"name": ["m"]}),
        ("/v2/messages/publish", {"name": "m", "ttl_seconds": "abc"}),
        ("/v2/messages/publish", {"name": "m", "payload": "abc"}),
        ("/v2/tasks/x/reject", {"target": {}}),
        ("/v2/tasks/x/assist", {"users": "u2"}),
        ("/v2/tasks/x/consult", {"users": [{"a": 1}]}),
        ("/v2/tasks/x/add_countersigner", {"users": []}),
        ("/v2/tasks/x/anticipate", {"outcome": "bogus"}),
        ("/v2/jobs/search", {"filter": {"state": {}}}),
        ("/v2/incidents/search", {"filter": {"instance_id": {}}}),
        ("/v2/events/search", {"filter": {"instance_id": {}}}),
        ("/v2/messages/search", {"filter": {"kind": "Buffer"}}),
        ("/v2/messages/search", {"filter": {"state": "OPEN"}}),
        ("/v2/definitions/deploy", {"spec": _spec("shape"), "target_major": "2"}),
    ]
    for path, body in cases:
        response = client.post(path, json=body)
        assert response.status_code == 422, (path, body, response.status_code, response.text)


def test_claim_actor_priority_matches_site(env: tuple[TestClient, ProcessEngine]) -> None:
    """body.actor > X-Flowork-Actor 头 > body.user——与其它动作同一优先级。"""
    client, _ = env
    definition = (
        FlowBuilder("claim_prio")
        .start()
        .user_task("review", candidate_users=["'u_bob'"])
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )
    assert (
        client.post(
            "/v2/definitions/deploy", json={"spec": dump_definition(definition)}
        ).status_code
        == 200
    )
    client.post("/v2/instances", json={"code": "claim_prio", "start_user": "u1"})
    task_id = client.post("/v2/tasks/search", json={"filter": {"assignee": ""}}).json()["items"][0][
        "id"
    ]
    claimed = client.post(
        f"/v2/tasks/{task_id}/claim",
        json={"actor": "u_bob"},
        headers={"X-Flowork-Actor": "u_alice"},
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["assignee"] == "u_bob"


def test_reject_accepts_variables(env: tuple[TestClient, ProcessEngine]) -> None:
    client, engine = env
    _deploy(client, "reject_vars")
    instance_id = _start(client, "reject_vars")
    task = client.post("/v2/tasks/search", json={"filter": {"instance_id": instance_id}}).json()[
        "items"
    ][0]
    rejected = client.post(
        f"/v2/tasks/{task['id']}/reject",
        json={"actor": "u1", "comment": "缺发票", "variables": {"reject_reason": "缺发票"}},
    )
    assert rejected.status_code == 200, rejected.text
    assert engine.runtime.variables_of(instance_id)["reject_reason"] == "缺发票"


def test_orphan_incident_skip_is_409_not_500(env: tuple[TestClient, ProcessEngine]) -> None:
    client, engine = env

    def explode(ctx: Any, params: Any) -> None:
        raise RuntimeError("炸")

    engine.register_handler("explode", explode)
    definition = (
        FlowBuilder("orphan_inc")
        .start()
        .service_task("boom", action="explode")
        .end()
        .connect("start", "boom")
        .connect("boom", "end")
        .build()
    )
    assert (
        client.post(
            "/v2/definitions/deploy", json={"spec": dump_definition(definition)}
        ).status_code
        == 200
    )
    failed = client.post("/v2/instances", json={"code": "orphan_inc", "start_user": "u1"})
    assert failed.status_code == 500  # 首节点失败：命令回滚，故障单孤儿
    incident = client.post("/v2/incidents/search", json={}).json()["items"][0]
    skipped = client.post(
        f"/v2/incidents/{incident['id']}/resolve", json={"action": "skip", "actor": "ops"}
    )
    assert skipped.status_code == 409, skipped.text
    assert "resume" in skipped.json()["error"]["message"]
