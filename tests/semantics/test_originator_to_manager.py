"""发起人席位移交上级（UserTaskSpec.originator_to_manager）。

来源：gflow 对拍借鉴清单（docs_research/gflow对拍分析-2026-12-26.md）——
selfApproval=delegateToManager。procedo 已有三种自审处理（auto_pass_
originator/previous/participated），只缺「发起人在名单里时把席位交给其
上级」：CEL 能写但很别扭（条件性原位移交）。语义：

- 原位顶替（名单次序不变，串行会签的下一棒照旧）；
- 上级查无或已在名单＝席位撤销，全空走既有「无参与者兜底」；
- 只动指派名单——候选槽与手动名单（历史定格）不走参与者策略；
- 未配置组织目录＝技术故障，不静默放行成发起人自批；
- 与 auto_pass_originator 设计期互斥（那一席是「跳过」还是「换人」只能选一）。
"""

from __future__ import annotations

import pytest

from procedo.api import EngineConfig, FlowBuilder, ProcessEngine
from procedo.definitions.validator import InvalidDefinition, IssueLevel, validate_definition
from procedo.engine.pipeline.kernel import EngineExecutionError, NoParticipantError
from procedo.participants.org_directory import OrgDirectory

ORG_DATA = {
    "users": {
        "u_e": {"manager": "u_m", "department": "d_eng"},
        "u_e2": {"manager": "u_m2", "department": "d_eng"},
        "u_m": {"manager": "u_ceo", "department": "d_eng"},
        "u_m2": {"manager": "u_ceo", "department": "d_eng"},
        "u_lonely": {"department": "d_eng"},  # 没有上级
        "u_ceo": {"department": "d_all"},
    },
    "admins": ["u_ceo"],
    "delegations": [{"from": "u_m2", "to": "u_dave", "until": "2099-12-31"}],
}


def _engine() -> ProcessEngine:
    return ProcessEngine(EngineConfig(org=OrgDirectory.from_dict(ORG_DATA)))


def _flow(code: str, start_user: str, **task: object):
    return (
        FlowBuilder(code)
        .start()
        .user_task("sign", assignees=["initiator", "'u_other'"], originator_to_manager=True, **task)
        .end()
        .flow("start", "sign")
        .flow("sign", "end")
        .build()
    )


def _assignees(engine: ProcessEngine, instance_id: str) -> list[str]:
    return sorted(t.assignee for t in engine.task.list_tasks(instance_id=instance_id))


def _rules(engine: ProcessEngine, definition: object, *, org_configured: bool) -> set:
    issues = validate_definition(
        definition, engine.config.node_registry, org_configured=org_configured
    )
    return {(issue.rule, issue.level) for issue in issues}


# ---------- 运行期 ----------


def test_seat_handed_to_manager_in_parallel_countersign():
    engine = _engine()
    engine.repository.deploy(_flow("seat_parallel", "u_e", multi_instance={"mode": "parallel"}))
    instance_id = engine.runtime.start_process("seat_parallel", start_user="u_e")
    assert _assignees(engine, instance_id) == ["u_m", "u_other"]  # 发起人的席位由上级顶替


def test_seat_keeps_its_turn_in_sequential_countersign():
    engine = _engine()
    engine.repository.deploy(_flow("seat_sequential", "u_e", multi_instance={"mode": "sequential"}))
    instance_id = engine.runtime.start_process("seat_sequential", start_user="u_e")
    first = engine.task.list_tasks(instance_id=instance_id)
    assert [t.assignee for t in first] == ["u_m"]  # 发起人排第一棒→上级原位顶替
    engine.task.complete(first[0].id, actor="u_m")
    assert [t.assignee for t in engine.task.list_tasks(instance_id=instance_id)] == ["u_other"]


def test_manager_already_on_list_gets_no_second_seat():
    engine = _engine()
    flow = (
        FlowBuilder("seat_dup")
        .start()
        .user_task(
            "sign",
            assignees=["initiator", "'u_m'"],
            multi_instance={"mode": "parallel"},
            originator_to_manager=True,
        )
        .end()
        .flow("start", "sign")
        .flow("sign", "end")
        .build()
    )
    engine.repository.deploy(flow)
    instance_id = engine.runtime.start_process("seat_dup", start_user="u_e")
    assert _assignees(engine, instance_id) == ["u_m"]  # 一人一席


def _alone_flow(code: str, **task: object):
    """名单里只有发起人自己——席位撤销后即无人。"""
    return (
        FlowBuilder(code)
        .start()
        .user_task("sign", assignee="initiator", originator_to_manager=True, **task)
        .end()
        .flow("start", "sign")
        .flow("sign", "end")
        .build()
    )


def test_manager_missing_drops_seat_and_falls_back():
    engine = _engine()
    # u_lonely 没有上级，名单里只有发起人自己：席位撤销后无人→首节点整笔回滚
    engine.repository.deploy(_alone_flow("seat_empty_raise"))
    with pytest.raises(NoParticipantError):
        engine.runtime.start_process("seat_empty_raise", start_user="u_lonely")

    admins_engine = _engine()
    admins_engine.repository.deploy(
        _alone_flow("seat_empty_admins", no_participant_policy="to_admins")
    )
    instance_id = admins_engine.runtime.start_process("seat_empty_admins", start_user="u_lonely")
    assert _assignees(admins_engine, instance_id) == ["u_ceo"]  # 既有兜底接管


def test_originator_absent_leaves_list_untouched():
    engine = _engine()
    flow = (
        FlowBuilder("seat_absent")
        .start()
        .user_task(
            "sign",
            assignees=["'u_other'", "'u_third'"],
            multi_instance={"mode": "parallel"},
            originator_to_manager=True,
        )
        .end()
        .flow("start", "sign")
        .flow("sign", "end")
        .build()
    )
    engine.repository.deploy(flow)
    instance_id = engine.runtime.start_process("seat_absent", start_user="u_e")
    # 发起人 u_e 不在名单里 → 无席位可移交，名单原样
    assert _assignees(engine, instance_id) == ["u_other", "u_third"]


def test_delegation_applies_to_whoever_holds_the_seat():
    """u_e2 的上级 u_m2 休假委托给 u_dave：席位交给上级后，再按目录委托替换。"""
    engine = _engine()
    engine.repository.deploy(_flow("seat_delegated", "u_e2", multi_instance={"mode": "parallel"}))
    instance_id = engine.runtime.start_process("seat_delegated", start_user="u_e2")
    assert _assignees(engine, instance_id) == ["u_dave", "u_other"]  # 席位最终落在受托人


def test_candidate_slot_is_not_touched():
    engine = _engine()
    flow = (
        FlowBuilder("seat_candidate")
        .start()
        .user_task("pool", candidate_users=["initiator"], originator_to_manager=True)
        .end()
        .flow("start", "pool")
        .flow("pool", "end")
        .build()
    )
    engine.repository.deploy(flow)
    instance_id = engine.runtime.start_process("seat_candidate", start_user="u_e")
    claimable = engine.task.list_tasks(instance_id=instance_id, candidate="u_e")
    assert [t.assignee for t in claimable] == [""]  # 发起人仍可认领——策略只管指派名单


def test_without_directory_is_a_technical_fault():
    """未配组织目录取不到上级：不静默放行成发起人自批。"""
    engine = ProcessEngine()
    engine.repository.deploy(_flow("seat_no_org", "u_e", multi_instance={"mode": "parallel"}))
    with pytest.raises(EngineExecutionError, match="originator_to_manager"):
        engine.runtime.start_process("seat_no_org", start_user="u_e")


# ---------- 设计期 ----------


def test_conflicting_originator_policies_rejected_at_design_time():
    engine = _engine()
    flow = _flow("seat_conflict", "u_e", auto_pass_originator=True)
    rules = _rules(engine, flow, org_configured=True)
    assert ("user_task.originator_policy_conflict", IssueLevel.ERROR) in rules
    with pytest.raises(InvalidDefinition, match="originator_policy_conflict"):
        engine.repository.deploy(flow)


def test_policy_without_directory_warns_at_design_time():
    engine = _engine()
    flow = _flow("seat_warn", "u_e", multi_instance={"mode": "parallel"})
    assert ("user_task.originator_to_manager_without_org", IssueLevel.WARNING) in _rules(
        engine, flow, org_configured=False
    )
    assert not any(
        rule == "user_task.originator_to_manager_without_org"
        for rule, _ in _rules(engine, flow, org_configured=True)
    )
