"""终态收尾与子实例结算（2026-12-28，随机动作风暴偶发失败排查发现）。

来源：随机套件偶发「已完结实例上残留未完令牌/就绪待办」。最小化后是一个家族——
实例落终态、取消 call_activity 令牌时只处理了令牌本身：
① 结束节点进入即完成，但只有汇聚到同一节点的竞速臂会被取消；走向另一个
   结束节点的分支被留在已完成的实例上（手册：首支到达即完成，其余在途臂收尾取消）；
② 实例已完成后，同一次路由的后续出边仍继续激活（节点同时连向结束节点与人工节点）；
③ 竞速收尾/管理员取消/管理员强制完成/管理员挪动取消了 call_activity 令牌或让父
   实例落终态，子实例仍在运行（修前只有撤回/驳回两条路径级联子实例）。
"""

from __future__ import annotations

from typing import Any

from procedo.api import EngineConfig, FlowBuilder, ProcessEngine
from procedo.tasks.models import TokenInfo

CHILD = (
    FlowBuilder("ts_child", "子流程")
    .start()
    .user_task("c_work", "子内办理", assignee="'uc'")
    .end("c_end", "子结束")
    .flow("start", "c_work")
    .flow("c_work", "c_end")
    .build()
)


def _tokens(engine: ProcessEngine, iid: str) -> list[TokenInfo]:
    return sorted(engine.history.tokens(iid), key=lambda t: t.token_no)


def _ready(engine: ProcessEngine, iid: str) -> list[tuple[str, str]]:
    return [(t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=iid)]


def _task(engine: ProcessEngine, iid: str, code: str) -> Any:
    return next(t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == code)


def _children(engine: ProcessEngine, iid: str) -> list[str]:
    return [row.state for row in engine.history.instances(limit=1000) if row.parent_id == iid]


def _events(engine: ProcessEngine, iid: str, name: str) -> list[dict[str, Any]]:
    return [e.payload for e in engine.history.events(iid, limit=None) if e.event_name == name]


def test_first_arrival_at_end_cancels_arms_heading_elsewhere() -> None:
    """两个分支各通向不同的结束节点：A 先到 → 实例完成，B 的令牌与待办收尾取消。"""
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("two_ends", "双结束")
        .start()
        .branch("split", "分流", route_mode="all_match")
        .user_task("a", "A", assignee="'u1'")
        .end("end_a", "结束A")
        .user_task("b", "B", assignee="'u2'")
        .end("end_b", "结束B")
        .flow("start", "split")
        .flow("split", "a")
        .flow("split", "b", default=True)
        .flow("a", "end_a")
        .flow("b", "end_b")
        .build()
    )
    iid = engine.runtime.start_process("two_ends", start_user="u0")
    engine.task.complete(_task(engine, iid, "a").id, actor="u1")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert [t.state for t in _tokens(engine, iid) if t.activity_code == "b"] == ["cancelled"]
    assert _ready(engine, iid) == []  # u2 的待办不再挂在已完成的实例上
    cancelled = _events(engine, iid, "node_cancelled")
    assert [(p["activity_code"], p["by"], p["actor"]) for p in cancelled] == [
        ("b", "instance_completed", "u1")
    ]
    assert [(h.activity_code, h.outcome) for h in engine.history.task_history(iid, limit=100)] == [
        ("a", "agree"),
        ("b", "cancelled"),
    ]
    engine.close()


def test_routing_stops_once_instance_completed() -> None:
    """节点同时连向结束节点与人工节点（结束边排前）：实例完成后另一条边不再激活。"""
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("fan_end", "分流直连结束")
        .start()
        .user_task("x", "X", assignee="'ux'")
        .end("the_end", "结束")
        .user_task("y", "Y", assignee="'uy'")
        .end("y_end", "Y 结束")
        .flow("start", "x")
        .flow("x", "the_end")
        .flow("x", "y", default=True)
        .flow("y", "y_end")
        .build()
    )
    iid = engine.runtime.start_process("fan_end", start_user="u0")
    engine.task.complete(_task(engine, iid, "x").id, actor="ux")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert all(t.state == "finished" for t in _tokens(engine, iid))  # 无 y 令牌
    assert _ready(engine, iid) == []
    engine.close()


def test_terminate_inside_on_take_hook_stops_activation() -> None:
    """连线钩子里终止实例（命令内嵌套写命令）：目标节点不再被激活。"""
    engine = ProcessEngine(EngineConfig())
    target: list[str] = []
    engine.register_handler(
        "kill", lambda ctx, params: engine.runtime.terminate_process(target[0], actor="hook")
    )
    engine.repository.deploy(
        FlowBuilder("hook_kill", "钩子终止")
        .start()
        .user_task("x", "X", assignee="'ux'")
        .end("the_end", "结束")
        .flow("start", "x")
        .flow("x", "the_end", on_take={"handler": "kill"})
        .build()
    )
    iid = engine.runtime.start_process("hook_kill", start_user="u0")
    target.append(iid)
    engine.task.complete(_task(engine, iid, "x").id, actor="ux")

    assert engine.runtime.get_instance(iid).state == "terminated"
    assert [t.activity_code for t in _tokens(engine, iid)] == ["start", "x"]
    engine.close()


def _call_parent(engine: ProcessEngine, code: str, *, racing: bool = False) -> str:
    engine.repository.deploy(CHILD)
    parent = (
        FlowBuilder(code, "父")
        .start()
        .branch("split", "分流", route_mode="all_match")
        .call_activity("call", "调子流程", process_code="ts_child")
        .user_task("fast", "快道", assignee="'u1'")
        .end("p_end", "父结束")
        .flow("start", "split")
        .flow("split", "call")
        .flow("split", "fast", default=True)
        .flow("call", "p_end")
        .flow("fast", "p_end")
        .build()
        if racing
        else FlowBuilder(code, "父")
        .start()
        .call_activity("call", "调子流程", process_code="ts_child")
        .end("p_end", "父结束")
        .flow("start", "call")
        .flow("call", "p_end")
        .build()
    )
    engine.repository.deploy(parent)
    return engine.runtime.start_process(code, start_user="u0")


def test_racing_cancel_settles_child_instance() -> None:
    """竞速收尾取消落败臂的 call_activity 令牌：其子实例树同事务置 cancelled。"""
    engine = ProcessEngine(EngineConfig())
    iid = _call_parent(engine, "race_call", racing=True)
    assert _children(engine, iid) == ["running"]
    engine.task.complete(_task(engine, iid, "fast").id, actor="u1")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert _children(engine, iid) == ["cancelled"]
    child = next(r.id for r in engine.history.instances(limit=1000) if r.parent_id == iid)
    assert engine.task.list_tasks(instance_id=child) == []
    assert [p["reason"] for p in _events(engine, child, "process_cancelled")] == [
        "parent_token_cancelled:racing"
    ]
    engine.close()


def test_admin_cancel_call_node_settles_child_instance() -> None:
    engine = ProcessEngine(EngineConfig())
    iid = _call_parent(engine, "adm_cancel")
    engine.task.cancel_node(iid, "call", actor="admin")

    assert _children(engine, iid) == ["cancelled"]
    assert [t.state for t in _tokens(engine, iid)] == ["finished", "cancelled"]
    engine.close()


def test_admin_move_out_of_call_settles_child_instance() -> None:
    engine = ProcessEngine(EngineConfig())
    iid = _call_parent(engine, "adm_move")
    token = next(t for t in _tokens(engine, iid) if t.activity_code == "call")
    engine.runtime.move_token(token.id, "p_end", actor="admin")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert _children(engine, iid) == ["cancelled"]
    engine.close()


def test_admin_finish_settles_child_instances() -> None:
    """强制完成父实例：在办子流程不得继续运行，子侧待办随树撤销。"""
    engine = ProcessEngine(EngineConfig())
    iid = _call_parent(engine, "adm_finish")
    engine.task.finish_instance(iid, actor="admin")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert _children(engine, iid) == ["cancelled"]
    assert [t.state for t in _tokens(engine, iid)] == ["finished", "finished"]
    engine.close()
