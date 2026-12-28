"""已办按人查询取最近（全仓 review 2026-12-28 B13）。

修前 `task_history` 只在「instance_id 与 assignee 都不给」时降序；只给 assignee
时升序 + `limit` 截断——按人查「我办过的」拿到的永远是最旧的 N 条，REST
`/v2/tasks/history/search` 的 200 条硬顶因此隐藏最近记录。
"""

from __future__ import annotations

from flowork.api import FlowBuilder, ProcessEngine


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
