"""行为契约与撤回重构 v3（behavior-withdraw-redesign.md，2026-12-30）契约测试。

覆盖设计 §14 T1/T2/T3/T6/T7/T9/T10/T16：追加留痕与有效表决、多次撤回、钩子失败保存点隔离、
串行后缀重建（含转办/加签/无快照回填）、模拟不调钩子与 R5 注册告警。
"""

from __future__ import annotations

import logging
from typing import ClassVar

import pytest
from sqlalchemy import text

from procedo.api import (
    EngineConfig,
    FlowBuilder,
    FlowNode,
    MultiInstance,
    NodeBehavior,
    NodeContext,
    ProcessEngine,
    create_registry,
)
from procedo.engine.withdraw.withdraw_hooks import invoke_withdraw_hook


def _serial_engine(assignees: list[str] | None = None) -> ProcessEngine:
    assignees = assignees or ["u1", "u2", "u3"]
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_v3_serial")
        .start()
        .user_task(
            "seq",
            assignees=[f"'{a}'" for a in assignees],
            multi_instance=MultiInstance(mode="sequential"),
        )
        .user_task("after", assignee="'u_after'")
        .end()
        .connect("start", "seq")
        .connect("seq", "after")
        .connect("after", "end")
        .build()
    )
    return engine


def _agree_rows(engine: ProcessEngine, instance_id: str) -> list:
    return [
        r
        for r in engine.history.task_history(instance_id, limit=500)
        if r.task_type == "approval" and r.outcome == "agree"
    ]


def _open_assignees(engine: ProcessEngine, instance_id: str) -> list[str]:
    return [t.assignee for t in engine.task.list_tasks(instance_id=instance_id)]


def test_multiple_withdraw_rounds_append_rows_and_keep_order():
    """T1/T2：多次撤回后原票均不改（追加行关联），时序完整可读；同 task_id 才触发一票一撤。"""
    from procedo.errors import TaskNotAvailableError

    engine = _serial_engine()
    iid = engine.runtime.start_process("wd_v3_serial", start_user="u0")
    first = engine.task.list_tasks(instance_id=iid)[0]
    engine.task.complete(first.id, actor="u1")

    for round_no in range(2):
        current = _agree_rows(engine, iid)[-1]
        snap = (current.id, current.outcome, current.acted_by)
        revived = engine.task.withdraw(current.task_id, actor="u1", comment=f"撤{round_no}")
        assert revived.assignee == "u1"
        assert (current.id, current.outcome, current.acted_by) == snap
        with pytest.raises(TaskNotAvailableError, match=r"重复撤回|一票只可撤一次"):
            engine.task.withdraw(current.task_id, actor="u1")
        if round_no == 0:
            engine.task.complete(revived.id, actor="u1")

    rows = [r for r in engine.history.task_history(iid, limit=500) if r.activity_code == "seq"]
    # 交错出现的是原令牌上被取消的下一棒待办（outcome=cancelled），同样保留审计
    assert [r.outcome for r in rows].count("cancelled") == 2
    outcomes = [r.outcome for r in rows if r.outcome in ("agree", "withdrawn")]
    assert outcomes == ["agree", "withdrawn", "agree", "withdrawn"]
    withdrawn = [r for r in rows if r.outcome == "withdrawn"]
    assert [w.context_payload["target_history_id"] for w in withdrawn] == [
        a.id for a in _agree_rows(engine, iid)
    ]


def test_prev_task_excludes_withdrawn_vote():
    """T3：撤回后 prev_task 不返回已被撤回的票。"""
    from procedo.tasks.facts import prev_task_snapshot

    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_prev")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("b", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    iid = engine.runtime.start_process("wd_prev", start_user="u0")
    a = engine.task.list_tasks(instance_id=iid)[0]
    engine.task.complete(a.id, actor="u1")
    with engine.session_factory() as session:
        assert prev_task_snapshot(session, iid)["assignee"] == "u1"
    engine.task.withdraw(a.id, actor="u1")
    with engine.session_factory() as session:
        assert prev_task_snapshot(session, iid) is None


class _HookNodeSpec(FlowNode):
    kind: str = "hook_probe"


class _HookProbeBehavior(NodeBehavior):
    performs_external_work = True
    calls: ClassVar[list[tuple[str, str]]] = []
    fail_mode: ClassVar[str] = ""

    def try_complete(self, ctx: NodeContext) -> bool:
        return True

    def on_withdraw(self, ctx, reason: str) -> None:
        type(self).calls.append((ctx.node.code, reason))
        if ctx.node.code == "b":
            ctx.variables["hook_dirty"] = "dirty"
            ctx.emit("hook_probe_side_effect", {"code": ctx.node.code})
            if self.fail_mode == "sql":
                ctx.session.execute(text("INSERT INTO table_that_does_not_exist VALUES (1)"))
            else:
                raise RuntimeError("external compensation failed")


def _hook_engine() -> ProcessEngine:
    registry = create_registry()
    _HookProbeBehavior.calls = []
    _HookProbeBehavior.fail_mode = ""
    registry.register("hook_probe", _HookNodeSpec, _HookProbeBehavior)
    engine = ProcessEngine(EngineConfig(node_registry=registry))
    engine.repository.deploy(
        FlowBuilder("wd_hook")
        .start()
        .user_task("a", assignee="'u_a'")
        .node("b", kind="hook_probe")
        .node("c", kind="hook_probe")
        .user_task("d", assignee="'u_d'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "c")
        .connect("c", "d")
        .connect("d", "end")
        .build(registry)
    )
    return engine


@pytest.mark.parametrize("mode", ["runtime", "sql"])
def test_hook_failure_does_not_block_withdraw_and_cleans_side_effects(mode: str):
    """T6：b 节点撤销钩子失败，撤回照常完成、a 重建；保存点内变量与事件均回滚。"""
    engine = _hook_engine()
    _HookProbeBehavior.fail_mode = mode
    iid = engine.runtime.start_process("wd_hook", start_user="u0")
    engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, actor="u_a")
    a_history = _agree_rows(engine, iid)[-1]

    revived = engine.task.withdraw(a_history.task_id, actor="u_a")
    assert (revived.activity_code, revived.assignee) == ("a", "u_a")
    assert engine.runtime.get_instance(iid).state == "running"
    assert [t.activity_code for t in engine.task.list_tasks(instance_id=iid)] == ["a"]
    # d 的未办任务被取消并落历史留痕；c 已完结令牌保留留痕
    outcomes = [(r.activity_code, r.outcome) for r in engine.history.task_history(iid, limit=500)]
    assert ("d", "cancelled") in outcomes
    assert ("c", "withdrawn") not in outcomes  # c 未表决，不写表决撤回行
    assert ("b", "node_cancelled") not in outcomes

    with engine.session_factory() as session:
        from procedo.persistence.orm import ProcessInstanceRow

        row = session.get(ProcessInstanceRow, iid)
        assert row is not None and row.variables.get("hook_dirty") is None

    events = engine.history.events(iid, limit=500)
    names = [e.event_name for e in events]
    assert "hook_probe_side_effect" not in names  # 钩子异常前发出的事件一并截断
    failed = [e for e in events if e.event_name == "node_withdrawal_failed"]
    assert len(failed) == 1
    assert failed[0].payload["activity_code"] == "b"
    assert failed[0].payload["actor"] == "u_a"
    assert failed[0].payload["error"]
    assert {code for code, _ in _HookProbeBehavior.calls} == {"b", "c"}


def test_serial_suffix_rebuild_with_transfer_and_after_completion():
    """T9/T10：B 已办后撤回后缀 [B,C]（含转办与完成后）；上游 A 不重办。"""
    engine = _serial_engine(["u1", "u2", "u3"])
    iid = engine.runtime.start_process("wd_v3_serial", start_user="u0")
    u1 = engine.task.list_tasks(instance_id=iid)[0]
    engine.task.complete(u1.id, actor="u1")
    # u2 转办给 u_d，u_d 办完后轮到 u3
    u2_task = engine.task.list_tasks(instance_id=iid)[0]
    moved = engine.task.transfer(u2_task.id, to_user="u_d", actor="u2")
    engine.task.complete(moved.id, actor="u_d")
    assert _open_assignees(engine, iid) == ["u3"]

    u_d_vote = next(r for r in _agree_rows(engine, iid) if r.assignee == "u_d")
    revived = engine.task.withdraw(u_d_vote.task_id, actor="u_d")
    assert (revived.assignee, _open_assignees(engine, iid)) == ("u_d", ["u_d"])
    engine.task.complete(revived.id, actor="u_d")
    assert _open_assignees(engine, iid) == ["u3"]
    # 原令牌上的 u1 票与 u_d 原票均未被删除；u1 不参与本轮重办
    assert sum(1 for r in _agree_rows(engine, iid) if r.assignee == "u1") == 1


def test_serial_suffix_without_snapshot_falls_back_to_history():
    """S3 存量兼容：token.serial_roster 为 NULL 时按历史与名单惰性回填后缀。"""
    engine = _serial_engine(["u1", "u2", "u3"])
    iid = engine.runtime.start_process("wd_v3_serial", start_user="u0")
    for expected in ("u1", "u2"):
        task = engine.task.list_tasks(instance_id=iid)[0]
        assert task.assignee == expected
        engine.task.complete(task.id, actor=expected)
    from procedo.persistence.orm import TokenRow

    with engine.session_factory() as session:
        for token in session.query(TokenRow).filter_by(activity_code="seq"):
            token.serial_roster = None
        session.commit()

    u2_vote = next(r for r in _agree_rows(engine, iid) if r.assignee == "u2")
    revived = engine.task.withdraw(u2_vote.task_id, actor="u2")
    assert revived.assignee == "u2" and _open_assignees(engine, iid) == ["u2"]
    engine.task.complete(revived.id, actor="u2")
    assert _open_assignees(engine, iid) == ["u3"]


def test_serial_add_countersigner_updates_suffix_roster():
    """T10：串行加签席位同步进 serial_roster，撤回后缀含加签人。"""
    engine = _serial_engine(["u1", "u2"])
    iid = engine.runtime.start_process("wd_v3_serial", start_user="u0")
    u1_task = engine.task.list_tasks(instance_id=iid)[0]
    engine.task.add_countersigner(u1_task.id, ["u_extra"], actor="u1")
    engine.task.complete(u1_task.id, actor="u1")
    u1_vote = _agree_rows(engine, iid)[0]
    engine.task.withdraw(u1_vote.task_id, actor="u1")
    # 源令牌（含加签立即克隆出的并行任务）被整令牌取消；新令牌从 u1 后缀干净起步
    assert _open_assignees(engine, iid) == ["u1"]


def test_simulated_instance_never_invokes_external_withdraw_hook():
    """T16：模拟实例跳过撤销钩子本体，即使行为会抛错也不产生副作用或事件。"""
    from types import SimpleNamespace

    from procedo.engine.pipeline.ops import CommandContext

    called: list[str] = []

    class _B(NodeBehavior):
        def on_withdraw(self, ctx, reason: str) -> None:
            called.append(reason)
            raise AssertionError("must not run in simulation")

    engine = ProcessEngine()
    node = FlowBuilder("d").start().user_task("a", assignee="'u1'").end().build().node("a")
    with engine.session_factory() as session:
        ctx = CommandContext(session=session, engine=engine)
        kernel = engine.kernel_for(ctx)
        result = invoke_withdraw_hook(
            kernel,
            ctx,
            session,
            SimpleNamespace(simulated=True),
            node,
            SimpleNamespace(id="tok-x"),  # type: ignore[arg-type]
            reason="source_withdrawn",
            target_history_id="h1",
            actor="u1",
        )
        assert result.get("skipped") is True
    assert called == []


def test_registry_r5_warns_once_for_external_work_without_on_withdraw(caplog):
    """T7：外部工作节点未覆写 on_withdraw 时注册告警一次且不阻断。"""

    class _ExternalSpec(FlowNode):
        kind: str = "external_unhooked_v3"

    class _ExternalBehavior(NodeBehavior):
        performs_external_work = True

    reg = create_registry()
    with caplog.at_level(logging.WARNING, logger="procedo.runtime.registry"):
        reg.register("external_unhooked_v3", _ExternalSpec, _ExternalBehavior)
        reg.register("external_unhooked_v3", _ExternalSpec, _ExternalBehavior, replace=True)
    messages = [r.getMessage() for r in caplog.records if "on_withdraw" in r.getMessage()]
    assert len(messages) == 1
    assert "external_unhooked_v3" in messages[0]
