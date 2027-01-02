"""实例进度装饰映射器回归（framework 化批 4 / 方案 5.3）。

来源：designer 框架化方案拍板 4——实例进度只做视觉装饰；映射规则是宿主示例
策略（active/数量角标/suspended 转 danger/子流程汇总到 call_activity），
不是引擎语义。装饰产出喂给 designer 的 ``nodeDecorations`` 入参。
"""

from __future__ import annotations

from examples.web.token_decorations import node_decorations_for_instance
from procedo.api import EngineConfig, ProcessEngine

FLOW: dict = {
    "code": "deco_flow",
    "name": "装饰映射回归流程",
    "nodes": [
        {"code": "start", "name": "发起", "kind": "start"},
        {
            "code": "approve",
            "name": "会签审批",
            "kind": "user_task",
            "assignees": ["'u_bob'", "'u_zhang'", "'u_dave'"],
            "multi_instance": {
                "mode": "parallel",
                "approve_exit": "task.approve_count * 100 >= task.item_count * 50",
            },
        },
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "approve"},
        {"source": "approve", "target": "end"},
    ],
    "layout": {},
}


def _engine() -> ProcessEngine:
    return ProcessEngine(EngineConfig(db_file=":memory:"))


def test_running_countersign_node_gets_active_decoration_with_count() -> None:
    """会签进行中：该节点 active 装饰 + 多令牌数量角标；**什么没发生**：已完结节点不高亮。"""
    engine = _engine()
    engine.repository.deploy(
        __import__("procedo.api", fromlist=["load_definition"]).load_definition(
            FLOW, engine.config.node_registry
        )
    )
    instance_id = engine.runtime.start_process("deco_flow", start_user="u_bob", variables={})

    decorations = node_decorations_for_instance(engine, instance_id)
    assert set(decorations) == {"approve"}
    entry = decorations["approve"][0]
    assert entry["tone"] == "active"
    assert entry["badge"] == "0/3"
    assert "会签进行中" in entry["tooltip"]
    assert "start" not in decorations and "end" not in decorations


def test_completed_instance_has_no_decorations() -> None:
    """办结实例：零装饰（已完结令牌不逐个高亮，图保持干净）。"""
    from procedo.api import load_definition

    engine = _engine()
    engine.repository.deploy(load_definition(FLOW, engine.config.node_registry))
    instance_id = engine.runtime.start_process("deco_flow", start_user="u_bob", variables={})
    # 会签 approve_exit 达标后剩余任务会被取消：循环重查 pending，逐张办到没有待办
    for _ in range(10):
        pending = [t for t in engine.task.list_tasks(instance_id=instance_id) if t.state == "ready"]
        if not pending:
            break
        engine.task.complete(pending[0].id, actor=pending[0].assignee)

    decorations = node_decorations_for_instance(engine, instance_id)
    # 办结后未完结令牌清零（或仅剩被驳回分支）——本流程三人全办结应无装饰
    assert decorations == {}


def test_paused_instance_marks_active_nodes() -> None:
    """暂停实例：未完结节点仍 active 且带「已暂停」提示。

    挂起=故障态走 danger，此处验证 paused 文案。
    """
    from procedo.api import load_definition

    engine = _engine()
    engine.repository.deploy(load_definition(FLOW, engine.config.node_registry))
    instance_id = engine.runtime.start_process("deco_flow", start_user="u_bob", variables={})
    engine.runtime.pause_process(instance_id, actor="u_admin", reason="演练")

    decorations = node_decorations_for_instance(engine, instance_id)
    entry = decorations["approve"][0]
    assert entry["tone"] == "active"
    assert "已暂停" in entry["tooltip"]
