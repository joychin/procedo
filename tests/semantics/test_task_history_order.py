"""已办按人查询取最近（全仓 review 2026-12-28 B13）。

修前 `task_history` 只在「instance_id 与 assignee 都不给」时降序；只给 assignee
时升序 + `limit` 截断——按人查「我办过的」拿到的永远是最旧的 N 条，REST
`/v2/tasks/history/search` 的 200 条硬顶因此隐藏最近记录。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine


def test_task_history_assignee_is_newest_first() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("hist_order")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("b", assignee="'u_a'")
        .user_task("c", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "c")
        .connect("c", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("hist_order", start_user="u_a")
    for _ in range(3):
        task = engine.task.list_tasks(instance_id=instance_id)[0]
        engine.task.complete(task.id, actor="u_a")

    rows = engine.history.task_history(assignee="u_a", limit=2)
    assert [row.activity_code for row in rows] == ["c", "b"]
    # 实例维度保持 asc（时间线可读）
    instance_rows = engine.history.task_history(instance_id=instance_id)
    assert [row.activity_code for row in instance_rows] == ["a", "b", "c"]
    engine.close()


def test_same_timestamp_rows_break_ties_in_key_direction() -> None:
    """同刻行按 id 降序（与降序主键同向）；修前升序次键与主键相反（2026-12-28
    修复后复查 K4-T）——分页稳定性不受影响，只是同刻行内的先后不再是时序。"""
    from datetime import datetime

    from procedo.api import EngineConfig

    fixed = datetime(2026, 1, 1, 9, 0, 0)
    engine = ProcessEngine(EngineConfig(now=lambda: fixed))
    engine.repository.deploy(
        FlowBuilder("tie_order")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("b", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    ids = [engine.runtime.start_process("tie_order", start_user="u_a") for _ in range(2)]
    rows = engine.history.instances()
    assert {row.id for row in rows} == set(ids)
    assert [row.id for row in rows] == sorted(ids, reverse=True)

    first = engine.task.list_tasks(instance_id=ids[0])[0]
    engine.task.complete(first.id, actor="u_a")
    second = engine.task.list_tasks(instance_id=ids[0])[0]
    engine.task.complete(second.id, actor="u_a")
    # 历史行 created_at 统一走引擎时钟（第三十二轮修掉列默认墙钟）：冻结钟下同刻
    rows = engine.history.task_history(instance_id=ids[0])
    assert {row.created_at for row in rows} == {fixed}
    # 同刻行仍保插入序：历史行 id 改为可排序串（与事件 id 同型），uuid4 次键会随机
    assert [row.activity_code for row in rows] == ["a", "b"]
    page = engine.history.paged_tasks(assignee="u_a")
    assert len(page.items) == 2
    assert [row.id for row in page.items] == sorted([row.id for row in page.items], reverse=True)
    engine.close()


def test_variable_history_timestamps_follow_engine_clock() -> None:
    """变量血缘行同样走引擎时钟（修前列默认墙钟：冻结钟下与命令时刻分叉）。"""
    from datetime import datetime

    from procedo.api import EngineConfig, ProcessVariable

    fixed = datetime(2026, 1, 1, 9, 0, 0)
    engine = ProcessEngine(EngineConfig(now=lambda: fixed))
    engine.repository.deploy(
        FlowBuilder("varclock")
        .start()
        .user_task("a", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="x", type="number")])
    )
    iid = engine.runtime.start_process("varclock", start_user="u_a", variables={"x": 1})
    engine.runtime.update_variables(iid, {"x": 2}, actor="u_a")
    rows = engine.runtime.variable_history(iid)
    assert rows  # 至少有 x: 1->2 一条
    assert {datetime.fromisoformat(row.created_at) for row in rows} == {fixed}
    # 同刻行倒序：后写的那笔在前（血缘 id 可排序 + 查询补 id 次键）
    assert rows[0].name == "x" and rows[0].new_value == 2
    engine.close()
