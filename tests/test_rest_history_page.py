"""REST 已办查询翻页不再硬顶 200（全仓 review 2026-12-28 B13）。

修前 `/v2/tasks/history/search` 调 `task_history` 不传 limit（内核默认 200），
且 `page` 参数取了不用——第二页返回第一页。修后本层取 offset+limit+1 再切片。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from procedo.api import FlowBuilder, ProcessEngine
from procedo.contrib.rest.app import create_app
from procedo.definitions.definition import dump_definition


@pytest.fixture()
def env(tmp_path: Path) -> tuple[TestClient, ProcessEngine]:
    app: FastAPI = create_app(db_file=tmp_path / "history.db")
    with TestClient(app) as client:
        yield client, app.state.engine


def test_history_search_pages(env: tuple[TestClient, ProcessEngine]) -> None:
    client, _ = env
    spec = dump_definition(
        FlowBuilder("hist_page")
        .start()
        .user_task("a", assignee="'u1'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    assert client.post("/v2/definitions/deploy", json={"spec": spec}).status_code == 200
    for comment in ("c1", "c2", "c3"):
        instance_id = client.post(
            "/v2/instances", json={"code": "hist_page", "start_user": "u1"}
        ).json()["instance_id"]
        task = client.post(
            "/v2/tasks/search", json={"filter": {"instance_id": instance_id}}
        ).json()["items"][0]
        assert (
            client.post(
                f"/v2/tasks/{task['id']}/complete", json={"actor": "u1", "comment": comment}
            ).status_code
            == 200
        )

    page1 = client.post(
        "/v2/tasks/history/search", json={"filter": {"assignee": "u1"}, "page": {"limit": 2}}
    ).json()
    assert [row["comment"] for row in page1["items"]] == ["c3", "c2"]
    cursor = page1["next_cursor"]
    assert cursor is not None
    page2 = client.post(
        "/v2/tasks/history/search",
        json={"filter": {"assignee": "u1"}, "page": {"limit": 2, "after": cursor}},
    ).json()
    assert [row["comment"] for row in page2["items"]] == ["c1"]
    assert page2["next_cursor"] is None
