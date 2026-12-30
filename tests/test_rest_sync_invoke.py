"""REST /v2 同步调用 + 结果查询（2026-12-30，同步调用 + 流程响应契约批）。

`POST /v2/instances` 缺省形状不变（{instance_id}）；body.sync=true：终态 200 带结果
信封、仍在跑 202（result=null）、invocation=async 的定义 422。
`GET /v2/instances/{id}/result` 结果查询（不存在 404）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from procedo.api import FlowBuilder, FlowResponse, ProcessEngine, ProcessVariable
from procedo.contrib.rest.app import create_app
from procedo.definitions.definition import dump_definition


@pytest.fixture()
def env(tmp_path: Path) -> tuple[TestClient, ProcessEngine]:
    app: FastAPI = create_app(db_file=tmp_path / "sync.db")
    with TestClient(app) as client:
        yield client, app.state.engine


def _calc_spec() -> dict[str, Any]:
    return dump_definition(
        FlowBuilder("rest_calc", "额度判定")
        .start()
        .branch("check")
        .end("ok", response_code="APPROVED")
        .end("no", outcome="failure", response_code="REJECTED", response_message="金额超限")
        .connect("start", "check")
        .flow("check", "ok", condition="amount <= 5000")
        .flow("check", "no", default=True)
        .build(
            variables=[ProcessVariable(name="amount", type="number")],
            invocation="sync",
            response=FlowResponse(mappings={"amount": "amount", "doubled": "amount * 2"}),
        )
    )


def _approval_spec() -> dict[str, Any]:
    return dump_definition(
        FlowBuilder("rest_approval")
        .start()
        .user_task("mgr", assignee="'u_mgr'")
        .end("done", response_code="DONE")
        .connect("start", "mgr")
        .connect("mgr", "done")
        .build(
            variables=[ProcessVariable(name="level", type="string")],
            response=FlowResponse(mappings={"level": "level"}),
        )
    )


def _deploy(client: TestClient, spec: dict[str, Any]) -> None:
    response = client.post("/v2/definitions/deploy", json={"spec": spec})
    assert response.status_code == 200, response.text


def test_sync_start_returns_200_with_result(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    _deploy(client, _calc_spec())
    body = {"code": "rest_calc", "start_user": "u_req", "variables": {"amount": 100}}
    # 缺省形状不变
    plain = client.post("/v2/instances", json=body)
    assert plain.status_code == 200 and set(plain.json()) == {"instance_id"}

    ok = client.post("/v2/instances", json={**body, "sync": True})
    assert ok.status_code == 200, ok.text
    payload = ok.json()
    assert payload["state"] == "completed"
    assert payload["result"]["outcome"] == "success"
    assert payload["result"]["code"] == "APPROVED"
    assert payload["result"]["data"] == {"amount": 100, "doubled": 200}

    rejected = client.post(
        "/v2/instances", json={**body, "variables": {"amount": 9000}, "sync": True}
    )
    assert rejected.status_code == 200
    assert rejected.json()["result"]["outcome"] == "failure"
    assert rejected.json()["result"]["code"] == "REJECTED"

    # 结果查询端点与同步返回同形
    query = client.get(f"/v2/instances/{rejected.json()['instance_id']}/result")
    assert query.status_code == 200 and query.json() == rejected.json()


def test_sync_on_flow_with_human_task_is_202_then_result(
    env: tuple[TestClient, ProcessEngine],
) -> None:
    client, _ = env
    _deploy(client, _approval_spec())
    started = client.post(
        "/v2/instances",
        json={
            "code": "rest_approval",
            "start_user": "u_req",
            "variables": {"level": "L5"},
            "sync": True,
        },
    )
    assert started.status_code == 202, started.text
    assert started.json()["state"] == "running" and started.json()["result"] is None
    instance_id = started.json()["instance_id"]
    assert client.get(f"/v2/instances/{instance_id}/result").json()["result"] is None

    task = client.post("/v2/tasks/search", json={"filter": {"assignee": "u_mgr"}}).json()["items"][
        0
    ]
    client.post(f"/v2/tasks/{task['id']}/complete", json={"actor": "u_mgr"})
    done = client.get(f"/v2/instances/{instance_id}/result").json()
    assert done["state"] == "completed"
    assert done["result"]["code"] == "DONE" and done["result"]["data"] == {"level": "L5"}


def test_sync_on_async_definition_is_422_without_instance(
    env: tuple[TestClient, ProcessEngine],
) -> None:
    client, _ = env
    _deploy(
        client,
        dump_definition(
            FlowBuilder("rest_async")
            .start()
            .end()
            .connect("start", "end")
            .build(invocation="async")
        ),
    )
    response = client.post(
        "/v2/instances", json={"code": "rest_async", "start_user": "u_req", "sync": True}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "InvocationNotSupportedError"
    assert client.post("/v2/instances/search", json={}).json()["items"] == []
    # 异步发起照常
    assert (
        client.post("/v2/instances", json={"code": "rest_async", "start_user": "u_req"}).status_code
        == 200
    )


def test_sync_result_guards_and_idempotent_reuse(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    _deploy(client, _calc_spec())
    assert client.get("/v2/instances/nope/result").status_code == 404
    bad = client.post(
        "/v2/instances", json={"code": "rest_calc", "start_user": "u_req", "sync": "yes"}
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "RestRequestError"

    first = client.post(
        "/v2/instances",
        json={
            "code": "rest_calc",
            "start_user": "u_req",
            "variables": {"amount": 7},
            "sync": True,
            "idempotency_key": "biz-1",
        },
    )
    assert first.status_code == 200
    again = client.post(
        "/v2/instances",
        json={
            "code": "rest_calc",
            "start_user": "u_req",
            "variables": {"amount": 7},
            "sync": True,
            "idempotency_key": "biz-1",
            "reuse": "return_existing",
        },
    )
    assert again.status_code == 200 and again.json() == first.json()
