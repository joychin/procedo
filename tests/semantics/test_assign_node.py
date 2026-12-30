"""变量赋值节点 assign（2026-12-30，飞书 aPaaS 对拍借鉴件：内置变量赋值/公式节点）。

「简单计算也要写 Python」的摩擦消除件：进入即按 mappings（变量名 → CEL 值表达式）
求值写入实例变量、随即完成。本文件钉死：求值上下文与类型归一（CEL 结果落原生
JSON 类型）、裸标识符缺键得 None、写方归因进变量血缘（node_assign，人工办理触发时
带办理人）、节点输出边界（保留词设计期拦 / 契约不合格运行期拒且不产生故障单）、
求值错是技术故障、模拟试跑真实执行（不 stub）、校验位点与 JSON 往返。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from procedo.api import (
    EngineExecutionError,
    FlowBuilder,
    FlowResponse,
    InputContractError,
    NodeError,
    ProcessEngine,
    ProcessVariable,
    create_registry,
    validate_definition,
)
from procedo.definitions.definition import (
    ProcessDefinition,
    dump_definition,
    load_definition,
)
from procedo.persistence.orm import ProcessInstanceRow

_MAPPINGS = {
    "total": "amount * 2",
    "missing": "nosuch",  # 声明了但发起时没给：裸标识符缺键 → None
    "tag": "'T-' + initiator",
    "items": "[1, 2]",
    "pi": "3.14 * 2",  # 小数 × 整数：数值提升（expr/numeric_ops.py），结果是小数
}
_VARIABLES = [
    ProcessVariable(name="amount", type="number"),
    ProcessVariable(name="nosuch"),
    ProcessVariable(name="total", type="number"),
    ProcessVariable(name="tag"),
    ProcessVariable(name="items", type="list"),
    ProcessVariable(name="pi", type="number"),
]


def _calc() -> ProcessDefinition:
    return (
        FlowBuilder("calc")
        .start()
        .assign("calc", mappings=dict(_MAPPINGS))
        .end("ok")
        .connect("start", "calc")
        .connect("calc", "ok")
        .build(variables=list(_VARIABLES))
    )


def _deploy(engine: ProcessEngine, definition: ProcessDefinition | None = None) -> None:
    engine.repository.deploy(definition if definition is not None else _calc())


def _rules(definition: object) -> dict[str, str]:
    return {
        issue.rule: issue.level.value
        for issue in validate_definition(definition, create_registry())
    }


def test_assign_writes_derived_variables_as_native_types_with_history():
    engine = ProcessEngine()
    _deploy(engine)
    iid = engine.runtime.start_process("calc", start_user="u1", variables={"amount": 21})
    variables = engine.runtime.variables_of(iid)

    assert engine.runtime.get_instance(iid).state == "completed"
    assert variables["total"] == 42 and type(variables["total"]) is int
    assert variables["pi"] == 6.28 and type(variables["pi"]) is float
    assert variables["missing"] is None  # 数据缺失≠求值错
    assert variables["tag"] == "T-u1"  # initiator 可用
    assert variables["items"] == [1, 2] and type(variables["items"][0]) is int

    history = engine.runtime.variable_history(iid, limit=50)
    # 赋值节点独立写方（missing 写入的是 None，与「键不存在」值相等——血缘按
    # 值变化记账，不留行，同其它写方口径）
    assert {row.name: row.source for row in history} == {
        "amount": "engine",  # 发起写入
        **{name: "node_assign" for name in _MAPPINGS if name != "missing"},
    }


def test_assign_triggered_by_task_completion_attributes_the_actor():
    """人工办理触发的赋值：血缘记 node_assign 写方 + 办理人（不是 None）。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("after_task")
        .start()
        .user_task("approve", assignee="'u1'")
        .assign("calc", mappings={"approved_by": "'by-' + prev_task.assignee"})
        .end("ok")
        .connect("start", "approve")
        .connect("approve", "calc")
        .connect("calc", "ok")
        .build(variables=[ProcessVariable(name="approved_by")])
    )
    iid = engine.runtime.start_process("after_task", start_user="u1")
    engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, "u1", comment="同意")

    assert engine.runtime.variables_of(iid)["approved_by"] == "by-u1"  # prev_task 判断面可用
    row = engine.runtime.variable_history(iid, name="approved_by")[0]
    assert (row.source, row.acted_by) == ("node_assign", "u1")


def test_assign_reserved_target_is_design_time_error():
    rules = _rules(
        FlowBuilder("bad")
        .start()
        .assign("calc", mappings={"now": "amount"})
        .end("ok")
        .connect("start", "calc")
        .connect("calc", "ok")
        .build(variables=[ProcessVariable(name="amount")])
    )
    assert rules["mapping.reserved_name"] == "error"


def test_assign_contract_violation_is_business_failure_without_incident():
    """写完不合约：InputContractError 直拒（边界语义），不产生故障单、实例不落库。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        _calc().model_copy(
            update={"input": {"type": "object", "properties": {"total": {"type": "string"}}}}
        ),
    )
    with pytest.raises(InputContractError, match="node_output"):
        engine.runtime.start_process("calc", start_user="u1", variables={"amount": 21})
    assert engine.runtime.list_incidents() == []


def test_assign_formula_runtime_error_is_technical_fault():
    """静态检查放行、运行期才炸的公式（除零）：EngineExecutionError，命令整笔回滚。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("div")
        .start()
        .assign("calc", mappings={"ratio": "amount / zero"})
        .end("ok")
        .connect("start", "calc")
        .connect("calc", "ok")
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="zero", type="number"),
                ProcessVariable(name="ratio", type="number"),
            ]
        )
    )
    with pytest.raises(EngineExecutionError, match="变量赋值节点 calc"):
        engine.runtime.start_process("div", start_user="u1", variables={"amount": 21, "zero": 0})


def test_assign_static_checks_follow_all_positions():
    rules = _rules(
        FlowBuilder("checks")
        .start()
        .assign("a1", mappings={"x": "nosuch + 1", "y": "error.code", "z": "1 +"})
        .assign("a2", mappings={})
        .end("ok")
        .connect("start", "a1")
        .connect("a1", "a2")
        .connect("a2", "ok")
        .build(
            variables=[
                ProcessVariable(name="x"),
                ProcessVariable(name="y"),
                ProcessVariable(name="z"),
            ]
        )
    )
    assert rules["assign.variable.unknown"] == "error"  # 未声明变量
    assert rules["assign.error_unavailable"] == "error"  # error.* 只属出错处置两位
    assert rules["assign.formula.invalid"] == "error"  # 语法错
    assert rules["assign.mappings_empty"] == "warning"  # 空赋值节点


def test_assign_runs_for_real_in_simulation():
    """模拟试跑真实执行赋值（纯变量派生、无对外副作用——不进 stub 清单）。"""
    engine = ProcessEngine()
    _deploy(engine)
    report = engine.runtime.simulate("calc", variables={"amount": 3})
    assert report.final_state == "completed"
    assert engine.runtime.variables_of(report.instance_id)["total"] == 6
    assert "calc" not in report.stubbed


def test_assign_json_roundtrip():
    spec = dump_definition(_calc())
    loaded = load_definition(spec, create_registry())
    node = loaded.node("calc")
    assert node is not None and node.kind == "assign"
    assert node.mappings == _MAPPINGS  # type: ignore[attr-defined]


def test_cel_literals_in_mapping_values_are_not_missing_keys():
    """回归（套件走查发现）：映射右侧的 true/false/null 是 CEL 字面量，不是缺键变量。

    修前三处既有映射位（流程响应、子流程输入/输出映射）与新增两处同根——裸标识符
    捷径把 ``"true"`` 当成缺键变量求成 None：响应契约写 ``"flag": "true"`` 返回 null。
    """
    engine = ProcessEngine()
    engine.repository.deploy(FlowBuilder("child").start().end("e").connect("start", "e").build())
    engine.repository.deploy(
        FlowBuilder("literals")
        .start()
        .assign("a", mappings={"on": "true", "off": "false", "none": "null"})
        .call_activity(
            "c",
            process_code="child",
            input_mappings={"flag": "true"},
            output_mappings={"back": "false"},
        )
        .service_task(
            "svc",
            action="boom",
            on_error="continue",
            error_mappings={"errored": "true"},
        )
        .end("ok")
        .connect("start", "a")
        .connect("a", "c")
        .connect("c", "svc")
        .connect("svc", "ok")
        .build(
            variables=[
                ProcessVariable(name="on", type="boolean"),
                ProcessVariable(name="off", type="boolean"),
                ProcessVariable(name="flag", type="boolean"),
                ProcessVariable(name="back", type="boolean"),
                ProcessVariable(name="errored", type="boolean"),
            ],
            response=FlowResponse(mappings={"resp_flag": "true"}),
        )
    )
    engine.register_handler("boom", lambda ctx, params: (_ for _ in ()).throw(NodeError("X")))
    iid = engine.runtime.start_process("literals", start_user="u1")

    variables = engine.runtime.variables_of(iid)
    assert (variables["on"], variables["off"], variables["errored"]) == (True, False, True)
    assert "none" not in variables or variables["none"] is None  # null 写入与缺键值相等
    assert engine.runtime.instance_result(iid).result is not None
    assert engine.runtime.instance_result(iid).result.data["resp_flag"] is True  # type: ignore[union-attr]
    with engine.session_factory() as session:
        children = session.scalars(
            select(ProcessInstanceRow).where(ProcessInstanceRow.parent_id == iid)
        ).all()
    assert len(children) == 1 and children[0].variables["flag"] is True  # 子实例拿到 true
