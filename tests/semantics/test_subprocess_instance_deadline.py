"""子实例的实例级时限与直发实例同权（对抗探索发现，2027-01-01）。

来源：方法论第二批「子流程族」进程内对抗探索——实例级 deadline（定义顶层
``deadline``）只在 ``start_process`` 路径物化，经 ``call_activity`` 调起的子实例
（单个 / 按数据展开多实例）创建时零处理：``deadline_at`` 不物化、timer job 不建，
子实例永不超时、父无限等待，无 WARNING、无事件留痕。

规则一句话：在子定义声明了实例级时限的情况下，父流程把它调起之后，时限必须
照常物化（子实例带 deadline_at、timer job 在册）并在到点按策略收口子实例，
父流程随后照常继续——「同一份定义直接发起有时限、被调起就没时限」不成立。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import InstanceDeadline, ProcessVariable
from procedo.engine.pipeline.config import EngineConfig
from procedo.engine.pipeline.engine import ProcessEngine


class FakeClock:
    def __init__(self) -> None:
        self.value = datetime(2027, 1, 1, 9, 0, 0)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, minutes: int) -> None:
        self.value += timedelta(minutes=minutes)


def _child_definition(strategy: str = "terminate"):
    return (
        FlowBuilder("sd_timed_child", "子流程·带实例时限")
        .start()
        .user_task("hold", "滞留节点", assignee="'u_dev_wu'")
        .end("child_end", "子流程结束")
        .connect("start", "hold")
        .connect("hold", "child_end")
        .build()
        .model_copy(update={"deadline": InstanceDeadline(after_minutes=60, strategy=strategy)})
    )


def _instances_of(engine: ProcessEngine, parent_id: str):
    return [
        row
        for row in engine.history.instances(include_simulated=True)
        if row.parent_id == parent_id
    ]


def test_call_activity_child_materializes_instance_deadline() -> None:
    """单个子实例：时限物化、到点收口子实例、父流程照常继续。"""
    clock = FakeClock()
    engine = ProcessEngine(EngineConfig(now=clock))
    engine.repository.deploy(_child_definition())
    engine.repository.deploy(
        FlowBuilder("sd_timed_parent", "父流程")
        .start()
        .call_activity("sub", "子流程", process_code="sd_timed_child")
        .end("done", "结束")
        .connect("start", "sub")
        .connect("sub", "done")
        .build()
    )
    parent = engine.runtime.start_process("sd_timed_parent", start_user="u_start")

    (child,) = _instances_of(engine, parent)
    assert child.state == "running"
    # 没到点不收口（时限在册但未兑现）
    assert engine.runtime.get_instance(child.id).state == "running"

    clock.advance(70)
    engine.jobs.tick()

    # 到点收口子实例；父侧「结算=终态」，随后照常走完
    assert engine.runtime.get_instance(child.id).state == "terminated"
    assert engine.runtime.get_instance(parent).state == "completed"


def test_mi_children_materialize_instance_deadline_each() -> None:
    """按数据展开的每个子实例：时限各自物化、各自到点收口，父流程随后继续。"""
    clock = FakeClock()
    engine = ProcessEngine(EngineConfig(now=clock))
    engine.repository.deploy(_child_definition())
    engine.repository.deploy(
        FlowBuilder("sd_timed_mi_parent", "父流程·按数据展开")
        .start()
        .call_activity(
            "each",
            "逐项确认",
            process_code="sd_timed_child",
            multi_instance={"items": ["assets"]},
        )
        .end("done", "结束")
        .connect("start", "each")
        .connect("each", "done")
        .build(variables=[ProcessVariable(name="assets", type="list")])
    )
    parent = engine.runtime.start_process(
        "sd_timed_mi_parent",
        start_user="u_start",
        variables={"assets": [{"code": "x"}, {"code": "y"}]},
    )

    children = _instances_of(engine, parent)
    assert len(children) == 2
    assert all(child.state == "running" for child in children)  # 没到点不收口

    clock.advance(70)
    engine.jobs.tick()

    assert [engine.runtime.get_instance(c.id).state for c in children] == [
        "terminated",
        "terminated",
    ]
    assert engine.runtime.get_instance(parent).state == "completed"
