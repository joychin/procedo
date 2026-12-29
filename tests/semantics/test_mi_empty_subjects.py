"""多实例子流程空集合先于 completion 求值短路（全仓 review 2026-12-28 K6）。

模块契约：subjects 求值空＝节点立即完成（Zeebe skip 语义）。修前 total=0 时先算
completion 公式：`child_completed >= 1` 恒假 → 永远返回未完成；没有子实例可再
唤醒、节点又不 owns_pending_tasks，实例永久 running 且无故障单。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine


def _deploy_child(engine: ProcessEngine) -> None:
    engine.repository.deploy(
        FlowBuilder("mi_empty_child")
        .start()
        .user_task("review", assignee="'u_worker'")
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )


def test_empty_subjects_with_completion_formula_finishes() -> None:
    engine = ProcessEngine()
    _deploy_child(engine)
    engine.repository.deploy(
        FlowBuilder("mi_empty")
        .start()
        .call_activity(
            "sub",
            process_code="mi_empty_child",
            multi_instance={
                "subjects": ["prev_task.assignee"],  # 首节点前查无 → 空集合
                "completion": "child_completed >= 1",
            },
        )
        .end()
        .connect("start", "sub")
        .connect("sub", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("mi_empty", start_user="u_s")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert engine.runtime.list_incidents(instance_id) == []
    engine.close()
