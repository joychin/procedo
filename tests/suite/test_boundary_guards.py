"""边界守卫走查：五项守卫各一条黑盒（特性矩阵在此登记）。

矩阵要求每个特性至少有一条带 ``@covers`` 的套件/走查层测试；这五项守卫的
细粒度语义（参数矩阵、对照组、设计期规则）在 tests/semantics 对应文件，
这里只钉「业务眼看得到的那一下」：

- 保留词不可经任务提交写入（会签计数不可伪造）；
- 撤回闸门对「下游已对外动作」生效（付款不重做）；
- 多级上级取人词汇 manager_chain / manager_at；
- 发起人席位移交上级；
- 到期扫描单轮上限。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from procedo import contrib
from procedo.api import EngineConfig, FlowBuilder, ProcessEngine
from procedo.definitions.contract import InputContractError
from procedo.participants.org_directory import OrgDirectory
from tests.suite.features import covers
from tests.suite.walkthrough import task_of

_ORG = {
    "users": {
        "u_e": {"manager": "u_m", "department": "d_eng"},
        "u_m": {"manager": "u_ceo", "department": "d_eng"},
        "u_ceo": {"department": "d_all"},
    },
    "admins": ["u_ceo"],
}


def _org_engine() -> ProcessEngine:
    org = OrgDirectory.from_dict(_ORG)
    return ProcessEngine(EngineConfig(org=org, expression_functions=contrib.cel_vocabulary(org)))


def _sole_assignee(engine: ProcessEngine, instance_id: str) -> str:
    tasks = engine.task.list_tasks(instance_id=instance_id)
    assert len(tasks) == 1
    return str(tasks[0].assignee)


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 26, 9, 0, 0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: int) -> None:
        self.now += timedelta(minutes=minutes)


@covers("variables.reserved_write_guard")
def test_approver_cannot_forge_countersign_counts_by_submission() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("guard_forge")
        .start()
        .user_task(
            "sign",
            assignees=["'u_1'", "'u_2'", "'u_3'"],
            multi_instance={"mode": "parallel", "approve_exit": "task.approve_count >= 2"},
        )
        .end()
        .flow("start", "sign")
        .flow("sign", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("guard_forge", start_user="u_s")
    first = task_of(engine, instance_id, "u_1")
    with pytest.raises(InputContractError):
        engine.task.complete(
            first, actor="u_1", variables={"task": {"approve_count": 5, "item_count": 3}}
        )
    # 三票原样在办，谁也没被代投
    assert len(engine.task.list_tasks(instance_id=instance_id)) == 3
    assert engine.history.task_history(instance_id) == []


@covers("ops.withdraw_replay_guard")
def test_withdraw_replay_of_downstream_payment_uses_outbox_compensation() -> None:
    """v3（behavior-withdraw-redesign.md）：下游付款已执行不再拒绝撤回；
    源节点照常重激活，重走会再次触发服务节点，外部补偿由 on_withdraw/outbox 负责。"""
    engine = ProcessEngine()
    paid: list[str] = []
    engine.register_handler("make_payment", lambda ctx, params: paid.append(ctx.instance.id))
    engine.repository.deploy(
        FlowBuilder("guard_withdraw")
        .start()
        .user_task("apply", assignee="'u_e'")
        .service_task("pay", action="make_payment")
        .user_task("archive", assignee="'u_clerk'")
        .end()
        .flow("start", "apply")
        .flow("apply", "pay")
        .flow("pay", "archive")
        .flow("archive", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("guard_withdraw", start_user="u_e")
    done = task_of(engine, instance_id, "u_e")
    engine.task.complete(done, actor="u_e")
    assert len(paid) == 1

    revived = engine.task.withdraw(done, actor="u_e")
    assert (revived.activity_code, revived.assignee) == ("apply", "u_e")
    assert [t.activity_code for t in engine.task.list_tasks(instance_id=instance_id)] == ["apply"]
    engine.task.complete(revived.id, actor="u_e")
    assert len(paid) == 2  # 重跑语义如实重复外部副作用，绝不静默跳过
    assert [t.activity_code for t in engine.task.list_tasks(instance_id=instance_id)] == ["archive"]


@covers("participant.expression_manager_chain")
def test_second_level_manager_resolved_from_org_chain() -> None:
    engine = _org_engine()
    engine.repository.deploy(
        FlowBuilder("guard_chain")
        .start()
        .user_task("second_level", assignee="manager_at(initiator, 2)")
        .end()
        .flow("start", "second_level")
        .flow("second_level", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("guard_chain", start_user="u_e")
    assert _sole_assignee(engine, instance_id) == "u_ceo"


@covers("participant.originator_to_manager")
def test_originator_seat_goes_to_manager() -> None:
    engine = _org_engine()
    engine.repository.deploy(
        FlowBuilder("guard_seat")
        .start()
        .user_task("review", assignee="initiator", originator_to_manager=True)
        .end()
        .flow("start", "review")
        .flow("review", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("guard_seat", start_user="u_e")
    assert _sole_assignee(engine, instance_id) == "u_m"


@covers("deadline.tick_limit")
def test_tick_executes_at_most_limit_jobs_per_round() -> None:
    clock = _Clock()
    engine = ProcessEngine(EngineConfig(now=clock))
    builder = FlowBuilder("guard_tick").start()
    for code in "ab":
        builder = builder.user_task(
            code, assignee=f"'u_{code}'", deadlines=[{"action": "notify", "after_minutes": 5}]
        ).end(f"end_{code}")
    for code in "ab":
        builder = builder.flow("start", code).flow(code, f"end_{code}")
    engine.repository.deploy(builder.build())
    engine.runtime.start_process("guard_tick", start_user="u_s")
    clock.advance(5)

    assert engine.jobs.tick(limit=1) == 1
    assert engine.jobs.tick(limit=1) == 1  # 余量留给下一轮
    assert engine.jobs.tick(limit=1) == 0
