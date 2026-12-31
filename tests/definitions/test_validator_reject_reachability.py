"""reject_target 可达性回归（2026-12-31 冷启动与多智能体对打走查发现）。

``reject_target`` 是运行期真实转移（``tasks/reject_flow``：显式 target >
节点 reject_target > 来源节点），但结构可达性此前只数流程连线，导致
「驳回进专用重报节点 / 专用驳回 end 节点」的合法形态被
``structure.node.unreachable`` 误报（两侧：无入边 + 从 start 不可达），
连带 line 图级 ``join.arm.unreachable`` 也可能误报。两轮对打中设计师
agent 均真实撞上（legal_review 报 3 条不可达警告）。修复：把
reject_target 计入转移边（definitions/graph.forward_reachable），
「无入边」判定同步计入隐式入边。
"""

from __future__ import annotations

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessDefinition
from procedo.definitions.validator import validate_definition


def _rules(definition: ProcessDefinition, registry) -> list[str]:
    return [issue.rule for issue in validate_definition(definition, registry)]


def _reject_to_end_flow() -> ProcessDefinition:
    """驳回进专用 end 节点：rejected 只有 reject_target 引用、没有流程入边。"""
    return (
        FlowBuilder("reject_end_reach")
        .start()
        .user_task("manager", assignee="'u_li'", reject_target="rejected")
        .end()
        .end("rejected", outcome="failure")
        .connect("start", "manager")
        .connect("manager", "end")
        .build()
    )


def _reject_to_resubmit_flow() -> ProcessDefinition:
    """驳回进重报节点并回到主链：resubmit 只有 reject_target 引用。"""
    return (
        FlowBuilder("reject_chain_reach")
        .start()
        .user_task("manager", assignee="'u_li'", reject_target="resubmit")
        .user_task("resubmit", assignee="initiator")
        .end()
        .connect("start", "manager")
        .connect("manager", "end")
        .connect("resubmit", "manager")
        .build()
    )


def test_reject_target_end_node_not_reported_unreachable(registry):
    """驳回进专用 end 节点：不再报「无入边」/「从 start 不可达」（2026-12-31 走查发现）。"""
    definition = _reject_to_end_flow()
    issues = validate_definition(definition, registry)
    unreachable = [i for i in issues if i.rule == "structure.node.unreachable"]
    assert unreachable == [], [(i.node, i.message) for i in unreachable]


def test_reject_target_resubmit_node_not_reported_unreachable(registry):
    """驳回进重报节点（回主链）：该节点及其下游不被误报不可达。"""
    definition = _reject_to_resubmit_flow()
    issues = validate_definition(definition, registry)
    assert not [i for i in issues if i.rule == "structure.node.unreachable"]


def test_plain_orphan_still_warns(registry):
    """守护：没有任何引用（连线/reject_target）的孤儿节点仍报不可达。"""
    definition = (
        FlowBuilder("orphan_still_warns")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("orphan", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    issues = validate_definition(definition, registry)
    assert any(i.rule == "structure.node.unreachable" and i.node == "orphan" for i in issues)


def test_reject_target_node_still_needs_outgoing(registry):
    """守护：作为驳回目标不豁免出边完备性——非 end 目标无出边仍是 ERROR。"""
    definition = (
        FlowBuilder("reject_target_deadend")
        .start()
        .user_task("manager", assignee="'u_li'", reject_target="fix")
        .user_task("fix", assignee="'u_x'")
        .end()
        .connect("start", "manager")
        .connect("manager", "end")
        .build()
    )
    issues = validate_definition(definition, registry)
    assert any(i.rule == "structure.node.deadend" and i.node == "fix" for i in issues), [
        (i.rule, i.node) for i in issues
    ]


def test_join_arm_reachable_via_reject_edge_not_warned(registry):
    """图级同源修正：汇聚臂的源节点仅经 reject_target 可达时不再报死臂。"""
    definition = (
        FlowBuilder("arm_reject_reach")
        .start()
        .user_task("m", assignee="'u_m'", reject_target="fix")
        .user_task("fix", assignee="'u_x'")
        .user_task("join", assignee="'u_j'", advance_policy="all")
        .end()
        .connect("start", "m")
        .connect("m", "join")
        .connect("fix", "join")
        .connect("join", "end")
        .build()
    )
    rules = _rules(definition, registry)
    assert "join.arm.unreachable" not in rules, rules
    assert "structure.node.unreachable" not in rules, rules
