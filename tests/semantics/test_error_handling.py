"""流程内出错处理（2026-12-30，飞书 aPaaS 对拍借鉴件：错误处理分支——让非关键步骤
失败不再卡死主流程）。

service_task / call_activity 声明 ``on_error``：continue（出错段回滚后照常完结，走
普通出边）/ route（走出错连线 ``trigger=error``，按 ``error.code`` 分流）；缺省 fail
不变（挂起+故障单）。本文件钉死：进入段回滚（半截写入不留）与命令级缓冲复原
（事件/归因集合/延迟故障单）、error_mappings 写入与归因、node_error_handled 事件与
路由决策行、不走 on_exit、出错连线的选择与「无一命中＝未接住」、call_activity
启动期失败、普通路由不见出错连线、校验规则、词汇位点、模拟故障注入。
"""

from __future__ import annotations

from contextlib import suppress

import pytest
from sqlalchemy import select

from procedo.api import (
    EngineExecutionError,
    FlowBuilder,
    NodeError,
    ProcedoError,
    ProcessEngine,
    ProcessVariable,
    create_registry,
    run_scenario,
    validate_definition,
)
from procedo.errors import SimulationFaultError
from procedo.persistence.orm import ProcessInstanceRow


def _half_write(ctx, params) -> None:  # type: ignore[no-untyped-def]
    """写了一半才失败的动作：半截写入必须随出错段回滚。"""
    ctx.variables.update({"dirty": 1})
    raise TimeoutError("io")


def _engine(calls: list[str] | None = None) -> ProcessEngine:
    engine = ProcessEngine()
    marks = calls if calls is not None else []
    engine.register_handler("half_write", _half_write)
    engine.register_handler(
        "boom",
        lambda ctx, params: (_ for _ in ()).throw(NodeError("GATEWAY_DOWN", "支付网关超时")),
    )
    engine.register_handler("mark", lambda ctx, params: marks.append(str(ctx.node.code)))
    return engine


def _variables(engine: ProcessEngine, iid: str) -> dict:
    return engine.runtime.variables_of(iid)


def _events(engine: ProcessEngine, iid: str) -> list[tuple[str, dict]]:
    return [(e.event_name, e.payload) for e in engine.history.events(iid)]


def _decisions(engine: ProcessEngine, iid: str) -> list:
    return engine.history.route_decisions(iid)


# —— 节点图：approve(人工) → charge(出错) → after → ok；出错连线 → retry / give_up ——
def _flow(
    code: str,
    *,
    on_error: str = "fail",
    mappings: dict[str, str] | None = None,
    error_flows: bool = True,
    hooks: dict | None = None,
) -> object:
    builder = (
        FlowBuilder(code)
        .start()
        .user_task("approve", assignee="'u1'")
        .service_task(
            "charge",
            action="half_write",
            on_error=on_error,
            error_mappings=mappings or {},
            **({"hooks": hooks} if hooks else {}),
        )
        .service_task("after", action="mark")
        .end("ok")
        .end("retry")
        .end("give_up")
        .connect("start", "approve")
        .connect("approve", "charge")
        .connect("charge", "after")
        .connect("after", "ok")
    )
    if error_flows:
        builder = builder.flow(  # type: ignore[union-attr]
            "charge", "retry", on_error=True, condition='error.code == "TimeoutError"'
        ).flow("charge", "give_up", on_error=True)
    # 经 registry 构建：hooks 等声明字段落到 Spec 上（基类扩展袋会静默丢弃）
    return builder.build(  # type: ignore[union-attr]
        create_registry(),
        variables=[
            ProcessVariable(name="dirty"),
            ProcessVariable(name="err_code"),
            ProcessVariable(name="failed"),
        ],
    )


def _to_charge(engine: ProcessEngine, code: str) -> str:
    iid = engine.runtime.start_process(code, start_user="u1")
    engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, "u1", comment="同意")
    return iid


# —— route：出错连线 ——


def test_route_rolls_back_partial_writes_and_takes_error_flow():
    engine = _engine()
    engine.repository.deploy(
        _flow("route", on_error="route", mappings={"err_code": "error.code", "failed": "'charge'"})  # type: ignore[arg-type]
    )
    iid = _to_charge(engine, "route")

    assert engine.runtime.get_instance(iid).state == "completed"  # 经 give_up 终点完结
    variables = _variables(engine, iid)
    assert "dirty" not in variables  # handler 的半截写入随出错段回滚
    assert variables["err_code"] == "TimeoutError"  # 原始异常类名作错误码
    assert variables["failed"] == "charge"
    assert engine.runtime.list_incidents() == []  # 被接住的错误不落故障单

    tokens = {t.activity_code: t.state for t in engine.history.tokens(iid)}
    assert tokens["charge"] == "finished"  # 令牌照常完结（时间线配对）
    assert "after" not in tokens  # 普通出边不走

    names = [name for name, _ in _events(engine, iid)]
    assert names.count("node_error_handled") == 1
    handled = next(
        payload for name, payload in _events(engine, iid) if name == "node_error_handled"
    )
    assert handled["activity_code"] == "charge" and handled["on_error"] == "route"
    assert handled["code"] == "TimeoutError" and "io" in handled["message"]
    assert handled["selected"] == ["charge->retry"]  # 条件出错连线命中

    decision = next(
        r for r in _decisions(engine, iid) if r.source_activity == "charge" and r.mode == "on_error"
    )
    assert decision.edges[0] == {
        "flow": "charge->retry",
        "formula": 'error.code == "TimeoutError"',
        "result": "true",
    }
    assert decision.snapshot["error"] == {
        "code": "TimeoutError",
        "message": handled["message"],
        "on_error": "route",
    }
    history = engine.runtime.variable_history(iid, name="err_code")
    assert history[0].source == "node_error_mapping" and history[0].acted_by == "u1"


def test_route_error_flow_catch_all_and_no_match():
    """按码分流：命中的走专属分支、其余走无条件兜底；没有兜底且无一命中＝未接住。"""
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("by_code")
        .start()
        .service_task("pay", action="boom", on_error="route")
        .end("ok")
        .end("retry")
        .end("manual")
        .connect("start", "pay")
        .connect("pay", "ok")
        .flow("pay", "retry", on_error=True, condition='error.code == "TimeoutError"')
        .flow("pay", "manual", on_error=True)
        .build()
    )
    iid = engine.runtime.start_process("by_code", start_user="u1")
    assert engine.runtime.get_instance(iid).state == "completed"
    handled = next(p for n, p in _events(engine, iid) if n == "node_error_handled")
    assert (handled["code"], handled["selected"]) == ("GATEWAY_DOWN", ["pay->manual"])

    engine.repository.deploy(
        FlowBuilder("uncaught")
        .start()
        .user_task("approve", assignee="'u1'")
        .service_task("pay", action="boom", on_error="route", error_mappings={"seen": "error.code"})
        .end("ok")
        .end("retry")
        .connect("start", "approve")
        .connect("approve", "pay")
        .connect("pay", "ok")
        .flow("pay", "retry", on_error=True, condition='error.code == "TimeoutError"')
        .build(variables=[ProcessVariable(name="seen")])
    )
    iid = engine.runtime.start_process("uncaught", start_user="u1")
    with pytest.raises(EngineExecutionError, match="无一命中"):
        engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, "u1")
    assert engine.runtime.get_instance(iid).state == "suspended"  # 按未处置挂起
    incident = engine.runtime.list_incidents(iid)[0]
    assert incident["activity_code"] == "pay" and "无一命中" in incident["message"]
    assert "seen" not in _variables(engine, iid)  # 处置失败整笔回滚：映射不落


# —— continue：忽略并继续 ——


def test_continue_finishes_node_and_follows_normal_flows():
    calls: list[str] = []
    engine = _engine(calls)
    engine.repository.deploy(
        _flow(
            "cont",
            on_error="continue",
            error_flows=False,
            mappings={"failed": "'charge'"},
            hooks={"on_exit": {"handler": "mark"}},
        )  # type: ignore[arg-type]
    )
    iid = _to_charge(engine, "cont")

    assert engine.runtime.get_instance(iid).state == "completed"
    variables = _variables(engine, iid)
    assert "dirty" not in variables and variables["failed"] == "charge"
    tokens = [t.activity_code for t in engine.history.tokens(iid)]
    assert "after" in tokens and "ok" in tokens  # 普通出边照常走
    assert engine.runtime.list_incidents() == []

    handled = next(p for n, p in _events(engine, iid) if n == "node_error_handled")
    assert handled["on_error"] == "continue" and handled["selected"] == []
    modes = [r.mode for r in _decisions(engine, iid) if r.source_activity == "charge"]
    assert modes == ["on_error", "all_match"]  # 处置行 + 随后的普通路由行
    # 节点未正常完成：不跑 charge 的声明式 on_exit（calls 里只有 after 节点自己的动作）
    assert calls == ["after"]


# —— 缺省 fail 不变 ——


def test_default_fail_still_suspends_with_incident():
    engine = _engine()
    engine.repository.deploy(_flow("fail", error_flows=False))  # type: ignore[arg-type]
    iid = engine.runtime.start_process("fail", start_user="u1")
    with pytest.raises(EngineExecutionError):  # 办理命令整笔回滚、错误上抛调用方
        engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, "u1")
    assert engine.runtime.get_instance(iid).state == "suspended"
    incident = engine.runtime.list_incidents(iid)[0]
    assert incident["activity_code"] == "charge"
    assert "dirty" not in _variables(engine, iid)
    assert not any(n == "node_error_handled" for n, _ in _events(engine, iid))


# —— 命令级缓冲复原 ——


def test_handled_error_drops_segment_events_and_deferred_incidents():
    """出错段内发的事件不投 outbox；段内嵌套命令失败留下的延迟故障单作废。"""
    engine = ProcessEngine()

    def noisy(ctx, params) -> None:  # type: ignore[no-untyped-def]
        ctx.emit("payment_executed", {"attempt": 1})
        with suppress(EngineExecutionError):  # 嵌套：首节点即炸，handler 吞掉后抛自己的错
            engine.runtime.start_process("inner_boom", start_user="u1")
        raise NodeError("WRAPPED", "内层启动失败")

    engine.register_handler("noisy", noisy)
    engine.repository.deploy(
        FlowBuilder("inner_boom")
        .start()
        .service_task("x", action="noisy_recursive")
        .end("e")
        .connect("start", "x")
        .connect("x", "e")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("outer")
        .start()
        .service_task("charge", action="noisy", on_error="continue")
        .end("ok")
        .connect("start", "charge")
        .connect("charge", "ok")
        .build()
    )
    iid = engine.runtime.start_process("outer", start_user="u1")
    assert engine.runtime.get_instance(iid).state == "completed"
    assert "payment_executed" not in [n for n, _ in _events(engine, iid)]
    assert engine.runtime.list_incidents() == []  # 嵌套失败不再于提交后补落孤儿故障单


def test_child_first_node_boom_rolls_back_start_leaves_contracted_orphan_incidents():
    """子流程首节点即炸：整笔回滚 + 契约化孤儿故障单（对抗探索判读：合规不改）。

    来源：方法论第二批子流程族探索疑点——发起失败（实例行回滚）后故障单以独立
    事务照落，单实例形态 1 张、子流程形态翻倍成 2 张。判读＝**契约行为**：
    外层孤儿单被 `test_nested_command.py::test_nested_failure_propagated_records_
    single_incident`（「受害实例 + 外层孤儿」两条 open）与 REST 契约
    `test_orphan_incident_skip_is_409_not_500` 明文钉住，manual 07 记载
    resume / retry 可关——宿主修好 handler 后 retry 是文档化恢复路径。
    本测试钉住子流程形态的同一契约（条数＝外层 + 子，各 1），防误「清理」。
    """
    engine = ProcessEngine()

    def boom(ctx, params) -> None:  # type: ignore[no-untyped-def]
        raise RuntimeError("子流程第一步就炸")

    engine.register_handler("boom", boom)
    engine.repository.deploy(
        FlowBuilder("orphan_child")
        .start()
        .service_task("boom_step", "第一步", action="boom")
        .end("e")
        .connect("start", "boom_step")
        .connect("boom_step", "e")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("orphan_parent")
        .start()
        .call_activity("call_child", "调子", process_code="orphan_child")
        .end("ok")
        .connect("start", "call_child")
        .connect("call_child", "ok")
        .build()
    )

    with pytest.raises(EngineExecutionError):
        engine.runtime.start_process("orphan_parent", start_user="u1")

    assert engine.runtime.list_instances() == []  # 整笔回滚：父子实例都不落库
    incidents = engine.runtime.list_incidents()
    assert len(incidents) == 2  # 外层孤儿 + 子侧孤儿（契约形态，manual 07）
    assert all(row["state"] == "open" for row in incidents)


def test_rollback_restores_variable_history_snapshot():
    """出错段回滚后，命令尾不得把「撤销」记成一次反向改动。

    段内的嵌套命令边界会结算变量血缘（把「改前快照」推进到含半截写入的状态）；
    回滚后若不把快照复原，命令尾 diff 会把 DB 里的干净状态记成 dirty 1 → None。
    """
    engine = ProcessEngine()

    def settle_then_fail(ctx, params) -> None:  # type: ignore[no-untyped-def]
        ctx.variables.update({"dirty": 1})
        engine.runtime.variables_of(ctx.instance.id)  # 嵌套只读命令：边界结算
        raise NodeError("AFTER_SETTLE", "结算后才失败")

    engine.register_handler("settle_then_fail", settle_then_fail)
    engine.repository.deploy(
        FlowBuilder("pre")
        .start()
        .assign("pre", mappings={"touched": "1"})
        .service_task("charge", action="settle_then_fail", on_error="continue")
        .end("ok")
        .connect("start", "pre")
        .connect("pre", "charge")
        .connect("charge", "ok")
        .build(
            variables=[
                ProcessVariable(name="touched", type="number"),
                ProcessVariable(name="dirty", type="number"),
            ]
        )
    )
    iid = engine.runtime.start_process("pre", start_user="u1")
    assert engine.runtime.variables_of(iid) == {"touched": 1}
    assert [row.name for row in engine.runtime.variable_history(iid)] == ["touched"]


# —— call_activity：子流程启动期失败 ——


def test_call_activity_startup_failure_is_handled_on_parent():
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("child")
        .start()
        .service_task("c_pay", action="half_write")
        .end("e")
        .connect("start", "c_pay")
        .connect("c_pay", "e")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("parent")
        .start()
        .call_activity(
            "call",
            process_code="child",
            on_error="route",
            error_mappings={"child_err": "error.code"},
        )
        .end("ok")
        .end("manual")
        .connect("start", "call")
        .connect("call", "ok")
        .flow("call", "manual", on_error=True)
        .build(variables=[ProcessVariable(name="child_err")])
    )
    iid = engine.runtime.start_process("parent", start_user="u1")
    assert engine.runtime.get_instance(iid).state == "completed"
    assert _variables(engine, iid)["child_err"] == "TimeoutError"
    with engine.session_factory() as session:
        children = session.scalars(
            select(ProcessInstanceRow).where(ProcessInstanceRow.parent_id == iid)
        ).all()
    assert children == []  # 子实例随出错段回滚，不留痕


# —— 普通路由不见出错连线 ——


def test_error_flows_are_invisible_to_normal_routing():
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("ok_path")
        .start()
        .service_task("charge", action="mark", on_error="route")
        .end("ok")
        .end("fb")
        .connect("start", "charge")
        .connect("charge", "ok")
        .flow("charge", "fb", on_error=True)
        .build()
    )
    iid = engine.runtime.start_process("ok_path", start_user="u1")
    tokens = [t.activity_code for t in engine.history.tokens(iid)]
    assert tokens == ["start", "charge", "ok"]  # 无条件出错连线在节点成功时不走


# —— 校验 ——


def _rules(definition: object) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for issue in validate_definition(definition, create_registry()):
        result.setdefault(issue.rule, []).append(issue.level.value)
    return result


def _half_node(code: str, **fields: object) -> FlowBuilder:
    return (
        FlowBuilder(code)
        .start()
        .service_task("charge", action="half_write", **fields)  # type: ignore[arg-type]
        .end("ok")
        .connect("start", "charge")
        .connect("charge", "ok")
    )


def test_validator_pairs_on_error_with_error_flows():
    rules = _rules(_half_node("no_flow", on_error="route").build())
    assert rules["on_error.route_without_flow"] == ["error"]

    builder = _half_node("cont_flow", on_error="continue").end("fb")
    rules = _rules(builder.flow("charge", "fb", on_error=True).build())
    assert rules["on_error.continue_with_error_flow"] == ["error"]

    rules = _rules(_half_node("unused", error_mappings={"x": "1"}).build())
    assert rules["on_error.mappings_without_handling"] == ["error"]

    builder = _half_node("only_exit", on_error="route").end("fb")
    rules = _rules(builder.flow("charge", "fb", on_error=True, default=True).build())
    assert rules["flow.error.is_default"] == ["error"]
    assert "flow.error.only_exit" not in rules  # ok 出边存在

    builder = (
        FlowBuilder("only_error_exit")
        .start()
        .service_task("charge", action="half_write", on_error="route")
        .end("fb")
        .connect("start", "charge")
    )
    rules = _rules(builder.flow("charge", "fb", on_error=True).build())
    assert rules["flow.error.only_exit"] == ["error"]  # 出错连线是唯一出边

    rules = _rules(
        FlowBuilder("unsupported")
        .start()
        .user_task("t", assignee="'u1'", on_error="continue")
        .end("e")
        .connect("start", "t")
        .connect("t", "e")
        .build()
    )
    assert rules["on_error.kind_unsupported"] == ["error"]

    builder = _half_node("order", on_error="route").end("fb2")
    rules = _rules(
        builder.flow("charge", "fb", on_error=True)  # 无条件在前
        .flow("charge", "fb2", on_error=True, condition='error.code == "X"')
        .build()
    )
    assert rules["flow.error.unconditional_first"] == ["warning"]


def test_error_vocabulary_is_scoped_to_error_positions():
    rules = _rules(
        FlowBuilder("scope")
        .start()
        .service_task(
            "charge", action="half_write", on_error="route", error_mappings={"why": "error.message"}
        )
        .end("ok")
        .end("fb")
        .connect("start", "charge")
        .flow("charge", "ok", condition="error.code == 'X'")  # 普通条件位不可用
        .flow("charge", "fb", on_error=True, condition="error.code == 'X'")  # 出错连线可用
        .build(variables=[ProcessVariable(name="why")])
    )
    assert rules["condition.error_unavailable"] == ["error"]
    assert not any(rule.startswith("error.") for rule in rules)


# —— 模拟故障注入 ——


def test_simulation_fault_injection_follows_on_error():
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("sim")
        .start()
        .service_task(
            "charge", action="mark", on_error="route", error_mappings={"failed": "'charge'"}
        )
        .end("ok")
        .end("fb")
        .connect("start", "charge")
        .connect("charge", "ok")
        .flow("charge", "fb", on_error=True, condition='error.code == "GATEWAY_DOWN"')
        .build(variables=[ProcessVariable(name="failed")])
    )
    report = engine.runtime.simulate(
        "sim",
        controls={"stubs": {"charge": {"$error": {"code": "GATEWAY_DOWN", "message": "网关超时"}}}},
    )
    assert report.final_state == "completed"
    assert report.errors_handled == [
        {
            "node": "charge",
            "on_error": "route",
            "code": "GATEWAY_DOWN",
            "message": "GATEWAY_DOWN: 网关超时",
            "selected": ["charge->fb"],
        }
    ]
    assert report.visited == ["start", "charge", "fb"]
    assert engine.runtime.variables_of(report.instance_id)["failed"] == "charge"


def test_simulation_fault_on_unhandled_node_reports_clearly():
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("sim_plain")
        .start()
        .service_task("charge", action="mark")
        .end("ok")
        .connect("start", "charge")
        .connect("charge", "ok")
        .build()
    )
    with pytest.raises(SimulationFaultError, match="charge"):
        engine.runtime.simulate("sim_plain", controls={"stubs": {"charge": {"$error": {}}}})
    assert hasattr(SimulationFaultError, "status") and SimulationFaultError.status == 422


def test_simulation_fault_shape_is_validated_and_call_activity_supported():
    engine = _engine()
    engine.repository.deploy(FlowBuilder("child").start().end("e").connect("start", "e").build())
    engine.repository.deploy(
        FlowBuilder("parent")
        .start()
        .call_activity("call", process_code="child", on_error="route")
        .end("ok")
        .end("fb")
        .connect("start", "call")
        .connect("call", "ok")
        .flow("call", "fb", on_error=True)
        .build()
    )
    with pytest.raises(ProcedoError, match="故障注入"):
        engine.runtime.simulate("parent", controls={"stubs": {"call": {"$error": {"code": 1}}}})
    report = engine.runtime.simulate(
        "parent",
        controls={"stubs": {"call": {"$error": {"code": "CHILD_DOWN", "message": "起不来"}}}},
    )
    assert report.errors_handled[0]["code"] == "CHILD_DOWN"
    assert report.visited == ["start", "call", "fb"]  # 子实例未建


def test_scenario_asserts_error_branch_with_injected_fault():
    """场景脚本（设计器场景面板 / CLI / pytest 同一份）用桩故障注入验兜底分支。

    完整模拟 Tab 只留等待假设（决策/桩/时钟归场景脚本）——出错分支的 UI 验证入口就是这里。
    """
    engine = _engine()
    engine.repository.deploy(
        FlowBuilder("scenario_err")
        .start()
        .assign("calc", mappings={"total": "amount * 2"})
        .service_task(
            "pay", action="mark", on_error="route", error_mappings={"pay_error": "error.code"}
        )
        .end("ok")
        .end("fallback", outcome="failure")
        .connect("start", "calc")
        .connect("calc", "pay")
        .connect("pay", "ok")
        .flow("pay", "fallback", on_error=True)
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="total", type="number"),
                ProcessVariable(name="pay_error"),
            ]
        )
    )
    scenario = {
        "name": "支付失败兜底",
        "start_user": "u_zhang",
        "variables": {"amount": 21},
        "controls": {"stubs": {"pay": {"$error": {"code": "GATEWAY_DOWN", "message": "网关超时"}}}},
        "steps": [],
        "assertions": [
            {"type": "final_state", "equals": "completed"},
            {"type": "route", "node": "pay", "selected": "pay->fallback"},
            {"type": "variable", "name": "pay_error", "equals": "GATEWAY_DOWN"},
            {"type": "variable", "name": "total", "equals": 42},
        ],
    }
    report = run_scenario(engine, "scenario_err", scenario)
    assert report.ok, report
    assert report.stopped is False


# —— 工作栈回滚复原（2026-12-31 第⑥批 Review 走查发现）——


def test_rollback_discards_queued_route_work_on_route_exit():
    """on_error 段内触发的推进入队后失败回滚：残留工作项不得幽灵激活，外层兄弟项不误删。

    来源：2026-12-31 推进环迭代化（3a0c915）Review 实测对拍——递归版父提交只产生
    err 待办，迭代版把已被 savepoint 回滚的普通出边目标 normal 一并激活。同时
    pay 位于并行扇出前序臂（外层余边 sibling 工作项在栈底），钉住「按 mark 截断
    而非清全栈」的边界。
    """
    from sqlalchemy import select

    from procedo.definitions.builtin import RouteMode
    from procedo.persistence.orm import TaskRow

    engine = ProcessEngine()

    def advance_then_fail(ctx, params) -> None:  # type: ignore[no-untyped-def]
        ctx.complete_and_route()  # 推进压入工作栈（泵内未消费）后抛错
        raise NodeError("BOOM", "fail after advance")

    engine.register_handler("advance_then_fail", advance_then_fail)
    engine.repository.deploy(
        FlowBuilder("err_work_rollback")
        .start("s")
        .branch("fork", route_mode=RouteMode.ALL_MATCH)
        .service_task("pay", action="advance_then_fail", on_error="route")
        .user_task("normal", assignee="'u_normal'")
        .user_task("err", assignee="'u_err'")
        .user_task("sibling", assignee="'u_sibling'")
        .end("e_normal")
        .end("e_err")
        .end("e_sibling")
        .connect("s", "fork")
        .connect("fork", "pay")
        .connect("fork", "sibling")
        .connect("pay", "normal")
        .flow("pay", "err", on_error=True)
        .connect("normal", "e_normal")
        .connect("err", "e_err")
        .connect("sibling", "e_sibling")
        .build()
    )
    iid = engine.runtime.start_process("err_work_rollback", start_user="u1")

    with engine.session_factory() as session:
        rows = session.scalars(select(TaskRow)).all()
    assert sorted((r.activity_code, r.state) for r in rows) == [
        ("err", "ready"),
        ("sibling", "ready"),
    ]
    entered = {
        payload["activity_code"] for name, payload in _events(engine, iid) if name == "node_entered"
    }
    assert "normal" not in entered and {"pay", "err", "sibling"} <= entered


def test_settle_route_work_unwinds_above_mark_on_error(monkeypatch):
    """嵌套链根 settle 中途异常：只截断 mark 之上的残余项，不污染外层链工作项。

    来源：2026-12-31 第⑥批 Review 走查——settle_route_work 泵内循环原先无异常
    清理，若异常被中间层 savepoint 捕获恢复，mark 之上残余项会留给外层泵误消费。
    """
    from types import SimpleNamespace

    from procedo.engine.pipeline import route_work

    outer, inner = object(), object()
    kernel = SimpleNamespace(_route_work=[outer, inner], _draining=True)

    def fail_item(k, s, item):  # type: ignore[no-untyped-def]
        k._route_work.append("leftover")
        raise EngineExecutionError("boom inside settle")

    monkeypatch.setattr(route_work, "_process_item", fail_item)
    with pytest.raises(EngineExecutionError, match="boom inside settle"):
        route_work.settle_route_work(kernel, None, mark=1)  # type: ignore[arg-type]
    assert kernel._route_work == [outer]
    assert kernel._draining is True  # 外层泵状态不被内层 settle 改写
