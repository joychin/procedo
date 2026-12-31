"""流程响应契约 + 同步调用（2026-12-30，同步调用 + 响应契约批；设计参考飞书 aPaaS
「同步/异步调用方式」「流程的响应」「结束节点」）。

结果信封 FlowResult{outcome, code, message, data} 在结束节点求值落实例 result 列；
同步调用不等待不开线程——启动命令同步跑到静止，纯自动流程一次命令内即 completed。
本文件钉死：信封形状与落库/重读、业务失败与引擎级 failed 分开、含人工任务的流程
同步请求返回 running+null、映射求值错与输出不合 schema 是技术故障、管理员强制
完成按流程级默认求值、取消无结果、process_completed 事件载荷带信封、校验器
（响应映射位点检查 + 坏 schema）与 R6 响应契约破坏判定。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from procedo.api import (
    EngineConfig,
    EngineExecutionError,
    FlowBuilder,
    FlowResponse,
    ProcessEngine,
    ProcessVariable,
    create_registry,
    validate_definition,
)
from procedo.definitions.definition import ProcessDefinition
from procedo.errors import InstanceNotFoundError


def _calc_engine() -> ProcessEngine:
    """纯自动分流：amount<=5000 走成功终点，否则失败终点；响应契约带四个字段。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("calc", "额度判定")
        .start()
        .branch("check")
        .end("ok", outcome="success", response_code="APPROVED", response_message="通过")
        .end("no", outcome="failure", response_code="REJECTED", response_message="金额超限")
        .connect("start", "check")
        .flow("check", "ok", condition="amount <= 5000")
        .flow("check", "no", default=True)
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="remark", type="string"),
            ],
            response=FlowResponse(
                mappings={
                    "amount": "amount",
                    "doubled": "amount * 2",
                    "who": "initiator",
                    "stamp": "now",
                    "remark": "remark",
                },
                data_schema={
                    "type": "object",
                    "properties": {"amount": {"type": "number"}},
                },
            ),
        )
    )
    return engine


def _approval_engine(db: Path | str) -> tuple[ProcessEngine, str]:
    """含人工任务的 auto 流程：同步请求只能拿到 running；办完后结果按映射求值。"""
    engine = ProcessEngine(EngineConfig(db_file=str(db)))
    engine.repository.deploy(
        FlowBuilder("approval", "审批")
        .start()
        .user_task("mgr", assignee="'u_mgr'")
        .end("done", response_code="DONE")
        .connect("start", "mgr")
        .connect("mgr", "done")
        .build(
            variables=[ProcessVariable(name="level", type="string")],
            response=FlowResponse(
                mappings={
                    "level": "level",
                    "last_actor": "node('mgr').assignee",
                    "runs": "node('mgr').runs",
                }
            ),
        )
    )
    instance_id = engine.runtime.start_process(
        "approval", start_user="u_req", variables={"level": "L5"}
    )
    return engine, instance_id


def test_sync_start_returns_envelope_and_default_when_no_contract():
    """纯自动流程同步发起：命令内跑完即带结果；无契约的流程也给默认信封。"""
    engine = _calc_engine()
    try:
        view = engine.runtime.start_process_result(
            "calc", start_user="u1", variables={"amount": 100}
        )
        assert view.state == "completed"
        assert view.result is not None
        assert view.result.outcome == "success"
        assert view.result.code == "APPROVED" and view.result.message == "通过"
        assert view.result.data["amount"] == 100 and view.result.data["doubled"] == 200
        assert view.result.data["who"] == "u1"
        assert isinstance(view.result.data["stamp"], str)  # now → ISO（JSON 可落库）
        assert view.result.data["remark"] is None  # 裸标识符缺键＝数据缺失≠求值错

        engine.repository.deploy(FlowBuilder("bare").start().end().connect("start", "end").build())
        plain = engine.runtime.start_process_result("bare", start_user="u1")
        assert plain.state == "completed"
        assert plain.result.outcome == "success"
        assert plain.result.code == "0" and plain.result.message == "success"
        assert plain.result.data == {}
    finally:
        engine.close()


def test_business_failure_end_keeps_instance_completed():
    """失败终点：outcome=failure + 节点级响应码；实例状态仍是 completed（业务被拒
    不是技术故障，不该触发运维告警）。"""
    engine = _calc_engine()
    try:
        view = engine.runtime.start_process_result(
            "calc", start_user="u1", variables={"amount": 9000}
        )
        assert view.state == "completed"
        assert view.result.outcome == "failure"
        assert view.result.code == "REJECTED" and view.result.message == "金额超限"
        again = engine.runtime.instance_result(view.instance_id)
        assert again.result == view.result
        # 终态契约事件带信封：订阅方不必反查实例
        completed = [
            e.payload
            for e in engine.history.events(view.instance_id, limit=50)
            if e.event_name == "process_completed"
        ]
        assert completed and completed[0]["result"]["outcome"] == "failure"
    finally:
        engine.close()


def test_auto_flow_with_user_task_returns_running_then_result(tmp_path: Path):
    """含人工任务的流程：同步请求不等待——state=running、result=None；
    办完后结果按映射求值（node() 判断面在响应位可用）；落库重读结果不变。"""
    db = tmp_path / "approval.db"
    engine, instance_id = _approval_engine(db)
    try:
        view = engine.runtime.start_process_result(
            "approval", start_user="u2", variables={"level": "L6"}
        )
        assert view.state == "running" and view.result is None
        assert engine.runtime.instance_result(instance_id).result is None

        task = engine.task.list_tasks(instance_id=instance_id)[0]
        engine.task.complete(task.id, actor="u_mgr", comment="ok")
        done = engine.runtime.instance_result(instance_id)
        assert done.state == "completed"
        assert done.result.code == "DONE"
        assert done.result.data == {"level": "L5", "last_actor": "u_mgr", "runs": 1}

        reopened = ProcessEngine(EngineConfig(db_file=str(db)))  # 结果列是持久化事实
        try:
            assert reopened.runtime.instance_result(instance_id).result == done.result
        finally:
            reopened.close()
    finally:
        engine.close()


def test_mapping_runtime_error_and_schema_violation_are_technical_faults(tmp_path: Path):
    """映射求值错 / 输出不合 data_schema：技术故障（EngineExecutionError），不是业务失败。"""
    engine = ProcessEngine(EngineConfig(db_file=str(tmp_path / "fault.db")))
    engine.repository.deploy(
        FlowBuilder("typed")
        .start()
        .end()
        .connect("start", "end")
        .build(
            variables=[ProcessVariable(name="amount", type="number")],
            response=FlowResponse(
                mappings={"amount": "amount * 2"},
                data_schema={"type": "object", "properties": {"amount": {"type": "number"}}},
            ),
        )
    )
    try:
        with pytest.raises(EngineExecutionError):
            engine.runtime.start_process("typed", start_user="u1", variables={"amount": "abc"})
        assert not engine.history.instances(definition_code="typed")  # 首节点失败整笔回滚
    finally:
        engine.close()

    engine2 = ProcessEngine(EngineConfig(db_file=str(tmp_path / "fault2.db")))
    engine2.repository.deploy(
        FlowBuilder("shape")
        .start()
        .end()
        .connect("start", "end")
        .build(
            response=FlowResponse(
                mappings={"fixed": "'text'"},
                data_schema={"type": "object", "properties": {"fixed": {"type": "number"}}},
            )
        )
    )
    try:
        with pytest.raises(EngineExecutionError, match=r"response\.data_schema"):
            engine2.runtime.start_process("shape", start_user="u1")
    finally:
        engine2.close()


def test_admin_finish_gets_default_result_and_cancel_has_none(tmp_path: Path):
    engine, instance_id = _approval_engine(tmp_path / "admin.db")
    try:
        engine.task.finish_instance(instance_id, actor="u_admin")
        finished = engine.runtime.instance_result(instance_id)
        assert finished.state == "completed"
        # 未经结束节点（无节点级响应码）：流程级默认 success/0/success，data 仍按映射求值
        assert finished.result.outcome == "success" and finished.result.code == "0"
        assert finished.result.data["level"] == "L5"
    finally:
        engine.close()

    cancelled_engine, cancelled_id = _approval_engine(tmp_path / "cancel.db")
    try:
        cancelled_engine.runtime.cancel_process(cancelled_id, actor="u_admin")
        assert cancelled_engine.runtime.instance_result(cancelled_id).result is None
        with pytest.raises(InstanceNotFoundError):
            cancelled_engine.runtime.instance_result("no-such-instance")
    finally:
        cancelled_engine.close()


# —— 校验 ——


def _issues(definition: ProcessDefinition) -> dict[str, str]:
    issues = validate_definition(definition, create_registry())
    return {issue.rule: issue.message for issue in issues}


def test_validator_checks_response_expressions_and_schema():
    """响应映射走全位点单轨检查：未声明变量/语法错/task.* 不可用都是 ERROR；
    node()/prev_task/now 可用；坏 JSON Schema 是 ERROR。"""

    def _built(mappings: dict[str, str], data_schema=None) -> dict[str, str]:
        definition = (
            FlowBuilder("resp")
            .start()
            .end()
            .connect("start", "end")
            .build(
                variables=[ProcessVariable(name="amount", type="number")],
                response=FlowResponse(mappings=mappings, data_schema=data_schema),
            )
        )
        return _issues(definition)

    bad = _built({"x": "nope", "y": "amount +", "z": "task.assignee"})
    assert "response.variable.unknown" in bad
    assert "response.formula.invalid" in bad
    assert "response.task_unavailable" in bad
    clean = _built(
        {"a": "amount * 2", "b": "node('end').runs", "c": "prev_task.assignee", "d": "now"}
    )
    assert not clean, clean
    assert "response.schema.invalid" in _built({}, data_schema={"type": "no-such-type"})


def test_breaking_rules_for_response_contract():
    """R6：删响应输出字段、收紧响应 schema＝破坏性（major）；加字段、放宽不破坏。
    语义 diff 把响应契约变化列出来。（R5「调用方式破坏」已随定义层 invocation
    字段删除而退役——同步异步收口批 0。）"""
    from procedo.api import semantic_diff
    from procedo.definitions.definition import load_definition
    from procedo.definitions.versioning import BREAKING_RULES, compute_verdict

    def _def(mappings: dict[str, str], schema: dict | None = None):
        return (
            FlowBuilder("ver")
            .start()
            .end()
            .connect("start", "end")
            .build(
                variables=[ProcessVariable(name="amount", type="number")],
                response=FlowResponse(mappings=mappings, data_schema=schema),
            )
        )

    def _rules(base, target) -> list[str]:
        verdict = compute_verdict(base, target, "h")
        assert verdict.breaking
        return [rule.rule for rule in verdict.triggered_rules]

    assert "R5_invocation" not in BREAKING_RULES  # 退役的编号不复用
    base = _def({"amount": "amount"}, {"type": "object"})
    assert "R6_response_contract" in _rules(base, _def({}))
    assert "R6_response_contract" in _rules(
        base, _def({"amount": "amount"}, {"type": "object", "required": ["amount"]})
    )
    # 加字段、放宽不破坏
    relaxed = compute_verdict(base, _def({"amount": "amount", "extra": "1"}), "h2")
    assert not relaxed.breaking

    changes = semantic_diff(base, _def({"amount": "amount * 2", "extra": "1"}))
    typed = {(c["type"], c["action"], c["key"]) for c in changes}
    assert ("response", "changed", "amount") in typed
    assert ("response", "added", "extra") in typed
    # 同一份定义经 registry 装载后与自身比较零变更（结束节点新增默认值不产生假差异）
    registry = create_registry()
    loaded = load_definition(base.model_dump(mode="json"), registry)
    assert not semantic_diff(loaded, load_definition(loaded.model_dump(mode="json"), registry))


def test_response_mappings_preserve_nested_booleans_with_boolean_schema() -> None:
    """batch-review-2026-12-31 F-P1-03：嵌套布尔不变 1/0，boolean 契约不误拒。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(
            FlowBuilder("bool_resp")
            .start()
            .end("done")
            .connect("start", "done")
            .build(
                response=FlowResponse(
                    mappings={"flags": "[true, false]", "m": "{'ok': true, 'inner': [false]}"},
                    data_schema={
                        "type": "object",
                        "properties": {
                            "flags": {"type": "array", "items": {"type": "boolean"}},
                            "m": {
                                "type": "object",
                                "required": ["ok"],
                                "properties": {
                                    "ok": {"type": "boolean"},
                                    "inner": {"type": "array", "items": {"type": "boolean"}},
                                },
                            },
                        },
                        "required": ["flags", "m"],
                    },
                )
            )
        )
        view = engine.runtime.start_process_result("bool_resp", start_user="u1")
        assert view.state == "completed"
        expected = {"flags": [True, False], "m": {"ok": True, "inner": [False]}}
        assert view.result is not None and view.result.data == expected
        again = engine.runtime.instance_result(view.instance_id)
        assert again.result is not None and again.result.data == expected
        assert type(again.result.data["flags"][0]) is bool
        assert type(again.result.data["m"]["ok"]) is bool
    finally:
        engine.close()
