"""待办中心参考实现（examples/todo_center）的契约测试。

六条契约逐条钉住（SKILL「待办中心契约」同源）＋证据页三面＋咨询持有从消费侧验证
（available_actions 咨询软挂起修正，多智能体对打 2026-12-28 发现②的第一消费方）。
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "todo_center" / "todo_center.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("todo_center_example", _EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    module = _load_module()
    with TestClient(module.create_app(str(tmp_path))) as test_client:
        yield test_client


def _submit(client: TestClient, amount: float = 800, applicant: str = "u_zhang") -> str:
    resp = client.post(f"/api/claims?as={applicant}", json={"amount": amount, "reason": "团建"})
    assert resp.status_code == 200, resp.text
    return resp.json()["instance_id"]


def _manager_task(client: TestClient, instance_id: str) -> dict:
    items = client.get("/api/todos?as=u_bob").json()["items"]
    return next(i for i in items if i["instance_id"] == instance_id)


def test_contract1_todos_filtered_by_login_user(client: TestClient):
    """契约1：待办按登录人过滤——张三看不到李四的审批待办。"""
    instance_id = _submit(client)
    mine = client.get("/api/todos?as=u_zhang").json()["items"]
    assert mine == []  # 新单发起人无待办（start 待办只在驳回回来后出现）
    theirs = client.get("/api/todos?as=u_bob").json()["items"]
    assert any(i["instance_id"] == instance_id and i["activity_code"] == "manager" for i in theirs)


def test_contract2_buttons_from_available_actions(client: TestClient):
    """契约2：动作按钮只从服务端 available_actions 渲染（响应原样携带）。"""
    instance_id = _submit(client)
    task = _manager_task(client, instance_id)
    assert "complete" in task["available_actions"]
    assert "reject" in task["available_actions"]


def test_contract3_claim_pool_before_complete(client: TestClient):
    """契约3：候选池任务先认领再办——大额经理批完进财务池，claim 后动作表换血。"""
    instance_id = _submit(client, amount=8800)
    manager = _manager_task(client, instance_id)
    assert (
        client.post(
            f"/api/todos/{manager['task_id']}/complete?as=u_bob", json={"actor": "u_bob"}
        ).status_code
        == 200
    )
    pool = [i for i in client.get("/api/todos?as=u_fin1").json()["items"] if i["claimable"]]
    assert len(pool) == 1 and pool[0]["available_actions"] == ["claim"]
    task_id = pool[0]["task_id"]
    # 未认领直接办 → 引擎候选守卫拒绝（409）
    denied = client.post(f"/api/todos/{task_id}/complete?as=u_fin1", json={"actor": "u_fin1"})
    assert denied.status_code == 409
    # 认领 → 动作表换全量 → 可办
    assert (
        client.post(f"/api/todos/{task_id}/claim?as=u_fin1", json={"actor": "u_fin1"}).status_code
        == 200
    )
    claimed = next(
        i for i in client.get("/api/todos?as=u_fin1").json()["items"] if i["task_id"] == task_id
    )
    assert claimed["available_actions"][0] == "complete"
    assert (
        client.post(
            f"/api/todos/{task_id}/complete?as=u_fin1", json={"actor": "u_fin1"}
        ).status_code
        == 200
    )


def test_contract4_reject_requires_comment(client: TestClient):
    """契约4：驳回理由必填（应用层拦，空理由 422）。"""
    _submit(client)
    task = _manager_task(client, _submit(client))
    resp = client.post(
        f"/api/todos/{task['task_id']}/reject?as=u_bob", json={"actor": "u_bob", "comment": "  "}
    )
    assert resp.status_code == 422


def test_pool_excludes_tasks_claimed_by_others(client: TestClient):
    """候选池只列「仍在池内」的任务：他人已认领的不进我的待办，本人也不重复。"""
    instance_id = _submit(client, amount=8800)
    manager = _manager_task(client, instance_id)
    client.post(f"/api/todos/{manager['task_id']}/complete?as=u_bob", json={"actor": "u_bob"})
    pool = [i for i in client.get("/api/todos?as=u_fin1").json()["items"] if i["claimable"]]
    task_id = pool[0]["task_id"]
    assert (
        client.post(f"/api/todos/{task_id}/claim?as=u_fin1", json={"actor": "u_fin1"}).status_code
        == 200
    )
    # 他人已认领：u_fin2 的池里不应出现
    fin2 = client.get("/api/todos?as=u_fin2").json()["items"]
    assert all(item["task_id"] != task_id for item in fin2)
    # 本人自己的待办只出现一条（assigned + pool 不重复）
    fin1 = client.get("/api/todos?as=u_fin1").json()["items"]
    assert [item["task_id"] for item in fin1].count(task_id) == 1


def test_contract5_actor_from_login_not_body(client: TestClient):
    """契约5：actor 取自登录态——body.actor 不能冒充他人办理。"""
    instance_id = _submit(client)
    task = _manager_task(client, instance_id)
    resp = client.post(
        f"/api/todos/{task['task_id']}/complete?as=u_zhang",
        json={"actor": "u_bob"},
    )
    assert resp.status_code == 403
    # 任务仍在 u_bob 名下（没有被 body.actor 冒充办掉）
    assert any(
        i["task_id"] == task["task_id"] for i in client.get("/api/todos?as=u_bob").json()["items"]
    )


def test_contract6_mismatched_actor_forbidden(client: TestClient):
    """契约6：办事的人≠被指派的人 → 403（引擎不拦，应用必须拦）。"""
    _submit(client)
    task = _manager_task(client, _submit(client))
    resp = client.post(
        f"/api/todos/{task['task_id']}/complete?as=u_zhang", json={"actor": "u_zhang"}
    )
    assert resp.status_code == 403


def test_evidence_three_faces(client: TestClient):
    """证据页：已办 + 路由（条件边求值）+ 事件三面，即「流程真跑通」的证据。"""
    instance_id = _submit(client)
    task = _manager_task(client, instance_id)
    client.post(
        f"/api/todos/{task['task_id']}/complete?as=u_bob",
        json={"actor": "u_bob", "comment": "同意"},
    )
    data = client.get(f"/api/evidence/{instance_id}").json()
    assert data["state"] == "completed"
    assert (
        data["task_history"][0]["node"],
        data["task_history"][0]["assignee"],
        data["task_history"][0]["outcome"],
    ) == ("manager", "u_bob", "agree")
    conditional = [e for d in data["route_decisions"] for e in d["edges"]]
    assert any(e["flow"] == "route->finance" and e["result"] == "false" for e in conditional)
    assert len(data["events"]) >= 3


def test_consult_hold_shows_empty_actions(client: TestClient):
    """咨询持有从消费侧验证：持有中主任务动作表为空（UI 显示「等咨询意见」）。"""
    instance_id = _submit(client)
    task = _manager_task(client, instance_id)
    assert (
        client.post(
            f"/api/todos/{task['task_id']}/consult?as=u_bob",
            json={"actor": "u_bob", "users": ["u_ceo"]},
        ).status_code
        == 200
    )
    held = _manager_task(client, instance_id)
    assert held["available_actions"] == []
    # 意见交回后动作恢复
    opinion = next(
        i for i in client.get("/api/todos?as=u_ceo").json()["items"] if i["task_type"] == "consult"
    )
    client.post(
        f"/api/todos/{opinion['task_id']}/complete_consult?as=u_ceo",
        json={"actor": "u_ceo", "opinion": "agree"},
    )
    freed = _manager_task(client, instance_id)
    assert "complete" in freed["available_actions"]


def test_version_stamp_matches_package() -> None:
    """版本戳守卫：scaffold 靠文件首行判断参考实现是否随包更新（批 1）。"""
    import procedo

    first_line = _EXAMPLE.read_text(encoding="utf-8").splitlines()[0]
    assert first_line == f"# procedo-reference: todo_center@{procedo.__version__}"


def test_done_and_withdraw_face(client: TestClient):
    """已办 + 撤回面（拍板⑦）：行级可撤标记、仅本人可撤、一票一撤、源节点重建。

    用大额单（8800）：经理批完进财务候选池、实例仍在运行——撤回拒终态实例。
    """
    instance_id = _submit(client, amount=8800)
    task = _manager_task(client, instance_id)
    client.post(f"/api/todos/{task['task_id']}/complete?as=u_bob", json={"comment": "同意"})
    done = client.get("/api/done?as=u_bob").json()
    assert done["withdraw_enabled"] is True
    assert done["items"][0]["outcome"] == "agree"
    assert done["items"][0]["withdrawable"] is True

    # 他人撤回 → 引擎拒（409，仅本人 approval+agree 可撤）
    other = client.post(f"/api/done/{task['task_id']}/withdraw?as=u_zhang", json={})
    assert other.status_code == 409

    ok = client.post(f"/api/done/{task['task_id']}/withdraw?as=u_bob", json={"comment": "改主意"})
    assert ok.status_code == 200
    rows = client.get("/api/done?as=u_bob").json()["items"]
    assert {row["outcome"] for row in rows} == {"agree", "withdrawn"}  # 追加行，不改原票
    assert all(row["withdrawable"] is False for row in rows)  # 一票一撤
    # 源节点重建：撤回人重新拿到待办
    assert any(
        i["activity_code"] == "manager" for i in client.get("/api/todos?as=u_bob").json()["items"]
    )


def test_withdraw_disabled_hides_endpoint(tmp_path: Path):
    """allow_withdraw=False：撤回端点不注册，页面也不出按钮（withdraw_enabled=false）。"""
    module = _load_module()
    with TestClient(module.create_app(str(tmp_path), allow_withdraw=False)) as client:
        instance_id = _submit(client)
        task = _manager_task(client, instance_id)
        client.post(f"/api/todos/{task['task_id']}/complete?as=u_bob", json={"comment": "同意"})
        done = client.get("/api/done?as=u_bob").json()
        assert done["withdraw_enabled"] is False
        assert (
            client.post(f"/api/done/{task['task_id']}/withdraw?as=u_bob", json={}).status_code
            == 404
        )


def test_error_body_is_unified(client: TestClient):
    """宿主自拦与引擎拒绝走同一个错误体（前端只认一种形状）。"""
    instance_id = _submit(client)
    task = _manager_task(client, instance_id)
    forbidden = client.post(f"/api/todos/{task['task_id']}/complete?as=u_zhang", json={})
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "host.403"

    unknown = client.post(f"/api/todos/{task['task_id']}/approve?as=u_bob", json={})
    assert unknown.status_code == 422  # 未知动作 4xx（与 REST 口径一致），不落 500

    missing = client.post("/api/todos/no_such_task/complete?as=u_bob", json={})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "host.404"

    big = _submit(client, amount=8800)
    manager = _manager_task(client, big)
    client.post(f"/api/todos/{manager['task_id']}/complete?as=u_bob", json={})
    pool = next(i for i in client.get("/api/todos?as=u_fin1").json()["items"] if i["claimable"])
    denied = client.post(f"/api/todos/{pool['task_id']}/complete?as=u_fin1", json={})
    assert denied.status_code == 409  # 引擎候选守卫：先认领
    assert denied.json()["error"]["code"] != "host.409"  # 引擎错误类名，非宿主自拦
