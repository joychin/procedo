"""回归：gflow 对拍缺陷一——保留标识符可经运行时写入口覆盖引擎注入事实
（docs_research/gflow对拍分析-2026-12-26.md）。

求值上下文「同名变量优先」（expr.context）。外部改值入口此前已拒收保留词，
但发起变量、办理同意/驳回携带的变量、等待节点回调载荷（缺省全量合并）四个
运行时入口未设防：实测办理人提交时夹带 task 计数可一人通过两票会签、夹带
initiator 可改写下游取人。本文件钉住：写入口一律拒收保留词 + 映射目标名
设计期拦截 + 「只查本次写入的键」不误伤带历史保留词键的实例。
"""

from __future__ import annotations

import pytest

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable
from procedo.definitions.contract import InputContractError
from procedo.definitions.definition import StartMessageDecl
from procedo.definitions.validator import IssueLevel, validate_definition
from procedo.expr.catalog import reserved_identifiers
from procedo.persistence.orm import ProcessInstanceRow


def _initiator_flow(code: str, *, variables: list | None = None):
    """a 之后由发起人办理——下游取人是否被改写一眼可见。"""
    return (
        FlowBuilder(code)
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("b", assignee="initiator")
        .end()
        .flow("start", "a")
        .flow("a", "b")
        .flow("b", "end")
        .build(variables=variables)
    )


def _reject_flow(code: str):
    return (
        FlowBuilder(code)
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("m", assignee="'u_m'", reject_target="a")
        .user_task("b", assignee="initiator")
        .end()
        .flow("start", "a")
        .flow("a", "m")
        .flow("m", "b")
        .flow("b", "end")
        .build()
    )


def _wait_flow(code: str):
    """等待节点不写输出映射＝回调载荷缺省全量合并。"""
    return (
        FlowBuilder(code)
        .start()
        .wait("w", message={"name": "cb"})
        .user_task("b", assignee="initiator")
        .end()
        .flow("start", "w")
        .flow("w", "b")
        .flow("b", "end")
        .build()
    )


def _pending(engine: ProcessEngine, instance_id: str) -> list[tuple[str, str]]:
    return sorted(
        (t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=instance_id)
    )


def _assignees(engine: ProcessEngine, instance_id: str) -> list[str]:
    return [t.assignee for t in engine.task.list_tasks(instance_id=instance_id)]


def _error_rules(engine: ProcessEngine, definition: object) -> set[tuple[str, IssueLevel]]:
    return {
        (issue.rule, issue.level)
        for issue in validate_definition(definition, engine.config.node_registry)
    }


# ---------- ① 办理人提交变量：会签计数不可伪造 ----------


def test_forged_counts_cannot_pass_countersign():
    """三人会签（两票通过）：首人夹带 task 计数须被拒收，整笔回滚、无人被代投。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("forge_vote")
        .start()
        .user_task(
            "sign",
            assignees=["'u_1'", "'u_2'", "'u_3'"],
            multi_instance={"mode": "parallel", "approve_exit": "task.approve_count >= 2"},
        )
        .user_task("after", assignee="'u_x'")
        .end()
        .flow("start", "sign")
        .flow("sign", "after")
        .flow("after", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("forge_vote", start_user="u_s")
    task = engine.task.list_tasks(instance_id=instance_id, assignee="u_1")[0]
    with pytest.raises(InputContractError, match="保留标识符"):
        engine.task.complete(
            task.id,
            actor="u_1",
            variables={"task": {"approve_count": 5, "item_count": 3, "disapprove_count": 0}},
        )
    assert _pending(engine, instance_id) == [
        ("sign", "u_1"),
        ("sign", "u_2"),
        ("sign", "u_3"),
    ]
    assert engine.history.task_history(instance_id) == []


def test_task_submission_cannot_override_initiator():
    engine = ProcessEngine()
    engine.repository.deploy(_initiator_flow("forge_initiator"))
    instance_id = engine.runtime.start_process("forge_initiator", start_user="u_real")
    task = engine.task.list_tasks(instance_id=instance_id, assignee="u_a")[0]
    with pytest.raises(InputContractError, match="initiator"):
        engine.task.complete(task.id, actor="u_a", variables={"initiator": "attacker"})
    assert "initiator" not in engine.runtime.variables_of(instance_id)
    engine.task.complete(task.id, actor="u_a", variables={"amount": 5})  # 正常变量照常写入
    assert _assignees(engine, instance_id) == ["u_real"]
    assert engine.runtime.variables_of(instance_id) == {"amount": 5}


def test_reject_variables_are_guarded_too():
    engine = ProcessEngine()
    engine.repository.deploy(_reject_flow("forge_reject"))
    instance_id = engine.runtime.start_process("forge_reject", start_user="u_real")
    engine.task.complete(
        engine.task.list_tasks(instance_id=instance_id, assignee="u_a")[0].id, actor="u_a"
    )
    reject_task = engine.task.list_tasks(instance_id=instance_id, assignee="u_m")[0]
    with pytest.raises(InputContractError, match="prev_task"):
        engine.task.reject(
            reject_task.id, actor="u_m", target="a", variables={"prev_task": {"assignee": "x"}}
        )
    assert _pending(engine, instance_id) == [("m", "u_m")]
    assert engine.history.task_history(instance_id, assignee="u_m") == []


# ---------- ② 发起变量 ----------


@pytest.mark.parametrize("key", sorted(reserved_identifiers()))
def test_start_variables_with_reserved_key_rejected(key: str):
    engine = ProcessEngine()
    engine.repository.deploy(_initiator_flow("forge_start"))
    with pytest.raises(InputContractError, match="保留标识符"):
        engine.runtime.start_process("forge_start", start_user="u_real", variables={key: "x"})
    assert engine.runtime.list_instances(definition_code="forge_start") == []


# ---------- ③ 等待节点回调载荷（外部系统入口） ----------


def test_wait_payload_cannot_carry_reserved_key():
    engine = ProcessEngine()
    engine.repository.deploy(_wait_flow("forge_wait"))
    instance_id = engine.runtime.start_process("forge_wait", start_user="u_real")
    with pytest.raises(InputContractError, match="保留标识符"):
        engine.messages.correlate_message(
            "cb", payload={"legit": 1, "initiator": "attacker"}, message_id="m1"
        )
    # 拒收即整笔回滚：消息未消费、节点仍在等待、变量未落
    assert engine.task.list_tasks(instance_id=instance_id) == []
    assert engine.runtime.variables_of(instance_id) == {}
    receipt = engine.messages.correlate_message("cb", payload={"legit": 2}, message_id="m2")
    assert receipt is not None and receipt["matched"] is True
    assert _assignees(engine, instance_id) == ["u_real"]
    assert engine.runtime.variables_of(instance_id) == {"legit": 2}


def test_mapped_wait_output_still_writes_declared_targets():
    """对照组：写了输出映射的等待节点只按映射写入，正常目标照常落变量。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mapped_wait")
        .start()
        .wait("w", message={"name": "cb"}, output_mappings={"ticket": "payload.ticket"})
        .user_task("b", assignee="'u_b'")
        .end()
        .flow("start", "w")
        .flow("w", "b")
        .flow("b", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("mapped_wait", start_user="u_s")
    engine.messages.correlate_message("cb", payload={"ticket": "T-1"}, message_id="m1")
    assert engine.runtime.variables_of(instance_id) == {"ticket": "T-1"}


# ---------- ④ 外部改值：保留词全集显式拒收 ----------


@pytest.mark.parametrize("key", sorted(reserved_identifiers()))
def test_external_update_rejects_every_reserved_identifier(key: str):
    engine = ProcessEngine()
    engine.repository.deploy(_initiator_flow("ext_reserved"))
    instance_id = engine.runtime.start_process("ext_reserved", start_user="u_real")
    with pytest.raises(InputContractError, match="保留标识符"):
        engine.runtime.update_variables(instance_id, {key: "x"}, actor="host")


def test_gate_only_checks_written_keys():
    """历史数据里的保留词键不该让实例连正常变量都写不进（只查本次写入的键）。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        _initiator_flow("legacy_key", variables=[ProcessVariable(name="amount", type="number")])
    )
    instance_id = engine.runtime.start_process(
        "legacy_key", start_user="u_real", variables={"amount": 0}
    )
    with engine.session_factory() as session:
        session.get(ProcessInstanceRow, instance_id).variables["now"] = "legacy-value"
        session.commit()
    engine.runtime.update_variables(instance_id, {"amount": 1}, actor="host")
    task = engine.task.list_tasks(instance_id=instance_id, assignee="u_a")[0]
    engine.task.complete(task.id, actor="u_a", variables={"amount": 2})
    assert engine.runtime.variables_of(instance_id)["amount"] == 2


# ---------- ⑤ 设计期：映射目标名不得为保留词 ----------


def test_reserved_mapping_target_is_design_error():
    engine = ProcessEngine()
    wait_flow = (
        FlowBuilder("map_wait")
        .start()
        .wait("w", message={"name": "m"}, output_mappings={"initiator": "payload.x"})
        .end()
        .flow("start", "w")
        .flow("w", "end")
        .build()
    )
    assert ("mapping.reserved_name", IssueLevel.ERROR) in _error_rules(engine, wait_flow)

    call_flow = (
        FlowBuilder("map_call")
        .start()
        .call_activity(
            "c",
            process_code="child",
            input_mappings={"task": "'x'"},
            output_mappings={"now": "child_value"},
        )
        .end()
        .flow("start", "c")
        .flow("c", "end")
        .build()
    )
    issues = [
        issue
        for issue in validate_definition(call_flow, engine.config.node_registry)
        if issue.rule == "mapping.reserved_name"
    ]
    assert len(issues) == 2  # 输入映射目标与输出映射目标各一条

    message_flow = (
        FlowBuilder("map_message")
        .start()
        .end()
        .flow("start", "end")
        .build()
        .model_copy(
            update={
                "start_on_message": [
                    StartMessageDecl(name="m", input_mappings={"instance": "payload.x"})
                ]
            }
        )
    )
    assert ("mapping.reserved_name", IssueLevel.ERROR) in _error_rules(engine, message_flow)

    # 对照组：正常目标名不报
    sane = (
        FlowBuilder("map_sane")
        .start()
        .wait("w", message={"name": "m"}, output_mappings={"ticket": "payload.x"})
        .end()
        .flow("start", "w")
        .flow("w", "end")
        .build()
    )
    assert not any(rule == "mapping.reserved_name" for rule, _ in _error_rules(engine, sane))
