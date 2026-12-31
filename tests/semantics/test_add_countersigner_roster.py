"""加签分母与可办名单一致（多智能体对打 FINDINGS #3，2026-12-28）。

修前 ``_add_countersigner`` 用节点表达式**重新解析出的原始名单**算 ``item_count``：
有委托的会签在创建时已经「委托替换 + 去重」（4 人名单 → 3 条待办、item_count=3），
一加签却按原始 4 人 + 新人 ＝ 5 重算——实际投票人只有 4 个，全票/缺省出口永远
差一票，四人全同意后照样「出口不可达」挂起。

D3 条款（加签基名单＝加签时刻现时求值）保留：仍按加签时刻求值，只是补上与创建
相同的委托替换。存下来的名单照旧是原始人名（复活时再按当时的委托处理）。
"""

from __future__ import annotations

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.config import EngineConfig
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.participants.org_directory import OrgDirectory
from procedo.persistence.orm import TokenRow

_ORG = {
    "users": {user: {"roles": ["dir"]} for user in ("u_a", "u_b", "u_c", "u_d", "u_x")},
    "delegations": [{"from": "u_b", "to": "u_c"}],  # u_b 休假，职责委托给同名单的 u_c
}


def _engine() -> ProcessEngine:
    return ProcessEngine(EngineConfig(org=OrgDirectory.from_dict(_ORG)))


def _full_vote_flow():
    return (
        FlowBuilder("add_roster")
        .start()
        .user_task(
            "sign",
            assignees=["'u_a'", "'u_b'", "'u_c'", "'u_d'"],
            multi_instance=MultiInstance(mode="parallel"),  # 缺省出口＝全票
        )
        .end()
        .connect("start", "sign")
        .connect("sign", "end")
        .build()
    )


def _token(engine: ProcessEngine, instance_id: str):
    return next(t for t in engine.history.tokens(instance_id) if t.activity_code == "sign")


def _task(engine: ProcessEngine, instance_id: str, assignee: str):
    return engine.task.list_tasks(instance_id=instance_id, assignee=assignee)[0]


def test_add_countersigner_counts_roster_like_creation_under_delegation():
    engine = _engine()
    engine.repository.deploy(_full_vote_flow())
    instance_id = engine.runtime.start_process("add_roster", start_user="u_s")
    # 创建时：u_b 的席位由 u_c 代行（替换 + 去重）→ 3 条待办、分母 3
    assert {t.assignee for t in engine.task.list_tasks(instance_id=instance_id)} == {
        "u_a",
        "u_c",
        "u_d",
    }
    assert _token(engine, instance_id).item_count == 3

    engine.task.add_countersigner(_task(engine, instance_id, "u_a").id, ["u_x"], actor="u_a")

    assert _token(engine, instance_id).item_count == 4  # 修前 5
    for user in ("u_a", "u_c", "u_d", "u_x"):
        engine.task.complete(_task(engine, instance_id, user).id, actor=user)
    assert engine.runtime.get_instance(instance_id).state == "completed"
    engine.close()


def test_add_countersigner_stores_raw_roster_for_revival():
    """分母按替换后的名单算，存下来的名单仍是原始人名（含 u_b）——复活时
    ``resolve_participants`` 走名单定格 + 当时的委托替换。"""

    def _manual_roster(ctx):  # type: ignore[no-untyped-def]
        row = ctx.session.get(TokenRow, token_id)
        return list(row.manual_participants["sign"])

    engine = _engine()
    engine.repository.deploy(_full_vote_flow())
    instance_id = engine.runtime.start_process("add_roster", start_user="u_s")
    engine.task.add_countersigner(_task(engine, instance_id, "u_a").id, ["u_x"], actor="u_a")
    token_id = _token(engine, instance_id).id
    assert engine.execute(_manual_roster) == ["u_a", "u_b", "u_c", "u_d", "u_x"]
    engine.close()


# —— 加签人与门槛（spec §5.1 设计定案，多智能体对打 FINDINGS #4）：出口公式说了算 ——


def _three_seat_flow(approve_exit: str | None):
    builder = (
        FlowBuilder("add_threshold")
        .start()
        .user_task(
            "sign",
            assignees=["'u_a'", "'u_b'", "'u_c'"],
            multi_instance=MultiInstance(mode="parallel", approve_exit=approve_exit),
        )
        .end()
        .connect("start", "sign")
        .connect("sign", "end")
    )
    return builder.build()


def _added_then_original_seats_agree(engine: ProcessEngine, approve_exit: str | None) -> str:
    engine.repository.deploy(_three_seat_flow(approve_exit))
    instance_id = engine.runtime.start_process("add_threshold", start_user="u_s")
    engine.task.add_countersigner(_task(engine, instance_id, "u_a").id, ["u_x"], actor="u_a")
    for user in ("u_a", "u_b", "u_c"):
        engine.task.complete(_task(engine, instance_id, user).id, actor=user)
    return instance_id


def test_added_countersigner_is_required_under_full_vote_exit():
    """全票出口：加签人计入分母——原三席全同意节点也不退出，加签人不投就到不了。"""
    engine = ProcessEngine()
    instance_id = _added_then_original_seats_agree(engine, None)
    assert engine.runtime.get_instance(instance_id).state == "running"
    assert [_task(engine, instance_id, "u_x").assignee] == ["u_x"]  # 仍在等他
    engine.task.complete(_task(engine, instance_id, "u_x").id, actor="u_x")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    engine.close()


def test_added_countersigner_absorbed_by_absolute_threshold():
    """绝对门槛：原三席凑够票节点即退出，未投的加签人被自动通过归档（加签≠必审）。"""
    engine = ProcessEngine()
    instance_id = _added_then_original_seats_agree(engine, "task.approve_count >= 3")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    added = [h for h in engine.history.task_history(instance_id) if h.assignee == "u_x"]
    assert [(h.outcome, h.acted_by) for h in added] == [("auto_pass", "system")]
    engine.close()
