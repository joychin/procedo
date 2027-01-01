"""撤回重建待办上的驳回必须是一笔干净的领域拒绝（风暴发现，2027-01-01）。

来源：按表引导的随机动作风暴（方法论第二批，tests/suite/test_random_storm_edges.py）
seed=20270106 并行分支世界——撤回重建令牌（手动名单、无来源节点）上 reject 触发
``RejectTargetMissing``（引擎执行错误族）：整笔实例挂起 + 一张**无节点定位**的故障单，
而待办按钮明明列着「驳回」。按下去必须是一笔领域拒绝，宿主看得见、能改按别的动作，
而不是整单挂起等手术。

规则一句话：在撤回重建出来的待办上，办理人发起驳回之后，这笔操作必须被领域异常
拒绝，实例必须保持运行中、不落故障单，待办必须原样还在，之后照常能办结走到结束。

（语义边界：驳回目标 = 显式 target > 节点 reject_target > 来源节点；重建令牌无来源
节点且节点未配置 reject_target 时驳回不可用——「重建待办可驳回到撤回前来源」是另一
个语义决定，未拍板前不做。）
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError


def _engine() -> ProcessEngine:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_reject_target", "撤回后驳回")
        .start()
        .user_task("apply", "申请", assignee="'u_dave'")
        .user_task("review", "复核", assignee="'u_chen'")
        .end("done", "结束")
        .connect("start", "apply")
        .connect("apply", "review")
        .connect("review", "done")
        .build()
    )
    return engine


def test_reject_on_withdraw_rebuilt_task_is_clean_domain_rejection() -> None:
    """撤回重建的待办上驳回：领域拒绝、实例不挂起、无故障单，流程照常走完。"""
    engine = _engine()
    iid = engine.runtime.start_process("wd_reject_target", start_user="u_start")

    apply_task = next(
        t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "apply"
    )
    engine.task.complete(apply_task.id, actor="u_dave")

    agree_row = next(
        row
        for row in engine.history.task_history(iid)
        if row.activity_code == "apply" and row.outcome == "agree"
    )
    revived = engine.task.withdraw(agree_row.task_id, actor="u_dave")
    assert (revived.activity_code, revived.assignee) == ("apply", "u_dave")

    # 该发生的：驳回被领域拒绝
    with pytest.raises(TaskNotAvailableError, match="无可用驳回目标"):
        engine.task.reject(revived.id, actor="u_dave")

    # 不该发生的：实例不挂起、不落故障单，待办原样还在
    assert engine.runtime.get_instance(iid).state == "running"
    assert [inc for inc in engine.runtime.list_incidents() if inc["state"] == "open"] == []
    still_there = next(
        t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "apply"
    )
    assert still_there.id == revived.id

    # 办结照常：重建待办 → 复核 → 结束
    engine.task.complete(revived.id, actor="u_dave")
    review = next(t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "review")
    engine.task.complete(review.id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"
