"""撤回规则的三个测试盲区（把规则改坏后全量套件仍全绿，2027-01-01 发现）。

做法：把一条已拍板的业务规则在实现里故意改坏一处，再跑全量套件；全绿说明没有测试守这条规则。
下面三条的引擎实现本身都是对的，缺的是守住规则的测试：

- 撤回不丢变量：改坏成「撤回时清空实例变量」后全绿。手册 06-tasks.md §withdraw 承诺
  「变量快照不回滚，重跑读取当前实例变量」。
- 串行会签加签后席位名单补人：改坏成「加签后不补 ``serial_roster``」后全绿。实跑后果是撤回重办时
  加签进来的人被跳过、节点直接结束（加签 × 串行会签 × 撤回 这一组合此前无用例）。
- 流程已完结后不可撤回：把撤回自己的那道「实例已终态」检查删掉后全绿——行为没坏，是因为引擎核心
  另有一道通用防线（终态实例不许激活节点）兜着，但撤回自己的检查和提示语此前没有测试守。

断言只看用户看得见的东西：谁手上有什么任务、变量是什么、下游节点实际读到了什么。
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError


def _open_tasks(engine: ProcessEngine, instance_id: str) -> list[tuple[str, str | None]]:
    """当前待办形状：(节点, 办理人)，按此排序——业务侧看见的「谁手上有什么任务」。"""
    return sorted(
        (t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=instance_id)
    )


def test_withdraw_keeps_variables_and_rerun_reads_latest():
    """撤回前后实例变量原样保留；重办后下游重跑读到的是最新值，不是旧快照。"""
    seen: list[dict[str, object]] = []

    def record(ctx, params):
        seen.append(dict(ctx.variables))

    engine = ProcessEngine()
    engine.register_handler("record", record)
    engine.repository.deploy(
        FlowBuilder("wd_keep_vars")
        .start()
        .user_task("a", assignee="'u1'")
        .service_task("record_step", "下游系统步骤", action="record", params={})
        .user_task("after", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "record_step")
        .connect("record_step", "after")
        .connect("after", "end")
        .build()
    )
    instance_id = engine.runtime.start_process(
        "wd_keep_vars", start_user="u1", variables={"days": 1}
    )
    task_a = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(task_a.id, actor="u1", variables={"approved_by": "u1"})
    before = dict(engine.runtime.variables_of(instance_id))
    assert before == {"days": 1, "approved_by": "u1"}
    assert seen == [{"days": 1, "approved_by": "u1"}]  # 下游第一步读到的
    assert _open_tasks(engine, instance_id) == [("after", "u2")]

    revived = engine.task.withdraw(task_a.id, actor="u1")

    assert dict(engine.runtime.variables_of(instance_id)) == before  # 变量一字不动
    assert _open_tasks(engine, instance_id) == [("a", "u1")]

    # 重办时把天数改成 9：下游重跑读到的必须是 9，且撤回前写入的「审批人」仍在
    engine.task.complete(revived.id, actor="u1", variables={"days": 9})

    assert seen == [
        {"days": 1, "approved_by": "u1"},
        {"days": 9, "approved_by": "u1"},
    ]
    assert dict(engine.runtime.variables_of(instance_id)) == {"days": 9, "approved_by": "u1"}
    assert _open_tasks(engine, instance_id) == [("after", "u2")]


def test_withdraw_after_add_countersigner_reruns_added_signer():
    """串行会签 甲→乙→丙，乙加签丁；全员办完后乙撤回，重办顺序是 乙→丙→丁——
    加签进来的人属于席位名单，撤回重办时不能被跳过。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_serial_add")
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
        .connect("after", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_serial_add", start_user="u0")

    def complete_by(who: str) -> None:
        tasks = [t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == who]
        assert tasks, f"{who} 此刻应有待办"
        engine.task.complete(tasks[0].id, actor=who)

    complete_by("u1")
    task_u2 = next(t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == "u2")
    engine.task.add_countersigner(task_u2.id, users=["u9"], actor="u2")
    complete_by("u2")
    complete_by("u3")
    complete_by("u9")
    assert _open_tasks(engine, instance_id) == [("after", "u5")]  # 第一轮四票齐全

    engine.task.withdraw(task_u2.id, actor="u2")

    assert _open_tasks(engine, instance_id) == [("cs", "u2")]
    complete_by("u2")
    assert _open_tasks(engine, instance_id) == [("cs", "u3")]
    complete_by("u3")
    # 关键断言：加签的丁要重办，节点此时不能结束
    assert _open_tasks(engine, instance_id) == [("cs", "u9")]
    complete_by("u9")
    assert _open_tasks(engine, instance_id) == [("after", "u5")]


def test_withdraw_on_completed_instance_rejected_and_nothing_changes():
    """流程已完结后撤回被拒，并说明原因是「实例已终态」；实例仍是已完结，不冒出新待办，已办记录不变。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_completed")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("b", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_completed", start_user="u1")
    task_a = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(task_a.id, actor="u1")
    engine.task.complete(engine.task.list_tasks(instance_id=instance_id)[0].id, actor="u2")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    history_before = [
        (h.activity_code, h.assignee, h.outcome) for h in engine.history.task_history(instance_id)
    ]

    with pytest.raises(TaskNotAvailableError, match="实例已终态"):
        engine.task.withdraw(task_a.id, actor="u1")

    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert _open_tasks(engine, instance_id) == []
    assert [
        (h.activity_code, h.assignee, h.outcome) for h in engine.history.task_history(instance_id)
    ] == history_before
