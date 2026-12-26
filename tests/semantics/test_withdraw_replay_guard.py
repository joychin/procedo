"""回归：gflow 对拍缺陷二——撤回闸门对「下游已对外动作」失明
（docs_research/gflow对拍分析-2026-12-26.md）。

撤回下游闸门此前只认「人工进展」（声明了进展标志的 user_task/
call_activity），系统节点与等待节点是盲区：下游付款已执行仍放行→重走
二次付款；等待节点已被外部回调唤醒仍放行→重走重新等待，而原回调重发
被判重复不再投递，实例无待办卡死。修法把判据倒成白名单：下游已完结
令牌只允许落在声明了 replay_safe 的穿透型节点上，其余一律拦撤回；
新节点类型缺省落在安全一侧。
"""

from __future__ import annotations

import pytest

from flowork.api import (
    EngineConfig,
    FlowBuilder,
    FlowNode,
    NodeBehavior,
    ProcessEngine,
    create_registry,
)
from flowork.engine.branch import BranchBehavior
from flowork.errors import TaskNotAvailableError
from flowork.tasks.behaviors import (
    CallActivityBehavior,
    CcTaskBehavior,
    EndBehavior,
    ServiceTaskBehavior,
    StartBehavior,
    UserTaskBehavior,
)
from flowork.tasks.wait import WaitBehavior


def _ready(engine: ProcessEngine, instance_id: str, assignee: str):
    return engine.task.list_tasks(instance_id=instance_id, assignee=assignee)[0]


def _activities(engine: ProcessEngine, instance_id: str) -> list[str]:
    return [t.activity_code for t in engine.task.list_tasks(instance_id=instance_id)]


def _history_id(engine: ProcessEngine, instance_id: str, assignee: str) -> str:
    rows = (row for row in engine.history.task_history(instance_id) if row.assignee == assignee)
    return next(rows).task_id


# ---------- ① 下游系统节点已执行：拦撤回，付款不重复 ----------


def test_downstream_service_executed_blocks_withdraw():
    engine = ProcessEngine()
    fired: list[str] = []
    engine.register_handler("make_payment", lambda ctx, params: fired.append(ctx.instance.id))
    engine.repository.deploy(
        FlowBuilder("wd_pay")
        .start()
        .user_task("p", assignee="'u_p'")
        .service_task("pay", "打款", action="make_payment")
        .user_task("q", assignee="'u_q'")
        .end()
        .flow("start", "p")
        .flow("p", "pay")
        .flow("pay", "q")
        .flow("q", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_pay", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    assert len(fired) == 1

    with pytest.raises(TaskNotAvailableError, match="节点 pay 已完结"):
        engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    # 拒绝即不动：下游待办仍在，付款只发生一次
    assert _activities(engine, instance_id) == ["q"]
    engine.task.complete(_ready(engine, instance_id, "u_q").id, actor="u_q")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert len(fired) == 1


# ---------- ② 下游等待节点已被回调唤醒：拦撤回，不再卡死 ----------


def test_downstream_wait_resolved_blocks_withdraw():
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_wait")
        .start()
        .user_task("p", assignee="'u_p'")
        .wait("w", message={"name": "cb"})
        .user_task("q", assignee="'u_q'")
        .end()
        .flow("start", "p")
        .flow("p", "w")
        .flow("w", "q")
        .flow("q", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_wait", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    receipt = engine.messages.correlate_message("cb", payload={"ok": 1}, message_id="m1")
    assert receipt is not None and receipt["matched"] is True

    with pytest.raises(TaskNotAvailableError, match="节点 w 已完结"):
        engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert _activities(engine, instance_id) == ["q"]
    engine.task.complete(_ready(engine, instance_id, "u_q").id, actor="u_q")
    assert engine.runtime.get_instance(instance_id).state == "completed"


# ---------- ③ 下游子流程已完结：拦撤回（原正向清单的等价覆盖） ----------


def test_downstream_subprocess_completed_blocks_withdraw():
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_child")
        .start()
        .user_task("inner", assignee="'u_i'")
        .end()
        .flow("start", "inner")
        .flow("inner", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("wd_call")
        .start()
        .user_task("p", assignee="'u_p'")
        .call_activity("sub", process_code="wd_child")
        .user_task("q", assignee="'u_q'")
        .end()
        .flow("start", "p")
        .flow("p", "sub")
        .flow("sub", "q")
        .flow("q", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_call", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    inner = next(t for t in engine.task.list_tasks() if t.activity_code == "inner")
    engine.task.complete(inner.id, actor="u_i")
    assert _activities(engine, instance_id) == ["q"]

    with pytest.raises(TaskNotAvailableError, match="节点 sub 已完结"):
        engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert _activities(engine, instance_id) == ["q"]


# ---------- ④ 对照组：穿透型节点即时完结不拦（既有放行语义保持） ----------


@pytest.mark.parametrize("middle", ["branch", "cc"])
def test_transparent_downstream_nodes_do_not_block(middle: str):
    engine = ProcessEngine()
    builder = FlowBuilder(f"wd_{middle}").start().user_task("p", assignee="'u_p'")
    if middle == "branch":
        builder = builder.branch("mid")
        builder.flow("p", "mid").flow("mid", "q", condition="1 == 1")
    else:
        builder = builder.cc_task("mid", recipients=["'u_x'"])
        builder.flow("p", "mid").flow("mid", "q")
    engine.repository.deploy(
        builder.user_task("q", assignee="'u_q'").end().flow("start", "p").flow("q", "end").build()
    )
    instance_id = engine.runtime.start_process(f"wd_{middle}", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    assert _activities(engine, instance_id) == ["q"]

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert (revived.activity_code, revived.assignee) == ("p", "u_p")


def test_cc_downstream_withdraw_redo_notifies_again():
    """抄送放行的定案（gflow 对拍分析-2026-12-26 遗留的未拍项）。

    传阅件是只追加的通知：撤回重做会再发一次、旧件保留不删——与驳回重报
    同一模型；传阅紧跟被通报的那一步审批，拦则等于有传阅就撤不了，故不拦。
    """
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_cc_redo")
        .start()
        .user_task("p", assignee="'u_p'")
        .cc_task("notify", recipients=["'u_x'"])
        .user_task("q", assignee="'u_q'")
        .end()
        .flow("start", "p")
        .flow("p", "notify")
        .flow("notify", "q")
        .flow("q", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("wd_cc_redo", start_user="u_s")

    def cc_ids() -> list[str]:
        items = engine.task.list_cc_tasks(recipient="u_x", instance_id=instance_id)
        assert {c.activity_code for c in items} == {"notify"}
        return [c.id for c in items]

    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    (sent,) = cc_ids()

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert cc_ids() == [sent]  # 已发出的通知撤不回

    engine.task.complete(revived.id, actor="u_p")
    assert len(cc_ids()) == 2 and sent in cc_ids()  # 重做＝再发一次，旧件保留
    names = [e.event_name for e in engine.history.events(instance_id, limit=200)]
    assert names.count("cc_created") == 2


# ---------- ⑤ 自定义节点缺省落在安全一侧，显式声明才放行 ----------


class NoopSpec(FlowNode):
    kind: str = "noop"


class OpaqueNoopBehavior(NodeBehavior):
    """未声明 replay_safe——引擎不知道重走它是否安全。"""


class TransparentNoopBehavior(NodeBehavior):
    replay_safe = True


@pytest.mark.parametrize(
    ("behavior_cls", "blocked"),
    [(OpaqueNoopBehavior, True), (TransparentNoopBehavior, False)],
    ids=["default-blocks", "opt-out-allows"],
)
def test_custom_kind_defaults_to_blocking(behavior_cls: type, blocked: bool):
    registry = create_registry()
    registry.register("noop", NoopSpec, behavior_cls)
    engine = ProcessEngine(EngineConfig(node_registry=registry))
    engine.repository.deploy(
        FlowBuilder("wd_custom")
        .start()
        .user_task("p", assignee="'u_p'")
        .node("n", kind="noop")
        .user_task("q", assignee="'u_q'")
        .end()
        .flow("start", "p")
        .flow("p", "n")
        .flow("n", "q")
        .flow("q", "end")
        .build(registry)
    )
    instance_id = engine.runtime.start_process("wd_custom", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    assert _activities(engine, instance_id) == ["q"]

    history_id = _history_id(engine, instance_id, "u_p")
    if blocked:
        with pytest.raises(TaskNotAvailableError, match="节点 n 已完结"):
            engine.task.withdraw(history_id, actor="u_p")
        assert _activities(engine, instance_id) == ["q"]
    else:
        revived = engine.task.withdraw(history_id, actor="u_p")
        assert revived.activity_code == "p"


def test_replay_safe_is_declared_on_transparent_behaviors_only():
    transparent = [StartBehavior, EndBehavior, BranchBehavior, CcTaskBehavior]
    blocking = [
        NodeBehavior,
        UserTaskBehavior,
        CallActivityBehavior,
        ServiceTaskBehavior,
        WaitBehavior,
    ]
    assert all(cls.replay_safe is True for cls in transparent)
    assert all(cls.replay_safe is False for cls in blocking)
    assert not hasattr(NodeBehavior, "counts_as_progress")  # 旧的正向清单已退役
