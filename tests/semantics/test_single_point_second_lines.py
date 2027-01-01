"""七条「单点防守」规则各补第二道测试（规则级变异探针 2027-01-01 发现）。

探针做法：把一条业务规则在实现里故意改坏，再跑全量套件。下面七条被改坏时各只有一个测试变红——
那个测试一旦被重构或删除，规则就没人守了。这里每条从**另一个角度**再守一次，断言只看业务可见面：
谁手上有什么任务、按钮有什么、到期时间是否不变、流程还能不能走完。

对应关系（规则 ← 探针编号；括号里是原先唯一的守卫）：

- 协办交回的意见行不可撤回 ← M03；原守卫只覆盖了咨询行
  （`test_withdraw_rejects_consult_opinion_row`）。
- 撤回不牵连并行兄弟分支 ← M07；原守卫是单兄弟场景，未看按钮与汇聚
  （`test_withdraw_preserves_pending_parallel_sibling`）。
- 节点未完结时撤一票，同意数只减一 ← D3；原守卫是并发场景
  （`tests/edge/test_withdraw_race.py`）。
- 撤回重建的待办继承原时限 ← B4；原守卫只断言到期时间非空
  （`test_withdraw_vote_revert_carries_deadline`）。
- 已被认领的任务不能再认领 ← CL2
  （`test_claim_keeps_candidate_links_and_blocks_second_candidate`）。
- 实例暂停期间不能办理任务 ← OP1（`test_paused_blocks_all_task_actions`）。
- 串行会签里转办，席位名单同步换人 ← TR3
  （`test_serial_suffix_rebuild_with_transfer_and_after_completion`）。
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.node import MultiInstance, TaskDeadline
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError


def _open_tasks(engine: ProcessEngine, instance_id: str) -> list[tuple[str, str | None]]:
    """当前待办形状：(节点, 办理人)。"""
    return sorted(
        (t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=instance_id)
    )


def _task_of(engine: ProcessEngine, instance_id: str, assignee: str):
    return next(
        t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == assignee
    )


def _deploy(engine: ProcessEngine, flow: FlowBuilder) -> None:
    engine.repository.deploy(flow.build())


def _serial_engine() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_serial")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("b", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end"),
    )
    return engine, engine.runtime.start_process("sp_serial", start_user="u0")


def _serial_countersign_engine() -> tuple[ProcessEngine, str]:
    """串行会签 甲(u1)→乙(u2)→丙(u3)，后面接一个普通节点，撤回时实例仍在运行。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_serial_cs")
        .start()
        .user_task(
            "cs",
            assignees=["'u1'", "'u2'", "'u3'"],
            multi_instance=MultiInstance(mode="sequential"),
        )
        .user_task("after", assignee="'u5'")
        .end()
        .connect("start", "cs")
        .connect("cs", "after")
        .connect("after", "end"),
    )
    return engine, engine.runtime.start_process("sp_serial_cs", start_user="u0")


def test_withdraw_rejects_assist_opinion_row():
    """协办交回的意见行和咨询行一样不可撤回，且主任务的票数、待办都不受影响。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_assist")
        .start()
        .user_task("review", assignee="'u_a'")
        .end()
        .connect("start", "review")
        .connect("review", "end"),
    )
    instance_id = engine.runtime.start_process("sp_assist", start_user="u0")
    main = _task_of(engine, instance_id, "u_a")
    assist = engine.task.assist(main.id, ["u_h"], actor="u_a")[0]
    engine.task.complete_assist(assist.id, actor="u_h")

    with pytest.raises(TaskNotAvailableError, match="任务类型不符"):
        engine.task.withdraw(assist.id, actor="u_h")

    assert _open_tasks(engine, instance_id) == [("review", "u_a")]
    assert engine.task.list_tasks(instance_id=instance_id)[0].id == main.id


def test_withdraw_keeps_two_pending_siblings_with_buttons_and_join_waits():
    """三条并行分支：撤回其中一条后，另外两条的待办原样在、按钮齐全；汇聚仍等全部分支。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_fork3")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("p1", assignee="'u_p1'")
        .user_task("p2", assignee="'u_p2'")
        .user_task("join", assignee="'u_j'", advance_policy="all")
        .end()
        .connect("start", "a")
        .connect("start", "p1")
        .connect("start", "p2")
        .connect("a", "join")
        .connect("p1", "join")
        .connect("p2", "join")
        .connect("join", "end"),
    )
    instance_id = engine.runtime.start_process("sp_fork3", start_user="u0")
    p1_before = _task_of(engine, instance_id, "u_p1").id
    p2_before = _task_of(engine, instance_id, "u_p2").id
    task_a = _task_of(engine, instance_id, "u_a")
    engine.task.complete(task_a.id, actor="u_a")

    revived = engine.task.withdraw(task_a.id, actor="u_a")

    assert (revived.activity_code, revived.assignee) == ("a", "u_a")
    assert _open_tasks(engine, instance_id) == [("a", "u_a"), ("p1", "u_p1"), ("p2", "u_p2")]
    for who in ("u_p1", "u_p2"):
        task = _task_of(engine, instance_id, who)
        assert task.state == "ready" and "complete" in task.available_actions
    assert _task_of(engine, instance_id, "u_p1").id == p1_before  # 还是原来那张待办
    assert _task_of(engine, instance_id, "u_p2").id == p2_before

    engine.task.complete(revived.id, actor="u_a")
    engine.task.complete(p1_before, actor="u_p1")
    assert _open_tasks(engine, instance_id) == [("p2", "u_p2")]  # 汇聚仍等 p2
    engine.task.complete(p2_before, actor="u_p2")
    assert _open_tasks(engine, instance_id) == [("join", "u_j")]


def test_withdraw_one_vote_in_three_voter_countersign_keeps_others_and_completes():
    """三人并行会签：两人同意后其中一人撤回——另一人的票还在、第三人的待办原样在；
    撤回人重投、第三人投票后节点照常完成（同意数只减了一）。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_cs3")
        .start()
        .user_task(
            "cs",
            assignees=["'v1'", "'v2'", "'v3'"],
            multi_instance=MultiInstance(mode="parallel"),
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end"),
    )
    instance_id = engine.runtime.start_process("sp_cs3", start_user="u0")
    v3_before = _task_of(engine, instance_id, "v3").id
    task_v1 = _task_of(engine, instance_id, "v1")
    engine.task.complete(task_v1.id, actor="v1")
    engine.task.complete(_task_of(engine, instance_id, "v2").id, actor="v2")

    revived = engine.task.withdraw(task_v1.id, actor="v1")

    assert (revived.activity_code, revived.assignee) == ("cs", "v1")
    assert _open_tasks(engine, instance_id) == [("cs", "v1"), ("cs", "v3")]
    assert _task_of(engine, instance_id, "v3").id == v3_before

    engine.task.complete(revived.id, actor="v1")
    engine.task.complete(v3_before, actor="v3")
    assert _open_tasks(engine, instance_id) == []
    assert engine.runtime.get_instance(instance_id).state == "completed"


def test_rebuilt_task_after_withdraw_keeps_the_same_due_time():
    """撤回回来的待办，到期时间和被撤那张一模一样（时限原样带回来，不是重新起算）。"""
    engine = ProcessEngine()
    _deploy(
        engine,
        FlowBuilder("sp_due")
        .start()
        .user_task(
            "cs",
            assignees=["'v1'", "'v2'"],
            multi_instance=MultiInstance(mode="parallel"),
            deadlines=[TaskDeadline(after_minutes=15, action="notify")],
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end"),
    )
    instance_id = engine.runtime.start_process("sp_due", start_user="u0")
    task_v1 = _task_of(engine, instance_id, "v1")
    assert task_v1.due_at is not None
    engine.task.complete(task_v1.id, actor="v1")

    revived = engine.task.withdraw(task_v1.id, actor="v1")

    assert revived.due_at == task_v1.due_at
    assert _task_of(engine, instance_id, "v1").due_at == task_v1.due_at


def test_claim_by_non_assignee_rejected_and_task_unchanged():
    """直接指派给甲的任务，乙来认领被拒并说明「已被甲认领」；任务还是甲那张、按钮不变。"""
    engine, instance_id = _serial_engine()
    task_a = _task_of(engine, instance_id, "u1")
    buttons_before = list(task_a.available_actions)

    with pytest.raises(TaskNotAvailableError, match="已被 u1 认领"):
        engine.task.claim(task_a.id, user="u2")

    assert _open_tasks(engine, instance_id) == [("a", "u1")]
    after = _task_of(engine, instance_id, "u1")
    assert after.id == task_a.id and after.state == "ready"
    assert list(after.available_actions) == buttons_before


def test_paused_instance_shows_no_buttons_and_rejects_with_reason_until_resumed():
    """实例暂停期间：待办上没有按钮、直接调接口被拒并说明原因是「实例已暂停」；恢复后按钮回来、操作可行。"""
    engine, instance_id = _serial_engine()
    engine.runtime.pause_process(instance_id, actor="admin")

    task_a = _task_of(engine, instance_id, "u1")
    assert task_a.available_actions == []
    with pytest.raises(TaskNotAvailableError, match="实例已暂停"):
        engine.task.transfer(task_a.id, to_user="u9", actor="u1")
    assert _open_tasks(engine, instance_id) == [("a", "u1")]

    engine.runtime.resume_process(instance_id, actor="admin")
    assert "transfer" in _task_of(engine, instance_id, "u1").available_actions
    engine.task.transfer(task_a.id, to_user="u9", actor="u1")
    assert _open_tasks(engine, instance_id) == [("a", "u9")]


def test_serial_withdraw_before_transferred_seat_hands_next_task_to_transferee():
    """串行会签 甲→乙→丙，乙把任务转办给丁；此后甲撤回。

    甲重办后下一棒必须是丁，不能是已经转走的乙。
    """
    engine, instance_id = _serial_countersign_engine()
    task_u1 = _task_of(engine, instance_id, "u1")
    engine.task.complete(task_u1.id, actor="u1")
    moved = engine.task.transfer(_task_of(engine, instance_id, "u2").id, to_user="u_d", actor="u2")
    assert _open_tasks(engine, instance_id) == [("cs", "u_d")]

    revived = engine.task.withdraw(task_u1.id, actor="u1")

    assert (revived.activity_code, revived.assignee) == ("cs", "u1")
    assert _open_tasks(engine, instance_id) == [("cs", "u1")]
    engine.task.complete(revived.id, actor="u1")
    assert _open_tasks(engine, instance_id) == [("cs", "u_d")]  # 关键：丁，不是乙
    assert moved.id != _task_of(engine, instance_id, "u_d").id  # 是撤回重建的新待办
