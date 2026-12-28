"""历史取数上限参数化 + 双实例清单 API 合并（第三十二轮）。

- ``trace_instance`` 此前内嵌 200 硬顶（events/task_history 各自默认 200），
  长实例的流转轨迹被静默截断；现 limit 参数化（缺省 None＝全量），
  底层 events / task_history 的 limit 也支持 None。
- ``runtime.list_instances`` 与 ``history.instances`` 两套过滤/排序口径
  （前者无分页、无 id 次键）是漂移源头；现前者改为历史面的薄别名，
  major/revision 过滤并入历史面。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from flowork.api import EngineConfig, FlowBuilder, ProcessEngine
from flowork.persistence.orm import EventOutboxRow, TaskHistoryRow

FIXED = datetime(2026, 1, 1, 9, 0, 0)


def _flow(code: str = "hist_limits", *, name: str = "v1") -> object:
    return (
        FlowBuilder(code, name)
        .start()
        .user_task("a", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )


def _seed_rows(engine: ProcessEngine, iid: str, count: int = 205) -> None:
    with engine.session_factory() as session, session.begin():
        for i in range(count):
            session.add(
                EventOutboxRow(
                    id=f"{i:016x}0000000000",
                    event_name="custom_evt",
                    instance_id=iid,
                    payload={"i": i},
                    occurred_at=FIXED + timedelta(seconds=i),
                )
            )
            session.add(
                TaskHistoryRow(
                    id=f"{i:016x}0000000001",
                    task_id=f"t{i}",
                    instance_id=iid,
                    token_id="tok",
                    activity_code="a",
                    name="节点",
                    assignee="u_a",
                    task_type="approval",
                    outcome="agree",
                    comment="",
                    context_payload={},
                    acted_by="u_a",
                    created_at=FIXED + timedelta(seconds=i),
                )
            )


def test_trace_and_history_limits_are_parameterized() -> None:
    engine = ProcessEngine(EngineConfig(now=lambda: FIXED))
    engine.repository.deploy(_flow())
    iid = engine.runtime.start_process("hist_limits", start_user="u_a")
    _seed_rows(engine, iid)

    # 默认仍 200（既有调用语义不变）；limit=None 取全量
    assert len(engine.history.events(iid)) == 200
    assert len(engine.history.events(iid, limit=None)) >= 205
    assert len(engine.history.task_history(instance_id=iid)) == 200
    assert len(engine.history.task_history(instance_id=iid, limit=None)) >= 205

    # 轨迹缺省全量（修前各自 200 硬顶：长实例静默截断）
    trace = engine.history.trace_instance(iid)
    assert sum(1 for e in trace if e.kind == "task") >= 205
    assert sum(1 for e in trace if e.kind == "event") >= 205
    # 显式 limit 对每类来源生效
    limited = engine.history.trace_instance(iid, limit=5)
    assert sum(1 for e in limited if e.kind == "task") == 5
    assert sum(1 for e in limited if e.kind == "event") == 5
    engine.close()


def test_runtime_list_instances_is_alias_of_history_instances() -> None:
    engine = ProcessEngine(EngineConfig(now=lambda: FIXED))
    engine.repository.deploy(_flow(name="v1"))
    first = engine.runtime.start_process("hist_limits", start_user="u_a")
    engine.repository.deploy(_flow(name="v2"))  # revision 2
    second = engine.runtime.start_process("hist_limits", start_user="u_a")

    assert engine.runtime.list_instances() == engine.history.instances(limit=None)
    # major/revision 过滤并入历史面，两个入口同义
    assert [i.id for i in engine.history.instances(major=1, revision=1, limit=None)] == [first]
    assert [i.id for i in engine.history.instances(revision=2, limit=None)] == [second]
    assert [i.id for i in engine.runtime.list_instances(major=1, revision=1)] == [first]
    assert engine.runtime.list_instances(major=99) == []
    engine.close()
