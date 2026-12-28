"""加签分母要包含 originator_to_manager 席位移交（全仓 review 2026-12-28 K4）。

发起人在会签名单里、上级也已在名单时，创建阶段会撤掉发起人这一席（不给同一人
两席），item_count=2；加签时只按原始名单重数（3＋新人＝4），实际办理人 3 个，
全员同意仍「出口不可达」挂起。修法=加签与创建共用同一条名单管线（补 handoff）。
"""

from __future__ import annotations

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
