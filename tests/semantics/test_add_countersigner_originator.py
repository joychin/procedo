"""加签分母要包含 originator_to_manager 席位移交（全仓 review 2026-12-28 K4）。

发起人在会签名单里、上级也已在名单时，创建阶段会撤掉发起人这一席（不给同一人
两席），item_count=2；加签时只按原始名单重数（3＋新人＝4），实际办理人 3 个，
全员同意仍「出口不可达」挂起。修法=加签与创建共用同一条名单管线（补 handoff）。
"""

from __future__ import annotations

import pytest

from flowork.api import EngineConfig, FlowBuilder, MultiInstance, ProcessEngine
from flowork.participants.org_directory import OrgDirectory

ORG = OrgDirectory.from_dict(
    {
        "users": {
            "u_e": {"manager": "u_m"},
            "u_m": {},
            "u_b": {},
            "u_x": {},
        },
        "departments": {},
    }
)


def _flow():
    return (
        FlowBuilder("add_handoff")
        .start()
        .user_task(
            "sign",
            assignees=["initiator", "'u_m'", "'u_b'"],
            multi_instance=MultiInstance(mode="parallel"),
            originator_to_manager=True,
        )
        .end()
        .connect("start", "sign")
        .connect("sign", "end")
        .build()
    )


def _token(engine: ProcessEngine, instance_id: str):
    return next(t for t in engine.history.tokens(instance_id) if t.activity_code == "sign")


def test_add_countersigner_counts_originator_handoff_like_creation() -> None:
    engine = ProcessEngine(EngineConfig(org=ORG))
    engine.repository.deploy(_flow())
    instance_id = engine.runtime.start_process("add_handoff", start_user="u_e")
    # 创建：发起人席位交给上级；上级已在名单 → 席位撤销 → 2 人
    assert {task.assignee for task in engine.task.list_tasks(instance_id=instance_id)} == {
        "u_m",
        "u_b",
    }
    assert _token(engine, instance_id).item_count == 2

    main = next(
        task for task in engine.task.list_tasks(instance_id=instance_id) if task.assignee == "u_m"
    )
    engine.task.add_countersigner(main.id, ["u_x"], actor="u_m")
    assert _token(engine, instance_id).item_count == 3  # 修前 4（原始名单 3 ＋新人）

    for user in ("u_m", "u_b", "u_x"):
        task = next(
            t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == user
        )
        engine.task.complete(task.id, actor=user)
    assert engine.runtime.get_instance(instance_id).state == "completed"
    engine.close()


# —— 与自动通过策略组合（2026-12-28 修复后复查 K4-R）——

_MIXED_ORG = OrgDirectory.from_dict(
    {
        "users": {"u_e": {"manager": "u_s"}, "u_s": {}, "u_x": {}},
        "departments": {},
    }
)


def _flow_with_auto_pass(flag: str):
    """前站由 u_s 表决，会签名单含发起人与 u_s，策略把已表决的 u_s 自动通过。"""
    return (
        FlowBuilder("add_handoff_mixed")
        .start()
        .user_task("pre", assignee="'u_s'")
        .user_task(
            "sign",
            assignees=["initiator", "'u_s'"],
            multi_instance=MultiInstance(mode="parallel"),
            originator_to_manager=True,
            **{flag: True},
        )
        .end()
        .connect("start", "pre")
        .connect("pre", "sign")
        .connect("sign", "end")
        .build()
    )


@pytest.mark.parametrize("flag", ["auto_pass_participated", "auto_pass_previous"])
def test_add_countersigner_keeps_seats_with_auto_pass_strategies(flag: str) -> None:
    """加签分母走创建同一条管线（求值→策略分流→席位移交）：被策略跳过的人
    仍占一席（创建时计入分母并预投同意票），加签不得把它的席位换座/弃座。
    修前：item 仍=2，加签人一票即全员出口，上级的会签待办从没办过。"""
    engine = ProcessEngine(EngineConfig(org=_MIXED_ORG))
    engine.repository.deploy(_flow_with_auto_pass(flag))
    instance_id = engine.runtime.start_process("add_handoff_mixed", start_user="u_e")
    pre = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(pre.id, actor="u_s")  # 前站表决 → 会签时被策略跳过

    token = _token(engine, instance_id)
    assert token.item_count == 2  # u_s 的自动通过席 + 发起人席（席位移交给 u_s）
    pending = engine.task.list_tasks(instance_id=instance_id)
    assert [t.assignee for t in pending] == ["u_s"]

    engine.task.add_countersigner(pending[0].id, ["u_x"], actor="u_s")
    assert _token(engine, instance_id).item_count == 3  # 修前 2（席位数少 1）

    xt = next(t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == "u_x")
    engine.task.complete(xt.id, actor="u_x")
    assert engine.runtime.get_instance(instance_id).state == "running"  # 修前此处已完成
    still = engine.task.list_tasks(instance_id=instance_id)
    assert [t.assignee for t in still] == ["u_s"]
    engine.task.complete(still[0].id, actor="u_s")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    engine.close()
