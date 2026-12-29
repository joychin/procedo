"""协办收口按主任务链（root）而非整令牌（全仓 review 2026-12-28 K1）。

并签 A/B 同令牌：B 发起协办后，A 办结会扫描整个令牌的 assist 行——把 B 的
协办也归档成 assist_cancel，B 的受托人随后 complete_assist 报「任务不可操作」。
协办属于发起它的那条主任务链（root_task_id），收口只能扫本链。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, MultiInstance, ProcessEngine


def test_countersign_complete_keeps_other_root_assist() -> None:
    engine = ProcessEngine()
    spec = (
        FlowBuilder("assist_root")
        .start()
        .user_task(
            "sign",
            assignees=["'u_a'", "'u_b'"],
            multi_instance=MultiInstance(mode="parallel"),
        )
        .end()
        .connect("start", "sign")
        .connect("sign", "end")
        .build()
    )
    engine.repository.deploy(spec)
    instance_id = engine.runtime.start_process("assist_root", start_user="u_s")
    tasks = {task.assignee: task for task in engine.task.list_tasks(instance_id=instance_id)}

    engine.task.assist(tasks["u_b"].id, ["u_x"], actor="u_b")
    engine.task.complete(tasks["u_a"].id, actor="u_a")

    # B 链的协办不被 A 的办结收口
    pending = engine.task.list_tasks(assignee="u_x")
    assert [(task.activity_code, task.task_type) for task in pending] == [("sign", "assist")]

    # B 本人办结后才收口
    engine.task.complete(tasks["u_b"].id, actor="u_b")
    assert engine.task.list_tasks(assignee="u_x") == []
    engine.close()
