"""任务动作入口防线的六处缺口（2027-01-01 agent 进程内对抗探索发现、逐条复核后修复）。

来源：按《引擎测试方法论》「还没列出来的规则怎么找」，由无上下文的 agent 扮演操作者在进程内
探索，产出疑点；主智能体逐条实跑复核为真缺陷后修复。六条：

1. 空目标 / 空名单造出无人能认领的待办（转办 / 加签 / 协办 / 咨询入口未校验）；
2. 咨询未交回时协办交回被误拦（动作表列着「交回协办」，点必报错）；
3. 转办把会签一席并给本节点已有席位的人 → 一人两票；撤回两票只补一席、出口不可达挂起；
4. 驳回给不存在的目标抛裸 AssertionError（不是领域异常，宿主无法映射 4xx）；
5. 直派任务的动作表列出永远点不通的「取消认领」；
6. 超时自动通过换棒后，下一棒没有时限（触发换棒的定时 Job 已归档，没有旧 Job 可承接）。

另有两条同批探索发现、由用户拍板后补齐：
7. 暂停恢复后定时任务顺延了、待办上显示的到期时刻没跟着动（拍板：跟着顺延）；
8. 会签的「不同意出口」进入节点即成立时令牌标 reject 却走正常出线（拍板：像驳回一样退回）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from procedo.api import FlowBuilder, ProcessEngine
from procedo.definitions.definition import ProcessVariable
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.config import EngineConfig
from procedo.errors import ProcedoError, TaskNotAvailableError


class _Clock:
    def __init__(self) -> None:
        self.t = datetime(2027, 1, 1, 9, 0)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, minutes: int) -> None:
        self.t += timedelta(minutes=minutes)


def _serial() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("fd_serial")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("b", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    return engine, engine.runtime.start_process("fd_serial", start_user="u0")


def _task_of(engine: ProcessEngine, instance_id: str, assignee: str):
    return next(
        t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == assignee
    )


def test_blank_target_and_blank_lists_are_rejected_at_entry() -> None:
    """空目标 / 空名单必须在入口被拒，不能造出一条无人能认领的待办。"""
    engine, instance_id = _serial()
    task = _task_of(engine, instance_id, "u1")

    with pytest.raises(TaskNotAvailableError, match="转办目标"):
        engine.task.transfer(task.id, to_user="", actor="u1")
    with pytest.raises(TaskNotAvailableError, match="转办目标"):
        engine.task.transfer(task.id, to_user="  ", actor="u1")
    with pytest.raises(TaskNotAvailableError, match="加签名单"):
        engine.task.add_countersigner(task.id, [""], actor="u1")
    with pytest.raises(TaskNotAvailableError, match="协办名单"):
        engine.task.assist(task.id, [" "], actor="u1")
    with pytest.raises(TaskNotAvailableError, match="咨询名单"):
        engine.task.consult(task.id, [], actor="u1")

    # 一条都没建出来：原待办原样，池里没有空的「假候选任务」
    assert [
        (t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=instance_id)
    ] == [("a", "u1")]


def test_assist_opinion_return_is_not_blocked_by_open_consult() -> None:
    """咨询未交回只挂起主任务；协办交回属于「交回意见」，不该被拦。"""
    engine, instance_id = _serial()
    main = _task_of(engine, instance_id, "u1")
    assist = engine.task.assist(main.id, ["u_helper"], actor="u1")[0]
    consult = engine.task.consult(main.id, ["u_lawyer"], actor="u1")[0]

    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(main.id, actor="u1")  # 主任务确实被挂起
    engine.task.complete_assist(assist.id, actor="u_helper")  # 协办交回不受影响
    rows = [h for h in engine.history.task_history(instance_id) if h.task_type == "assist"]
    assert [r.outcome for r in rows] == ["assist"]

    engine.task.complete_consult(consult.id, actor="u_lawyer")
    engine.task.complete(main.id, actor="u1")
    assert engine.runtime.get_instance(instance_id).state == "running"


def test_transfer_to_existing_countersign_seat_is_rejected() -> None:
    """会签一席一人：不能把一席转给本节点上正在办或已投票的人（否则一人两票）。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("fd_cs")
        .start()
        .user_task("cs", assignees=["'a'", "'b'"], multi_instance=MultiInstance(mode="parallel"))
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("fd_cs", start_user="u0")
    task_a = _task_of(engine, instance_id, "a")

    with pytest.raises(TaskNotAvailableError, match=r"已在.*节点"):
        engine.task.transfer(task_a.id, to_user="b", actor="a")
    with pytest.raises(TaskNotAvailableError, match="本人"):
        engine.task.transfer(task_a.id, to_user="a", actor="a")

    assert sorted(t.assignee for t in engine.task.list_tasks(instance_id=instance_id)) == ["a", "b"]


def test_reject_unknown_target_raises_domain_error() -> None:
    """驳回目标不存在属于领域拒绝，必须抛 ProcedoError 族，不能漏出 AssertionError。"""
    engine, instance_id = _serial()
    engine.task.complete(_task_of(engine, instance_id, "u1").id, actor="u1")
    task_b = _task_of(engine, instance_id, "u2")

    with pytest.raises(ProcedoError, match="驳回目标节点不存在"):
        engine.task.reject(task_b.id, actor="u2", target="no-such-node")
    assert engine.task.list_tasks(instance_id=instance_id)[0].id == task_b.id  # 回滚干净


def test_direct_assigned_task_hides_unclaim_button_but_claimed_candidate_keeps_it() -> None:
    """动作表只说现在能做的事：直派任务没有候选池，不列「取消认领」；认领后的候选任务照列。"""
    engine, instance_id = _serial()
    assert "complete" in _task_of(engine, instance_id, "u1").available_actions
    assert "unclaim" not in _task_of(engine, instance_id, "u1").available_actions

    candidate = ProcessEngine()
    candidate.repository.deploy(
        FlowBuilder("fd_cand")
        .start()
        .user_task("pick", candidate_users=["'u_bob'"])
        .end()
        .connect("start", "pick")
        .connect("pick", "end")
        .build()
    )
    iid = candidate.runtime.start_process("fd_cand", start_user="u0")
    task = candidate.task.list_tasks(instance_id=iid)[0]
    candidate.task.claim(task.id, user="u_bob")
    claimed = candidate.task.list_tasks(instance_id=iid)[0]
    assert "unclaim" in claimed.available_actions


def test_auto_approve_handoff_gives_next_seat_a_fresh_deadline_window() -> None:
    """串行会签的节点级时限：超时自动通过换棒后，下一棒要重新起一份时限窗口。"""
    clock = _Clock()
    engine = ProcessEngine(EngineConfig(now=clock))
    engine.repository.deploy(
        FlowBuilder("fd_seq_deadline")
        .start()
        .user_task(
            "cs",
            assignees=["'a'", "'b'", "'c'"],
            multi_instance=MultiInstance(mode="sequential"),
            deadlines=[{"after_minutes": 30, "action": "auto_approve"}],
        )
        .user_task("after", assignee="'z'")
        .end()
        .connect("start", "cs")
        .connect("cs", "after")
        .connect("after", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("fd_seq_deadline", start_user="u0")
    first = engine.task.list_tasks(instance_id=instance_id)[0]
    assert first.assignee == "a" and first.due_at is not None

    clock.advance(31)
    engine.jobs.tick()  # a 超时自动通过 → 换棒给 b
    second = engine.task.list_tasks(instance_id=instance_id)[0]
    assert second.assignee == "b"
    assert second.due_at == clock.t + timedelta(minutes=30)  # b 有自己的时限窗口

    clock.advance(31)
    engine.jobs.tick()  # b 超时自动通过 → 换棒给 c
    third = engine.task.list_tasks(instance_id=instance_id)[0]
    assert third.assignee == "c" and third.due_at == clock.t + timedelta(minutes=30)

    clock.advance(31)
    engine.jobs.tick()  # c 超时自动通过 → 三票齐全，会签节点完成，轮到下一节点 z
    after_task = engine.task.list_tasks(instance_id=instance_id)[0]
    assert after_task.assignee == "z"
    engine.task.complete(after_task.id, actor="z")
    assert engine.runtime.get_instance(instance_id).state == "completed"


def test_resume_shifts_task_due_at_by_paused_minutes() -> None:
    """暂停恢复后，待办上显示的到期时刻跟着定时任务一起顺延（倒计时与实际提醒一致）。"""
    clock = _Clock()
    engine = ProcessEngine(EngineConfig(now=clock))
    engine.repository.deploy(
        FlowBuilder("fd_due")
        .start()
        .user_task("t", assignee="'u1'", deadlines=[{"after_minutes": 30, "action": "notify"}])
        .end()
        .connect("start", "t")
        .connect("t", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("fd_due", start_user="u0")
    first = engine.task.list_tasks(instance_id=instance_id)[0]
    assert first.due_at == datetime(2027, 1, 1, 9, 30)

    clock.advance(10)  # 09:10 暂停
    engine.runtime.pause_process(instance_id, actor="ops", reason="演练")
    clock.advance(40)  # 09:50 恢复，暂停了 40 分钟
    engine.runtime.resume_process(instance_id, actor="ops")

    shifted = engine.task.list_tasks(instance_id=instance_id)[0]
    assert shifted.due_at == datetime(2027, 1, 1, 10, 10)  # 与定时任务同一顺延口径

    clock.advance(19)  # 10:09 还没到点
    engine.jobs.tick()
    assert "timeout_warned" not in [e.event_name for e in engine.history.events(instance_id)]
    clock.advance(2)  # 10:11 到点提醒
    engine.jobs.tick()
    assert "timeout_warned" in [e.event_name for e in engine.history.events(instance_id)]


def test_disapprove_exit_met_on_entry_routes_back_to_reject_target() -> None:
    """会签的否决条件一进门就成立（变量驱动）：按驳回处理，退回驳回目标而不是照常往下走。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("fd_entry_reject")
        .start()
        .user_task("apply", assignee="'u_app'")
        .user_task(
            "review",
            assignees=["'r1'", "'r2'"],
            multi_instance=MultiInstance(mode="parallel", disapprove_exit="amount >= 1000"),
            reject_target="apply",
        )
        .user_task("after", assignee="'z'")
        .end()
        .connect("start", "apply")
        .connect("apply", "review")
        .connect("review", "after")
        .connect("after", "end")
        .build(variables=[ProcessVariable(name="amount", type="number")])
    )
    instance_id = engine.runtime.start_process(
        "fd_entry_reject", start_user="u_app", variables={"amount": 5000}
    )
    engine.task.complete(engine.task.list_tasks(instance_id=instance_id)[0].id, actor="u_app")

    # 退回 apply 重办；正常出线后的 after 没有被激活
    tasks = engine.task.list_tasks(instance_id=instance_id)
    assert [(t.activity_code, t.assignee) for t in tasks] == [("apply", "u_app")]
    review_token = next(
        t for t in engine.history.tokens(instance_id) if t.activity_code == "review"
    )
    assert review_token.approval_exit == "reject"
