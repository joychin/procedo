"""跨轮旧票撤回守卫（仅当前有效轮可撤）。

来源：batch-review-2026-12-31 F-P1-01（2026-12-31 Review 发现 + 用户拍板选项 1）：
撤回 v3 去掉「本人在源节点没有在办待办」代理守卫后，只校验同一 task_id 一票一撤，
未校验该票是否已被后续轮次（驳回重报 / 条件循环回边）取代——撤第一轮旧 agree 票会在
源节点叠出第 2 条活跃令牌与第 2 份待办，办完两份后下游 service_task 执行 2 次。
拍板：源节点存在比被撤令牌更新的非取消/未作废轮次令牌（非本票撤回重建令牌）时拒绝撤回。
"""

from __future__ import annotations

import pytest

from procedo.api import EngineConfig, FlowBuilder, ProcessEngine, ProcessVariable
from procedo.errors import TaskNotAvailableError
from procedo.persistence.orm import TokenRow


def _open(engine: ProcessEngine, iid: str, code: str) -> list:
    return [t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == code]


def _hist_task(engine: ProcessEngine, iid: str, code: str, outcome: str = "agree") -> str:
    return next(
        r.task_id
        for r in engine.history.task_history(iid, limit=500)
        if r.activity_code == code and r.outcome == outcome
    )


def _unfinished_tokens(engine: ProcessEngine, iid: str, code: str):
    with engine.session_factory() as session:
        from sqlalchemy import select

        return list(
            session.scalars(
                select(TokenRow).where(
                    TokenRow.instance_id == iid,
                    TokenRow.activity_code == code,
                    TokenRow.state == "unfinished",
                )
            )
        )


def _reject_resubmit_engine() -> tuple[ProcessEngine, list[int]]:
    engine = ProcessEngine(EngineConfig())
    pay_calls: list[int] = []
    engine.handlers.register("pay", lambda ctx, params: pay_calls.append(1))
    engine.repository.deploy(
        FlowBuilder("wd_cross_reject", "跨轮撤回驳回重报")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("b", assignee="'u_b'", reject_target="a")
        .service_task("svc", action="pay")
        .user_task("c", assignee="'u_c'")
        .end("end")
        .flow("start", "a")
        .flow("a", "b")
        .flow("b", "svc")
        .flow("svc", "c")
        .flow("c", "end")
        .build()
    )
    return engine, pay_calls


def test_withdraw_superseded_round_after_reject_resubmit_rejected() -> None:
    """W1：主管驳回重报产生第 2 轮 A 待办后，撤第 1 轮旧 agree 票被拒且不叠令牌。"""
    engine, pay_calls = _reject_resubmit_engine()
    iid = engine.runtime.start_process("wd_cross_reject", start_user="u0")
    engine.task.complete(_open(engine, iid, "a")[0].id, actor="u_a")
    round1_task_id = _hist_task(engine, iid, "a")
    engine.task.reject(_open(engine, iid, "b")[0].id, actor="u_b", comment="退回修改")

    assert len(_open(engine, iid, "a")) == 1  # 第 2 轮 A 待办已在办
    with pytest.raises(TaskNotAvailableError, match=r"后续轮次|不可跨轮"):
        engine.task.withdraw(round1_task_id, actor="u_a")

    # 事务回滚干净：不追加 withdrawn 行、不新增第 2 条活跃令牌/待办、下游不被取消
    assert not [r for r in engine.history.task_history(iid, limit=500) if r.outcome == "withdrawn"]
    assert len(_unfinished_tokens(engine, iid, "a")) == 1
    assert len(_open(engine, iid, "a")) == 1
    assert len(_open(engine, iid, "b")) == 0  # B 已被驳回办结；失败撤回不得乱建

    # 当前第 2 轮的新票在下游仍有效时可正常撤回（守卫不误伤当前有效轮）
    round2_task = _open(engine, iid, "a")[0]
    engine.task.complete(round2_task.id, actor="u_a")
    round2_hist_id = next(
        r.task_id
        for r in engine.history.task_history(iid, limit=500)
        if r.task_id != round1_task_id and r.activity_code == "a" and r.outcome == "agree"
    )
    engine.task.withdraw(round2_hist_id, actor="u_a")
    assert len(_unfinished_tokens(engine, iid, "a")) == 1
    assert pay_calls == []
    engine.close()


def test_withdraw_superseded_round_after_condition_loop_rejected() -> None:
    """W2：条件循环回到 A 产生新一轮令牌后，撤第 1 轮旧票被拒（不经 reject）。"""
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("wd_cross_loop", "跨轮撤回条件循环")
        .start()
        .user_task("a", assignee="'u_a'")
        .assign("inc", mappings={"n": "n + 1"})
        .branch("br")
        .end("end")
        .flow("start", "a")
        .flow("a", "inc")
        .flow("inc", "br")
        .flow("br", "a", condition="n < 2")
        .flow("br", "end", default=True)
        .build(variables=[ProcessVariable(name="n", type="number")])
    )
    iid = engine.runtime.start_process("wd_cross_loop", start_user="u0", variables={"n": 0})
    engine.task.complete(_open(engine, iid, "a")[0].id, actor="u_a")
    round1_task_id = _hist_task(engine, iid, "a")
    assert len(_open(engine, iid, "a")) == 1  # 循环回到 A 的第 2 轮待办

    with pytest.raises(TaskNotAvailableError, match=r"后续轮次|不可跨轮"):
        engine.task.withdraw(round1_task_id, actor="u_a")

    assert len(_unfinished_tokens(engine, iid, "a")) == 1
    assert len(_open(engine, iid, "a")) == 1
    engine.close()


def test_loop_variable_declared_and_finished_later_round_also_guarded() -> None:
    """第 2 轮已办完（新令牌已 finished 但 token_no 更大）时撤第 1 轮旧票同样被拒。"""
    engine, _pay_calls = _reject_resubmit_engine()
    iid = engine.runtime.start_process("wd_cross_reject", start_user="u0")
    engine.task.complete(_open(engine, iid, "a")[0].id, actor="u_a")
    round1_task_id = _hist_task(engine, iid, "a")
    engine.task.reject(_open(engine, iid, "b")[0].id, actor="u_b")
    # 第 2 轮 A 也办完（新 agree 票），流程再次到 B；此时第 1 轮令牌已完结、源节点无活跃令牌
    engine.task.complete(_open(engine, iid, "a")[0].id, actor="u_a")
    assert len(_open(engine, iid, "b")) == 1

    with pytest.raises(TaskNotAvailableError, match=r"后续轮次|不可跨轮"):
        engine.task.withdraw(round1_task_id, actor="u_a")
    assert len(_open(engine, iid, "b")) == 1  # 下游未被误取消
    engine.close()
