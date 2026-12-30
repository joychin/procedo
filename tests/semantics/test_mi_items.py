"""多实例子流程按数据展开（``multi_instance.items``）——飞书 aPaaS 对拍第四项。

来源：2026-12-30 对拍飞书「列表循环」确认的唯一真缺口——清单长度不固定，但每一条都要走
同一套步骤（可含审批/等待）且每条单独追踪。现有按人展开（subjects）只对「人」展开；
本批给 ``CallInstanceConfig`` 加 ``items``（CEL 表达式列表，每个须返回数组，按序拼接），
展开/汇聚/聚合机制原样复用，输入映射位注入 ``item``（当前这一条）与 ``index``（序号）。

端到端用离职交接：名下资产数量不固定、每项保管人不同、每项一条独立确认任务、
全部确认后才通知发起人。边界口径（backlog 2026-12-30 增补二）：并行展开、空数组跳过、
数据不去重、非数组/求值错/条数超限＝技术故障。
"""

from __future__ import annotations

import pytest

from procedo.api import (
    EngineConfig,
    EngineExecutionError,
    FlowBuilder,
    ProcessEngine,
    ProcessVariable,
)
from procedo.definitions.validator import InvalidDefinition

_ASSETS = [
    {"code": "laptop", "keeper": "u_k1"},
    {"code": "badge", "keeper": "u_k2"},
    {"code": "card", "keeper": "u_k3"},
    {"code": "keys", "keeper": "u_k4"},
]


def _deploy_child(engine: ProcessEngine, *, assign_first: bool = False) -> None:
    """子流程：保管人确认自己名下的这一项（assignee 读 item 映射进来的 asset.keeper）。"""
    builder = FlowBuilder("handover_child").start()
    if assign_first:
        builder = builder.assign("mark", mappings={"seen": "true"})
    builder = builder.user_task("confirm", assignee="asset.keeper").end("done")
    if assign_first:
        builder = builder.connect("start", "mark").connect("mark", "confirm")
    else:
        builder = builder.connect("start", "confirm")
    engine.repository.deploy(
        builder.connect("confirm", "done").build(
            variables=[
                ProcessVariable(name="asset", type="object"),
                ProcessVariable(name="seq", type="number"),
            ]
            + ([ProcessVariable(name="seen", type="boolean")] if assign_first else [])
        )
    )


def _parent_spec(
    code: str = "handover",
    *,
    items: list[str] | None = None,
    input_mappings: dict[str, str] | None = None,
    notify: bool = True,
    gate: bool = False,
) -> object:
    """gate＝多实例节点前隔一个人工节点（出错时走「挂起+故障单」而不是首节点整笔回滚）。"""
    node_fields: dict[str, object] = {
        "multi_instance": {"items": items if items is not None else ["assets"]},
        "input_mappings": input_mappings
        if input_mappings is not None
        else {"asset": "item", "seq": "index"},
        "output_mappings": {"receipts": "asset.code"},
    }
    builder = FlowBuilder(code).start()
    if gate:
        builder = builder.user_task("submit", assignee="initiator")
    builder = builder.call_activity("each_asset", process_code="handover_child", **node_fields)
    if notify:
        builder = builder.cc_task("notify", recipients=["initiator"])
    builder = builder.end()
    builder = builder.connect("start", "submit" if gate else "each_asset")
    if gate:
        builder = builder.connect("submit", "each_asset")
    if notify:
        builder = builder.connect("each_asset", "notify").connect("notify", "end")
    else:
        builder = builder.connect("each_asset", "end")
    return builder.build(
        variables=[
            ProcessVariable(name="assets", type="list"),
            ProcessVariable(name="receipts", type="list"),
            ProcessVariable(name="asset_count", type="number"),
        ]
    )


def _deploy_parent(engine: ProcessEngine, **kwargs: object) -> None:
    engine.repository.deploy(_parent_spec(**kwargs))  # type: ignore[arg-type]


def _children(engine: ProcessEngine, parent_id: str) -> list:
    return [i for i in engine.history.instances(include_simulated=True) if i.parent_id == parent_id]


def _confirm(engine: ProcessEngine, keeper: str) -> None:
    (task,) = [
        t
        for t in engine.task.list_tasks(assignee=keeper, state="ready")
        if t.activity_code == "confirm"
    ]
    engine.task.complete(task.id, actor=keeper)


# —— 端到端：离职交接逐项资产确认 ——


def test_each_asset_gets_its_own_task_and_parent_waits_for_all() -> None:
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )

    children = _children(engine, instance_id)
    assert len(children) == 4
    # 每个子流程拿到自己的那一条 + 序号；保管人各不相同
    by_seq = {
        engine.runtime.variables_of(c.id)["seq"]: engine.runtime.variables_of(c.id)["asset"]
        for c in children
    }
    assert by_seq == dict(enumerate(_ASSETS))
    assert sorted(
        t.assignee for t in engine.task.list_tasks(state="ready") if t.activity_code == "confirm"
    ) == [
        "u_k1",
        "u_k2",
        "u_k3",
        "u_k4",
    ]

    # 乱序确认三项：父流程仍在等，通知（传阅）还没发
    for keeper in ("u_k3", "u_k1", "u_k4"):
        _confirm(engine, keeper)
    assert engine.runtime.get_instance(instance_id).state == "running"
    assert engine.task.list_cc_tasks(recipient="u_leaver") == []

    _confirm(engine, "u_k2")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    # 结果按数据顺序收回（与确认顺序无关）
    assert engine.runtime.variables_of(instance_id)["receipts"] == [
        "laptop",
        "badge",
        "card",
        "keys",
    ]
    assert len(engine.task.list_cc_tasks(recipient="u_leaver")) == 1  # 全部确认后才通知
    assert all(c.state == "completed" for c in _children(engine, instance_id))
    engine.close()


def test_child_may_write_variables_in_its_start_command() -> None:
    """子流程首个节点是赋值（启动命令内就写新变量）+ 整数映射进来：一切照常。"""
    engine = ProcessEngine()
    _deploy_child(engine, assign_first=True)
    _deploy_parent(engine, notify=False)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS[:1]}
    )
    (child,) = _children(engine, instance_id)
    values = engine.runtime.variables_of(child.id)
    assert values["seq"] == 0 and values["seen"] is True
    assert {row.name for row in engine.runtime.variable_history(child.id)} >= {"seen"}
    engine.close()


def test_automatically_completing_children_are_all_collected() -> None:
    """回归：子流程不含人工节点（创建即跑完）时，结果必须收齐全部条目、按序对齐。

    修前展开是「建一个、激活一个」：首个子实例同步跑完即唤醒父节点做汇聚判定，
    此时兄弟行还没建——父节点被判成「全员结算」，聚合结果只剩第一条，父流程带着
    不完整的结果提前结束（按人 / 按数据两种展开同此；既有用例的子流程都带人工节点
    所以没暴露）。
    """
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("double_child")
        .start()
        .assign("double", mappings={"value": "base * 2"})
        .end()
        .connect("start", "double")
        .connect("double", "end")
        .build(
            variables=[
                ProcessVariable(name="base", type="number"),
                ProcessVariable(name="value", type="number"),
            ]
        )
    )
    engine.repository.deploy(
        FlowBuilder("doubles")
        .start()
        .call_activity(
            "each",
            process_code="double_child",
            multi_instance={"items": ["numbers"]},
            input_mappings={"base": "item"},
            output_mappings={"doubled": "value"},
        )
        .end()
        .connect("start", "each")
        .connect("each", "end")
        .build(
            variables=[
                ProcessVariable(name="numbers", type="list"),
                ProcessVariable(name="doubled", type="list"),
            ]
        )
    )
    instance_id = engine.runtime.start_process(
        "doubles", start_user="u", variables={"numbers": [1, 2, 3]}
    )
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert engine.runtime.variables_of(instance_id)["doubled"] == [2, 4, 6]
    assert len(_children(engine, instance_id)) == 3
    engine.close()


# —— 边界口径 ——


def test_empty_items_skips_the_node() -> None:
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine, notify=False)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": []}
    )
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert _children(engine, instance_id) == []
    assert engine.runtime.variables_of(instance_id)["receipts"] == []
    engine.close()


def test_duplicate_items_are_not_deduplicated() -> None:
    """两条一模一样的明细就是两项（与按人展开不同——人要查重，数据不去重）。"""
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine, notify=False)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": [_ASSETS[0], _ASSETS[0]]}
    )
    assert len(_children(engine, instance_id)) == 2
    assert len(engine.task.list_tasks(assignee="u_k1", state="ready")) == 2
    engine.close()


def test_items_expressions_are_concatenated_in_written_order() -> None:
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(
        engine,
        notify=False,
        items=["[assets[0], assets[1]]", "[assets[2], assets[3]]"],
        input_mappings={"asset": "item"},
    )
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )
    _confirm(engine, "u_k1")
    _confirm(engine, "u_k2")
    _confirm(engine, "u_k3")
    _confirm(engine, "u_k4")
    assert engine.runtime.variables_of(instance_id)["receipts"] == [
        "laptop",
        "badge",
        "card",
        "keys",
    ]
    engine.close()


def test_failed_child_leaves_null_placeholder_at_its_index() -> None:
    """某一条出错，其余照跑；父流程等全部结算后继续，失败位保持 null（下标稳定）。"""
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine, notify=False)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )
    (doomed,) = [
        t
        for t in engine.task.list_tasks(assignee="u_k2", state="ready")
        if t.activity_code == "confirm"
    ]
    engine.runtime.terminate_process(doomed.instance_id, actor="admin")
    for keeper in ("u_k1", "u_k3", "u_k4"):
        _confirm(engine, keeper)
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert engine.runtime.variables_of(instance_id)["receipts"] == ["laptop", None, "card", "keys"]
    engine.close()


@pytest.mark.parametrize(
    ("items", "assets", "fragment"),
    [
        (["asset_count"], {"asset_count": 3}, "须返回数组"),
        (["missing_fn(assets)"], {"assets": _ASSETS}, "求值失败"),
    ],
)
def test_non_array_or_failed_expression_is_technical_fault(
    items: list[str], assets: dict[str, object], fragment: str
) -> None:
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine, notify=False, items=items, input_mappings={})
    # 多实例节点是首节点：发起命令整笔回滚，错误交给发起方（既有命令边界语义）
    with pytest.raises(EngineExecutionError, match=fragment):
        engine.runtime.start_process("handover", start_user="u_leaver", variables=assets)
    assert engine.history.instances() == []

    # 隔一个人工节点再出错：命令回滚、实例挂起 + 故障单指明节点，错误同时交给调用方
    # （既有命令边界语义）；同样不留半个子流程
    _deploy_parent(
        engine, code="handover_gated", notify=False, items=items, input_mappings={}, gate=True
    )
    instance_id = engine.runtime.start_process(
        "handover_gated", start_user="u_leaver", variables=assets
    )
    (task,) = engine.task.list_tasks(instance_id=instance_id, state="ready")
    with pytest.raises(EngineExecutionError, match=fragment):
        engine.task.complete(task.id, actor="u_leaver")
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    (incident,) = engine.runtime.list_incidents(instance_id=instance_id)
    assert fragment in incident["message"] and incident["activity_code"] == "each_asset"
    assert _children(engine, instance_id) == []
    engine.close()


def test_item_count_limit_reuses_max_participants() -> None:
    """条数上限复用 max_participants（同是单节点展开上限）；拒绝而非截断。"""
    engine = ProcessEngine(EngineConfig(max_participants=3))
    _deploy_child(engine)
    _deploy_parent(engine, notify=False, gate=True)
    instance_id = engine.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )
    (task,) = engine.task.list_tasks(instance_id=instance_id, state="ready")
    with pytest.raises(EngineExecutionError, match="超过上限 3"):
        engine.task.complete(task.id, actor="u_leaver")
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    (incident,) = engine.runtime.list_incidents(instance_id=instance_id)
    assert "展开出 4 条，超过上限 3" in incident["message"]
    assert _children(engine, instance_id) == []  # 拒绝而非截断：一条都没开

    # 刚好到上限：放行
    engine2 = ProcessEngine(EngineConfig(max_participants=4))
    _deploy_child(engine2)
    _deploy_parent(engine2, notify=False)
    ok = engine2.runtime.start_process(
        "handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )
    assert len(_children(engine2, ok)) == 4
    engine.close()
    engine2.close()


def test_simulation_drives_item_children() -> None:
    """模拟试跑：机器人经真实任务面办结每条的确认任务，结果照样按序收回。"""
    engine = ProcessEngine()
    _deploy_child(engine)
    _deploy_parent(engine, notify=False)
    report = engine.runtime.simulate("handover", variables={"assets": _ASSETS})
    assert report.final_state == "completed", report.notes
    children = _children(engine, report.instance_id)
    assert len(children) == 4 and all(c.simulated for c in children)
    assert engine.runtime.variables_of(report.instance_id)["receipts"] == [
        "laptop",
        "badge",
        "card",
        "keys",
    ]
    engine.close()


# —— 词汇：item / index 是保留标识符，且只在按数据展开的输入映射里有值 ——


def test_item_and_index_are_reserved_words() -> None:
    engine = ProcessEngine()
    with pytest.raises(InvalidDefinition, match="reserved_name"):
        engine.repository.deploy(
            FlowBuilder("reserved")
            .start()
            .end()
            .connect("start", "end")
            .build(variables=[ProcessVariable(name="index", type="number")])
        )


@pytest.mark.parametrize(
    ("multi_instance", "input_mappings", "rule"),
    [
        ({"subjects": ["'u_a'"]}, {"asset": "item"}, "expression.item_without_items"),
        ({"subjects": ["'u_a'"]}, {"seq": "index"}, "expression.item_without_items"),
        ({"items": ["assets"]}, {"who": "subject"}, "expression.subject_without_mi"),
        ({}, {"seq": "index"}, "expression.item_without_items"),  # 没配展开来源：也没有
    ],
)
def test_per_child_words_require_matching_expand_source(
    multi_instance: dict[str, object], input_mappings: dict[str, str], rule: str
) -> None:
    """按人展开注入 subject、按数据展开注入 item / index——交叉引用是设计期 ERROR
    （修前这类写法裸词静默成 None、复合式运行期才故障）。"""
    engine = ProcessEngine()
    with pytest.raises(InvalidDefinition, match=rule):
        engine.repository.deploy(
            FlowBuilder("crossed")
            .start()
            .call_activity(
                "sub",
                process_code="handover_child",
                multi_instance=multi_instance,
                input_mappings=input_mappings,
            )
            .end()
            .connect("start", "sub")
            .connect("sub", "end")
            .build(variables=[ProcessVariable(name="assets", type="list")])
        )


def test_items_expression_cannot_reference_per_child_words() -> None:
    """items 在展开之前求值（整份数据那一层），引用不到单条数据。"""
    engine = ProcessEngine()
    with pytest.raises(InvalidDefinition, match=r"call_mi\.items\.item_unavailable"):
        _deploy_parent(engine, notify=False, items=["[item]"], input_mappings={})


@pytest.mark.parametrize(
    ("items", "rule"),
    [
        (["owners"], "call_mi.items.variable.unknown"),  # 未声明变量
        (["this is not ;; valid"], "call_mi.items.formula.invalid"),  # 语法错
    ],
)
def test_items_expressions_go_through_static_checks(items: list[str], rule: str) -> None:
    engine = ProcessEngine()
    with pytest.raises(InvalidDefinition, match=rule):
        _deploy_parent(engine, notify=False, items=items, input_mappings={})


@pytest.mark.parametrize(
    ("multi_instance", "rule"),
    [
        ({"subjects": [], "items": []}, "call_mi.source_missing"),
        ({"subjects": ["'u_a'"], "items": ["assets"]}, "call_mi.source_conflict"),
    ],
)
def test_expand_source_exactly_one(multi_instance: dict[str, object], rule: str) -> None:
    engine = ProcessEngine()
    with pytest.raises(InvalidDefinition, match=rule):
        engine.repository.deploy(
            FlowBuilder("source")
            .start()
            .call_activity("sub", process_code="handover_child", multi_instance=multi_instance)
            .end()
            .connect("start", "sub")
            .connect("sub", "end")
            .build(variables=[ProcessVariable(name="assets", type="list")])
        )
