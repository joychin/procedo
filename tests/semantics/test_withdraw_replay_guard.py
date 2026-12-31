"""回归：gflow 对拍缺陷二（docs_research/gflow对拍分析-2026-12-26.md）
与行为契约与撤回重构 v3（behavior-withdraw-redesign.md，2026-12-30）改写。

历史背景：gflow 对拍发现「拦截式撤回闸门」对系统节点/等待节点失明，后来用
replay_safe 白名单拒绝下游已完结撤回。v3 拍板改为重跑语义（D1=B）：
引擎不再以重跑副作用为由拒绝撤回，而是取消/重跑下游、发送撤销信号并如实记录
completed/cancelled 影响面；等待节点通过按轮次作废订阅（superseded）保证新轮次
不被旧回调防重吞掉。
"""

from __future__ import annotations

import pytest

from procedo.api import (
    EngineConfig,
    FlowBuilder,
    FlowNode,
    NodeBehavior,
    ProcessEngine,
    create_registry,
)
from procedo.engine.flow.branch import BranchBehavior
from procedo.tasks.behaviors import (
    CallActivityBehavior,
    CcTaskBehavior,
    EndBehavior,
    ServiceTaskBehavior,
    StartBehavior,
    UserTaskBehavior,
)
from procedo.tasks.wait import WaitBehavior


def _ready(engine: ProcessEngine, instance_id: str, assignee: str):
    return engine.task.list_tasks(instance_id=instance_id, assignee=assignee)[0]


def _activities(engine: ProcessEngine, instance_id: str) -> list[str]:
    return [t.activity_code for t in engine.task.list_tasks(instance_id=instance_id)]


def _history_id(engine: ProcessEngine, instance_id: str, assignee: str) -> str:
    rows = (row for row in engine.history.task_history(instance_id) if row.assignee == assignee)
    return next(rows).task_id


def test_downstream_service_executed_reruns_on_withdraw():
    """T4：付款已执行后仍可撤回；重走会再次执行，事件如实标注 completed。"""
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

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert (revived.activity_code, revived.assignee) == ("p", "u_p")
    assert _activities(engine, instance_id) == ["p"]
    effects = [
        e.payload
        for e in engine.history.events(instance_id, limit=200)
        if e.event_name == "node_withdrawn"
    ]
    assert {e["activity_code"]: e["effect"] for e in effects}["pay"] == "completed"

    engine.task.complete(revived.id, actor="u_p")
    assert len(fired) == 2  # 重跑语义如实暴露重复外部副作用
    assert _activities(engine, instance_id) == ["q"]


def test_downstream_wait_resolved_rerun_supersedes_old_round_message():
    """T11/T12/T13：旧轮次已 matched 回调在撤回后作废；同 message_id 可唤醒新订阅。"""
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
    receipt = engine.messages.correlate_message("cb", payload={"round": 1}, message_id="m1")
    assert receipt is not None and receipt["matched"] is True
    assert _activities(engine, instance_id) == ["q"]

    # 正常 matched 订阅仍然防重（非撤回作废的定格不被放宽）
    dup = engine.messages.correlate_message("cb", payload={"round": 1}, message_id="m1")
    assert dup is not None and dup["matched"] is True and dup.get("duplicate") is True

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert revived.activity_code == "p" and _activities(engine, instance_id) == ["p"]
    subs = engine.messages.list_messages(state="superseded")
    assert any(s["message_id"] == "m1" for s in subs)

    # 无订阅时进入缓冲（publish 返回 False 既可能缓冲也可能重复，查 buffer 行确认）
    published = engine.messages.publish_message(
        "cb", payload={"round": "prefetch"}, message_id="m_pre"
    )
    assert published is False  # 未命中订阅→入缓冲
    buffered = engine.messages.list_messages(kind="buffer")
    assert any(b.get("message_id") == "m_pre" for b in buffered)
    engine.task.complete(revived.id, actor="u_p")
    assert _activities(engine, instance_id) == ["q"]  # m_pre 被新轮订阅正常消费


def test_same_message_id_reopens_wait_after_withdraw():
    """T12/T13：新一轮订阅 open 时，重发旧轮次的同一 message_id 直接命中新令牌而非回放旧回执。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_wait2")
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
    instance_id = engine.runtime.start_process("wd_wait2", start_user="u_s")
    engine.task.complete(_ready(engine, instance_id, "u_p").id, actor="u_p")
    engine.messages.correlate_message("cb", payload={"round": 1}, message_id="m1")
    assert _activities(engine, instance_id) == ["q"]
    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    engine.task.complete(revived.id, actor="u_p")
    # w 是等待节点，不建人工任务；list_tasks 为 [] 且有 open 订阅即正在等待
    assert _activities(engine, instance_id) == []
    open_subs = engine.messages.list_messages(state="open")
    assert any(s["node_id"] == "w" for s in open_subs)

    r2 = engine.messages.correlate_message("cb", payload={"round": 2}, message_id="m1")
    assert r2 is not None and r2["matched"] is True and r2.get("duplicate") is not True
    assert _activities(engine, instance_id) == ["q"]
    subs = engine.messages.list_messages(name="cb", limit=20)
    states = sorted(s["state"] for s in subs if s["kind"] == "subscription")
    assert states == ["matched", "superseded"]


def test_downstream_subprocess_completed_allows_withdraw():
    """T15：已完结子流程只通知不自动复活，重走时再次经过起新子实例。"""
    """下游子流程已完结也可撤回；重走时生成新的子实例，旧子实例保留历史。"""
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

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert revived.activity_code == "p" and _activities(engine, instance_id) == ["p"]
    engine.task.complete(revived.id, actor="u_p")
    inner_tasks = [t for t in engine.task.list_tasks() if t.activity_code == "inner"]
    assert len(inner_tasks) == 1


@pytest.mark.parametrize("middle", ["branch", "cc"])
def test_transparent_downstream_nodes_rerun(middle: str):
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
    assert cc_ids() == [sent]
    engine.task.complete(revived.id, actor="u_p")
    assert len(cc_ids()) == 2 and sent in cc_ids()


class NoopSpec(FlowNode):
    kind: str = "noop"


class OpaqueNoopBehavior(NodeBehavior):
    pass


class TransparentNoopBehavior(NodeBehavior):
    replay_safe = True  # Deprecated 兼容属性，不再影响撤回是否放行


@pytest.mark.parametrize("behavior_cls", [OpaqueNoopBehavior, TransparentNoopBehavior])
def test_custom_kind_withdraw_ignores_replay_safe_flag(behavior_cls: type):
    """T4/T18：replay_safe 已弃用，True/False 均不拦截自定义节点；下游完成后重走不双推进。"""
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

    revived = engine.task.withdraw(_history_id(engine, instance_id, "u_p"), actor="u_p")
    assert revived.activity_code == "p"
    assert _activities(engine, instance_id) == ["p"]
    engine.task.complete(revived.id, actor="u_p")
    assert _activities(engine, instance_id) == ["q"]


def test_replay_safe_is_deprecated_but_kept_for_compatibility():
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
    assert not hasattr(NodeBehavior, "counts_as_progress")
