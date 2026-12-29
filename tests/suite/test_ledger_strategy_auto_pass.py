"""账本 oracle 覆盖策略自动通过（多智能体对打 FINDINGS #10，2026-12-28）。

参与者策略命中的席位在**令牌创建时**就计入 ``approve_count``
（``tasks/user_task.py``：``approve_count = len(resolution.skipped)``），归档行
outcome=auto_pass、事件 reason=strategy——不在表决行口径内。``assert_vote_ledger``
旧文案「auto_pass 归档不动计数」只对 exit_reached/node_rejected/admin_finish
成立，漏了 strategy 这一类；对打终局核验里串行会签实例因此判不过。

本测试钉住修正后的口径：表决行 + strategy 自动通过 − 撤票 == 令牌计数。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, MultiInstance, ProcessEngine
from tests.suite.invariants import assert_vote_ledger


def test_vote_ledger_counts_strategy_auto_pass() -> None:
    definition = (
        FlowBuilder("ledger_strategy")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task(
            "b",
            assignees=["'u_a'", "'u_b'"],
            multi_instance=MultiInstance(mode="parallel"),
            auto_pass_participated=True,
        )
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    engine = ProcessEngine()
    engine.repository.deploy(definition)
    instance_id = engine.runtime.start_process("ledger_strategy", start_user="u_s")

    first = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(first.id, actor="u_a")
    waiting = [
        task for task in engine.task.list_tasks(instance_id=instance_id) if task.assignee == "u_b"
    ]
    assert len(waiting) == 1  # u_a 表决过：b 节点策略自动通过，只剩 u_b
    engine.task.complete(waiting[0].id, actor="u_b")

    assert engine.runtime.get_instance(instance_id).state == "completed"
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "b")
    assert (token.approve_count, token.item_count) == (2, 2)
    assert_vote_ledger(engine, instance_id)  # 修前：计数 2 vs 表决行 1 → 红
    engine.close()
