"""撤回/驳回取消下游 `call_activity` 令牌要级联子实例（全仓 review 2026-12-28 K5）。

子实例是父令牌等待的对外事实。修前 `cancel_token` 只把父令牌置 cancelled：
子实例继续 running、待办仍在办，父侧重入审批后又起一个新子实例——旧子成孤儿
（外部动作重复/脏待办）。修法：撤回/驳回的取消路径按 `parent_token_id` 结算
未完结子实例（整棵子树，子先父后）。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine


def test_withdraw_cancels_running_child_instance() -> None:
    """T15：未完结 call_activity 随上游撤回级联终止子实例。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("k5_child")
        .start()
        .user_task("review", assignee="'u_worker'")
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("k5_parent")
        .start()
        .user_task("submit", assignee="'u_m'")
        .call_activity("sub", process_code="k5_child")
        .end()
        .connect("start", "submit")
        .connect("submit", "sub")
        .connect("sub", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("k5_parent", start_user="u_s")
    submit = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(submit.id, actor="u_m")

    children = [
        row
        for row in engine.history.instances(include_simulated=True)
        if row.parent_id == instance_id
    ]
    assert [row.state for row in children] == ["running"]

    engine.task.withdraw(submit.id, actor="u_m")

    children = [
        row
        for row in engine.history.instances(include_simulated=True)
        if row.parent_id == instance_id
    ]
    assert [row.state for row in children] == ["cancelled"]
    assert engine.task.list_tasks(assignee="u_worker") == []
    # 父侧回到 submit 待办（撤回语义不变），可以重新走
    assert engine.task.list_tasks(instance_id=instance_id)[0].assignee == "u_m"
    engine.close()
