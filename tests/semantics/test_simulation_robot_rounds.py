"""模拟机器人每轮只办一个待办（全仓 review 2026-12-28 K2）。

修前机器人拿一次 pending 快照连办：第一条办结触发会签出口，on_exit 把同令牌
其余待办 auto_pass 归档（行已删），循环继续用陈旧 id 调 complete → 报「任务
不可办理」，被当作模拟停点提前收束——流程其实健康，报告却显示 running。
"""

from __future__ import annotations

from flowork.api import FlowBuilder, MultiInstance, ProcessEngine


def test_robot_handles_countersign_with_auto_pass() -> None:
    engine = ProcessEngine()
    spec = (
        FlowBuilder("sim_robot")
        .start()
        .user_task(
            "sign",
            assignees=["'u_a'", "'u_b'"],
            multi_instance=MultiInstance(mode="parallel", approve_exit="task.approve_count >= 1"),
        )
        .user_task("after", assignee="'u_c'")
        .end()
        .connect("start", "sign")
        .connect("sign", "after")
        .connect("after", "end")
        .build()
    )
    engine.repository.deploy(spec)
    report = engine.runtime.simulate("sim_robot")
    assert report.final_state == "completed"
    assert not [note for note in report.notes if "模拟停在待办" in note]
    engine.close()
