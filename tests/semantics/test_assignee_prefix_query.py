"""待办/已办/分页查询 assignee 的 user: 前缀与裸 id 互认（batch-review-2026-12-31 F-P2-06）。"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine
from procedo.contrib.hostkit import done_list, todo_list


def test_list_tasks_task_history_and_paged_tasks_match_both_assignee_spellings() -> None:
    engine = ProcessEngine()
    try:
        engine.repository.deploy(
            FlowBuilder("assignee_spelling_a")
            .start()
            .user_task("n1", assignee="'user:u1'")
            .end("end")
            .connect("start", "n1")
            .connect("n1", "end")
            .build()
        )
        ia = engine.runtime.start_process("assignee_spelling_a", start_user="boss")

        engine.repository.deploy(
            FlowBuilder("assignee_spelling_b")
            .start()
            .user_task("n1", assignee="'u1'")
            .end("end")
            .connect("start", "n1")
            .connect("n1", "end")
            .build()
        )
        ib = engine.runtime.start_process("assignee_spelling_b", start_user="boss")

        assert {t.instance_id for t in engine.task.list_tasks(assignee="u1")} == {ia, ib}
        assert {t.instance_id for t in engine.task.list_tasks(assignee="user:u1")} == {ia, ib}
        assert {i.instance_id for i in todo_list(engine, "u1")} == {ia, ib}

        unclaimed = engine.task.list_tasks(assignee="")
        assert all(t.assignee == "" for t in unclaimed)

        ta = next(t for t in engine.task.list_tasks(instance_id=ia) if t.activity_code == "n1")
        tb = next(t for t in engine.task.list_tasks(instance_id=ib) if t.activity_code == "n1")
        engine.task.complete(ta.id, actor="user:u1")
        engine.task.complete(tb.id, actor="u1")

        assert {h.instance_id for h in engine.history.task_history(assignee="u1")} >= {ia, ib}
        assert {h.instance_id for h in engine.history.task_history(assignee="user:u1")} >= {ia, ib}
        assert {d.instance_id for d in done_list(engine, "u1")} >= {ia, ib}

        page_bare = engine.history.paged_tasks(assignee="u1", limit=50)
        page_pref = engine.history.paged_tasks(assignee="user:u1", limit=50)
        assert {i.instance_id for i in page_bare.items} == {ia, ib}
        assert {i.instance_id for i in page_pref.items} == {ia, ib}
    finally:
        engine.close()
