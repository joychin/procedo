"""hostkit（无头宿主助手）契约测试。

钉住：动作规格与动作词表同源、hidden_actions 校验、越权判据三分支、待办/已办
组合与撤回可否、证据三面、错误映射与 REST /v2 同源、卡片回执四态。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from procedo.api import (
    KNOWN_TASK_ACTIONS,
    EngineConfig,
    NotFoundError,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    TaskInfo,
    TaskNotAvailableError,
    create_registry,
    dispatch_task_action,
    load_definition,
)
from procedo.contrib import cel_vocabulary, hostkit

ORG: dict[str, object] = {
    "users": {
        "u_zhang": {"manager": "u_bob", "department": "d_eng", "roles": ["employee"]},
        "u_bob": {"manager": "u_ceo", "department": "d_eng", "roles": ["manager"]},
        "u_fin1": {"manager": "u_ceo", "department": "d_fin", "roles": ["finance"]},
        "u_fin2": {"manager": "u_ceo", "department": "d_fin", "roles": ["finance"]},
        "u_ceo": {"department": "d_all", "roles": ["ceo"]},
    },
    "departments": {
        "d_eng": {"head": "u_bob", "parent": "d_all"},
        "d_fin": {"head": "u_ceo", "parent": "d_all"},
        "d_all": {"head": "u_ceo"},
    },
    "admins": ["u_ceo"],
}

FLOW: dict[str, object] = {
    "code": "hk",
    "name": "hostkit 测试流",
    "variables": [{"name": "amount", "type": "number", "label": "金额"}],
    "input": {"type": "object", "properties": {"amount": {"type": "number"}}},
    "nodes": [
        {"code": "start", "name": "开始", "kind": "start"},
        {
            "code": "review",
            "name": "复核",
            "kind": "user_task",
            "assignee": "manager_of(initiator)",
            "reject_target": "start",
        },
        {"code": "notify", "name": "知会", "kind": "cc_task", "recipients": ["initiator"]},
        {
            "code": "pool",
            "name": "候选池",
            "kind": "user_task",
            "candidate_groups": ["'role:finance'"],
        },
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "review"},
        {"source": "review", "target": "notify"},
        {"source": "notify", "target": "pool"},
        {"source": "pool", "target": "end"},
    ],
}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[ProcessEngine]:
    org = StaticOrgDirectory.from_dict(ORG)
    eng = ProcessEngine(
        EngineConfig(
            db_file=str(tmp_path / "hostkit.db"),
            org=org,
            expression_functions=cel_vocabulary(org),
        )
    )
    eng.repository.deploy(load_definition(json.dumps(FLOW), create_registry()))
    yield eng


def _start(engine: ProcessEngine) -> str:
    return engine.runtime.start_process("hk", start_user="u_zhang", variables={"amount": 100})


def _task(assignee: str) -> TaskInfo:
    return TaskInfo(
        id="t1",
        instance_id="i1",
        token_id="k1",
        activity_code="review",
        name="复核",
        assignee=assignee,
    )


# ── 动作规格 ────────────────────────────────────────────────────────────────


def test_action_specs_cover_every_known_action() -> None:
    """守卫：动作表新增动作而无标签/入参规格即红灯。"""
    assert set(hostkit.ACTION_SPECS) == set(KNOWN_TASK_ACTIONS)


def test_describe_actions_labels_and_separates_requires_from_policy() -> None:
    specs = hostkit.describe_actions(["complete", "reject"], hidden=["reject"])
    assert [spec.action for spec in specs] == ["complete"]
    assert specs[0].label == "同意"
    assert hostkit.ACTION_SPECS["reject"].policy == ["comment"]  # 宿主策略必填
    assert hostkit.ACTION_SPECS["transfer"].requires == ["to"]  # 引擎必填


def test_describe_actions_keeps_empty_set() -> None:
    """空集如实为空（实例冻结态 / 咨询持有中）。"""
    assert hostkit.describe_actions([]) == []


def test_hidden_must_be_subset_of_known_actions() -> None:
    with pytest.raises(ProcedoError):
        hostkit.describe_actions(["complete"], hidden=["approve"])


def test_describe_actions_rejects_unknown_action() -> None:
    with pytest.raises(ProcedoError):
        hostkit.describe_actions(["approve"])


# ── 越权判据 ────────────────────────────────────────────────────────────────


def test_may_act_forbids_other_assignee() -> None:
    decision = hostkit.may_act(_task("u_bob"), "u_zhang", "complete")
    assert decision.allowed is False
    assert decision.status == 403


def test_may_act_allows_owner_and_claim() -> None:
    assert hostkit.may_act(_task("u_bob"), "u_bob", "complete").allowed is True
    assert hostkit.may_act(_task("u_bob"), "u_zhang", "claim").allowed is True  # 池内归属归引擎


def test_may_act_passes_unclaimed_to_engine() -> None:
    """未认领的非 claim 动作放行——由引擎答 409「先认领」，不是 403。"""
    assert hostkit.may_act(_task(""), "u_fin1", "complete").allowed is True


def test_same_person_accepts_user_prefix() -> None:
    assert hostkit.same_person("user:u_bob", "u_bob") is True
    assert hostkit.same_person("u_bob", "u_zhang") is False


# ── 待办 / 已办 / 撤回 ──────────────────────────────────────────────────────


def test_todo_list_is_assigned_union_claimable(engine: ProcessEngine) -> None:
    _start(engine)
    assert hostkit.todo_list(engine, "u_zhang") == []
    mine = hostkit.todo_list(engine, "u_bob")
    assert [item.activity_code for item in mine] == ["review"]
    assert mine[0].claimable is False
    assert "complete" in mine[0].available_actions
    # 列表行直接携带实例侧事实（单号/发起人/实例状态），前端不再逐条查实例
    assert mine[0].start_user == "u_zhang"
    assert mine[0].instance_state == "running"
    assert mine[0].created_at is not None

    dispatch_task_action(
        engine, mine[0].task_id, "complete", actor="u_bob", step={"comment": "同意"}
    )
    assert hostkit.todo_list(engine, "u_bob") == []
    pool = hostkit.todo_list(engine, "u_fin1")
    assert [item.activity_code for item in pool] == ["pool"]
    assert pool[0].claimable is True
    assert pool[0].available_actions == ["claim"]
    # 他人已认领后不再进我的池（本例未认领，故仍在）
    assert len(hostkit.todo_list(engine, "u_fin2")) == 1


def test_done_list_marks_withdrawable_then_flips_after_withdraw(engine: ProcessEngine) -> None:
    _start(engine)
    review = hostkit.todo_list(engine, "u_bob")[0]
    dispatch_task_action(
        engine, review.task_id, "complete", actor="u_bob", step={"comment": "同意"}
    )
    done = hostkit.done_list(engine, "u_bob")
    assert [row.outcome for row in done] == ["agree"]
    assert done[0].withdrawable is True
    assert done[0].acted_by == "u_bob"

    engine.task.withdraw(review.task_id, "u_bob", "改主意")
    rows = hostkit.done_list(engine, "u_bob")
    assert {row.outcome for row in rows} == {"agree", "withdrawn"}  # 追加行，不改原票
    assert all(row.withdrawable is False for row in rows)  # 一票一撤
    # 源节点重建：撤回人重新拿到待办
    assert [item.activity_code for item in hostkit.todo_list(engine, "u_bob")] == ["review"]


def test_done_list_marks_reject_not_withdrawable(engine: ProcessEngine) -> None:
    _start(engine)
    review = hostkit.todo_list(engine, "u_bob")[0]
    dispatch_task_action(engine, review.task_id, "reject", actor="u_bob", step={"comment": "重来"})
    rows = hostkit.done_list(engine, "u_bob")
    assert rows[0].outcome == "reject"
    assert rows[0].withdrawable is False


def test_withdraw_rejects_other_actor_and_second_attempt(engine: ProcessEngine) -> None:
    _start(engine)
    review = hostkit.todo_list(engine, "u_bob")[0]
    dispatch_task_action(
        engine, review.task_id, "complete", actor="u_bob", step={"comment": "同意"}
    )
    with pytest.raises(TaskNotAvailableError):
        engine.task.withdraw(review.task_id, "u_zhang")
    engine.task.withdraw(review.task_id, "u_bob")
    with pytest.raises(TaskNotAvailableError):
        engine.task.withdraw(review.task_id, "u_bob")


# ── 证据三面 / 错误映射 / 卡片回执 ──────────────────────────────────────────


def test_cc_list_marks_read_and_carries_instance_facts(engine: ProcessEngine) -> None:
    """传阅面：收件人视角、未读事实、已读标记；他人看不到（且不能标记）。"""
    _start(engine)
    review = hostkit.todo_list(engine, "u_bob")[0]
    dispatch_task_action(
        engine, review.task_id, "complete", actor="u_bob", step={"comment": "同意"}
    )
    items = hostkit.cc_list(engine, "u_zhang")
    assert [item.activity_code for item in items] == ["notify"]
    assert items[0].is_read is False
    assert items[0].start_user == "u_zhang"
    assert hostkit.cc_list(engine, "u_bob") == []

    engine.task.mark_cc_read(items[0].cc_id, "u_zhang")
    assert hostkit.cc_list(engine, "u_zhang")[0].is_read is True
    with pytest.raises(TaskNotAvailableError):
        engine.task.mark_cc_read(items[0].cc_id, "u_bob")


def test_evidence_three_faces(engine: ProcessEngine) -> None:
    instance_id = _start(engine)
    review = hostkit.todo_list(engine, "u_bob")[0]
    dispatch_task_action(
        engine, review.task_id, "complete", actor="u_bob", step={"comment": "同意"}
    )
    view = hostkit.evidence(engine, instance_id)
    assert view.state == "running"
    assert view.task_history[0].node == "review"
    assert view.task_history[0].acted_by == "u_bob"
    assert view.task_history[0].task_type == "approval"  # 表决行判定维度
    assert view.route_decisions
    # 审计表「时刻 / 来源节点」列有真值（不是前端编的）
    assert view.route_decisions[0].at
    assert view.route_decisions[0].source == "start"
    assert view.route_decisions[0].mode
    assert view.events


def test_evidence_unknown_instance_raises_not_found(engine: ProcessEngine) -> None:
    with pytest.raises(NotFoundError):
        hostkit.evidence(engine, "no_such_instance")


def test_error_mapping_is_shared_with_rest() -> None:
    from procedo.contrib._http_errors import status_of

    error = TaskNotAvailableError("先认领")
    assert hostkit.http_status_for(error) == status_of(error) == 409
    assert hostkit.problem_body(error)["error"]["code"] == "TaskNotAvailableError"
