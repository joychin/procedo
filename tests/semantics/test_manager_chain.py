"""多级上级取人词汇（gflow 对拍借鉴：manager_chain / manager_at）。

来源：docs_research/gflow对拍分析-2026-12-26.md 借鉴清单。procedo 的
manager_of 只有单跳、CEL 无法递归，「请假三天以上须二级领导审批」这类
最高频取人规则此前表达不了。两函数沿目录 manager_of 逐级上溯：

- manager_chain(user, n) → users：n>0 取到第 n 级；n<0 直到顶层；
- manager_at(user, n) → one_user：只取第 n 级；链不够长返回 null（查无传播）。

防环、跳过自指；起点须是人（组前缀报错——设计期人员位组引用检查同拦）；
层数非法＝技术故障（挂起+故障单），不静默返回空。
"""

from __future__ import annotations

import pytest

from procedo import contrib
from procedo.api import EngineConfig, FlowBuilder, NoParticipantError, ProcedoError, ProcessEngine
from procedo.definitions.validator import IssueLevel, validate_definition
from procedo.participants.org_directory import OrgDirectory

ORG_DATA = {
    "users": {
        "u_e": {"manager": "u_m1", "department": "d_eng"},
        "u_m1": {"manager": "u_m2", "department": "d_eng"},
        "u_m2": {"manager": "u_ceo", "department": "d_bu"},
        "u_loopy": {"manager": "u_next"},
        "u_next": {"manager": "u_loopy"},
        "u_self": {"manager": "u_self"},
    },
    "admins": ["u_ceo"],
}


def _engine() -> ProcessEngine:
    org = OrgDirectory.from_dict(ORG_DATA)
    return ProcessEngine(EngineConfig(org=org, expression_functions=contrib.cel_vocabulary(org)))


def _fn(name: str):
    org = OrgDirectory.from_dict(ORG_DATA)
    return contrib.cel_vocabulary(org).functions()[name].fn


def _error_rules(engine: ProcessEngine, definition: object) -> set[tuple[str, IssueLevel]]:
    issues = validate_definition(
        definition,
        engine.config.node_registry,
        expression_functions=engine.config.expression_functions,
    )
    return {(issue.rule, issue.level) for issue in issues}


def _single_task_flow(code: str, assignee: str):
    return (
        FlowBuilder(code)
        .start()
        .user_task("lead", assignee=assignee)
        .end()
        .flow("start", "lead")
        .flow("lead", "end")
        .build()
    )


# ---------- 取值语义 ----------


def test_chain_up_to_n_levels_and_to_top():
    chain = _fn("manager_chain")
    assert list(chain("u_e", 2)) == ["u_m1", "u_m2"]
    assert list(chain("u_e", 5)) == ["u_m1", "u_m2", "u_ceo"]  # 超过链长＝取到顶
    assert list(chain("u_e", -1)) == ["u_m1", "u_m2", "u_ceo"]  # 负数＝直到顶层
    assert list(chain("u_ceo", -1)) == []  # 顶层的人没有上级


def test_nth_level_only_with_null_when_short():
    at = _fn("manager_at")
    assert at("u_e", 1) == "u_m1"
    assert at("u_e", 3) == "u_ceo"
    assert at("u_e", 4) is None  # 链不够长＝查无传播
    assert at("u_ceo", 1) is None


def test_cycle_and_self_reference_stop_cleanly():
    chain, at = _fn("manager_chain"), _fn("manager_at")
    assert list(chain("u_loopy", -1)) == ["u_next"]  # 环按组织顶端截断
    assert list(chain("u_self", -1)) == []
    assert at("u_self", 1) is None
    assert at("u_loopy", 5) is None


def test_invalid_levels_is_technical_fault():
    chain, at = _fn("manager_chain"), _fn("manager_at")
    for bad in (0, 1.5, None):
        with pytest.raises(ProcedoError, match="层数"):
            chain("u_e", bad)
    for bad in (0, -1, 2.0):
        with pytest.raises(ProcedoError, match="层数"):
            at("u_e", bad)


def test_start_must_be_a_person():
    chain = _fn("manager_chain")
    with pytest.raises(ProcedoError, match="起点须是人"):
        chain("org:d_eng", 2)
    with pytest.raises(ProcedoError, match="起点须是人"):
        chain("role:finance", 1)
    with pytest.raises(ProcedoError, match="先判空"):
        chain(None, 1)  # type: ignore[arg-type]


# ---------- 取人位接线 ----------


def test_manager_at_picks_nth_level_approver():
    engine = _engine()
    engine.repository.deploy(_single_task_flow("chain_at", "manager_at(initiator, 2)"))
    instance_id = engine.runtime.start_process("chain_at", start_user="u_e")
    assert [t.assignee for t in engine.task.list_tasks(instance_id=instance_id)] == ["u_m2"]


def test_manager_chain_as_countersign_list():
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("chain_cs")
        .start()
        .user_task(
            "leads",
            assignees=["manager_chain(initiator, 2)"],
            multi_instance={"mode": "parallel"},
        )
        .end()
        .flow("start", "leads")
        .flow("leads", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("chain_cs", start_user="u_e")
    assert sorted(t.assignee for t in engine.task.list_tasks(instance_id=instance_id)) == [
        "u_m1",
        "u_m2",
    ]


def test_manager_at_beyond_top_leaves_node_without_participant():
    engine = _engine()
    engine.repository.deploy(_single_task_flow("chain_short", "manager_at(initiator, 9)"))
    with pytest.raises(NoParticipantError):
        engine.runtime.start_process("chain_short", start_user="u_e")  # 首节点整笔回滚


# ---------- 设计期 ----------


def test_group_prefix_start_is_rejected_at_design_time():
    """manager_chain 吃 org: 字面量＝写错位置（起点须是人）；先 manager_of 再上溯是正路。"""
    engine = _engine()
    rules = _error_rules(engine, _single_task_flow("chain_grp", "manager_chain('org:d_eng', 2)"))
    assert ("participant.group_in_subjects", IssueLevel.ERROR) in rules

    okay = _error_rules(
        engine, _single_task_flow("chain_ok", "manager_at(manager_of('org:d_eng'), 1)")
    )
    assert not any(rule == "participant.group_in_subjects" for rule, _ in okay)


def test_arity_is_checked_at_design_time():
    engine = _engine()
    rules = _error_rules(engine, _single_task_flow("chain_arity", "manager_chain(initiator)"))
    assert ("expression.function.arity", IssueLevel.ERROR) in rules
