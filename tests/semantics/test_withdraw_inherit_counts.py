"""并行会签「已完结后撤回」继承计数基数（2026-12-30，用户走查发现）。

来源：3 人会签 + approve_exit="task.approve_count >= 2"，两人同意通过后
其中一人撤回——修复前重建令牌只有撤回人一席（item_count=1），绝对门槛
永远不可达，办结即「会签出口不可达」挂起+故障单；且两人先后撤回并入
同一令牌后 item_count=2 反而能过，坏不坏取决于撤回人数。

拍板（方案 A）：重建令牌继承原轮计数基数，其余人的票不作废、不重办；
仅原令牌经同意侧完结时继承（否决侧完结保持单席重建）。
"""

from __future__ import annotations

import pytest

from procedo.api import EngineConfig, FlowBuilder, MultiInstance, ProcessEngine
from procedo.persistence.orm import TokenRow


def _engine(
    approve_exit: str | None,
    disapprove_exit: str | None = None,
    assignees: tuple[str, ...] = ("'u1'", "'u2'", "'u3'"),
) -> ProcessEngine:
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("inherit", "阈值会签撤回")
        .start()
        .user_task(
            "vote",
            "会签",
            assignees=list(assignees),
            multi_instance=MultiInstance(
                mode="parallel", approve_exit=approve_exit, disapprove_exit=disapprove_exit
            ),
        )
        .user_task("next", "下一站", assignee="'u9'")
        .end("e")
        .flow("start", "vote")
        .flow("vote", "next")
        .flow("next", "e")
        .build()
    )
    return engine


def _open(engine: ProcessEngine, iid: str, code: str) -> list:
    return [t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == code]


def _vote_tokens(engine: ProcessEngine, iid: str) -> list:
    return [t for t in engine.history.tokens(iid) if t.activity_code == "vote"]


def _agree_task_id(engine: ProcessEngine, iid: str, assignee: str) -> str:
    return next(
        r.task_id
        for r in engine.history.task_history(iid, limit=100)
        if r.activity_code == "vote" and r.assignee == assignee and r.outcome == "agree"
    )


def _complete_open(engine: ProcessEngine, iid: str, code: str = "vote") -> None:
    for task in _open(engine, iid, code):
        engine.task.complete(task.id, actor=task.assignee)


def test_threshold_exit_reachable_after_withdraw_of_passed_round() -> None:
    """2/3 通过后撤一票：重建令牌 item=3/agree=1，撤回人重投即过，不挂起。"""
    engine = _engine("task.approve_count >= 2")
    iid = engine.runtime.start_process("inherit", start_user="u0")
    for user in ("u1", "u2"):
        engine.task.complete(_open(engine, iid, "vote")[0].id, actor=user)
    assert len(_open(engine, iid, "next")) == 1  # 已到下一站

    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    rebuilt = [t for t in _vote_tokens(engine, iid) if t.state == "unfinished"]
    assert len(rebuilt) == 1
    assert (rebuilt[0].item_count, rebuilt[0].approve_count) == (3, 1)
    # 其余人的票不作废：只有撤回人一张待办，u2/u3 不重办
    assert [t.assignee for t in _open(engine, iid, "vote")] == ["u1"]
    assert _open(engine, iid, "next") == []  # 下游在途令牌被取消

    _complete_open(engine, iid)
    assert len(_open(engine, iid, "next")) == 1  # 修前：出口不可达挂起
    assert engine.runtime.get_instance(iid).state == "running"
    engine.close()


def test_second_withdraw_into_inherited_token_keeps_denominator() -> None:
    """两人先后撤回同一轮：并签不增分母、递减同意数；两人重投后 2>=2 通过。"""
    engine = _engine("task.approve_count >= 2")
    iid = engine.runtime.start_process("inherit", start_user="u0")
    for user in ("u1", "u2"):
        engine.task.complete(_open(engine, iid, "vote")[0].id, actor=user)

    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    engine.task.withdraw(_agree_task_id(engine, iid, "u2"), actor="u2")
    live = [t for t in _vote_tokens(engine, iid) if t.state == "unfinished"]
    assert len(live) == 1  # 第二次撤回并入同一张重建令牌
    assert (live[0].item_count, live[0].approve_count) == (3, 0)  # 修前：(4, 0)
    assert sorted(t.assignee for t in _open(engine, iid, "vote")) == ["u1", "u2"]

    _complete_open(engine, iid)
    assert len(_open(engine, iid, "next")) == 1  # 下游只激活一次
    assert engine.runtime.get_instance(iid).state == "running"
    from tests.suite.invariants import assert_instance_ledger

    assert_instance_ledger(engine, iid)  # 继承基数下票数账也要平
    engine.close()


def test_unanimous_exit_still_passes_with_inherited_counts() -> None:
    """缺省全票出口：继承后 item=3/agree=2，撤回人重投即 3>=3，行为不回归。"""
    engine = _engine(None)
    iid = engine.runtime.start_process("inherit", start_user="u0")
    _complete_open(engine, iid)
    assert len(_open(engine, iid, "next")) == 1

    engine.task.withdraw(_agree_task_id(engine, iid, "u2"), actor="u2")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert (rebuilt.item_count, rebuilt.approve_count) == (3, 2)
    assert [t.assignee for t in _open(engine, iid, "vote")] == ["u2"]

    _complete_open(engine, iid)
    assert len(_open(engine, iid, "next")) == 1
    engine.close()


def test_unfinished_token_withdraw_keeps_same_token_vote_retract() -> None:
    """令牌未完结（尚未触发出口）：仍走同令牌减票，不新建令牌、不继承。"""
    engine = _engine("task.approve_count >= 2")
    iid = engine.runtime.start_process("inherit", start_user="u0")
    engine.task.complete(_open(engine, iid, "vote")[0].id, actor="u1")

    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    tokens = _vote_tokens(engine, iid)
    assert len(tokens) == 1 and tokens[0].state == "unfinished"
    assert (tokens[0].item_count, tokens[0].approve_count) == (3, 0)
    assert sorted(t.assignee for t in _open(engine, iid, "vote")) == ["u1", "u2", "u3"]
    engine.close()


def test_reject_finished_round_does_not_inherit() -> None:
    """否决侧完结的轮次不继承（保持单席重建）：count_base_token_id 为 NULL。"""
    engine = _engine(None, disapprove_exit="task.disapprove_count >= 1")
    iid = engine.runtime.start_process("inherit", start_user="u0")
    tasks = {t.assignee: t for t in _open(engine, iid, "vote")}
    engine.task.complete(tasks["u1"].id, actor="u1")
    engine.task.reject(tasks["u2"].id, actor="u2", comment="否决")
    assert [t.state for t in _vote_tokens(engine, iid)] == ["finished"]

    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    rebuilt = [t for t in _vote_tokens(engine, iid) if t.state == "unfinished"]
    assert len(rebuilt) == 1 and rebuilt[0].item_count == 1  # 单席重建（旧行为）
    with engine.session_factory() as session:
        row = session.get(TokenRow, rebuilt[0].id)
        assert row is not None and row.count_base_token_id is None
    engine.close()


@pytest.mark.parametrize("approve_exit", ["task.approve_count >= 2", None])
def test_withdrawn_vote_still_excluded_from_judgement_face(approve_exit: str | None) -> None:
    """继承只影响令牌计数：历史表决行仍按 vote_criteria 排除已撤票（prev_task）。"""
    engine = _engine(approve_exit)
    iid = engine.runtime.start_process("inherit", start_user="u0")
    for task in list(_open(engine, iid, "vote"))[:2]:
        engine.task.complete(task.id, actor=task.assignee)
    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    rows = engine.history.task_history(iid, limit=100)
    assert any(r.outcome == "withdrawn" and r.assignee == "u1" for r in rows)
    assert any(r.outcome == "agree" and r.assignee == "u1" for r in rows)  # 原票不改写
    engine.close()


def test_join_with_existing_open_task_still_retracts_inherited_vote() -> None:
    """来源：随机风暴 seed=20261037 账本抓到——并签早退跳过递减。

    u1 撤回后其重建待办被转给 u2；u2 再撤自己在原轮的票时，他在重建令牌上
    已有待办（早退分支不重复建行），但被撤的那票仍须从继承基数里减掉，
    否则冻结票继续计入同意数，出口按不存在的票达成。
    """
    engine = _engine(None, assignees=("'u1'", "'u2'"))
    iid = engine.runtime.start_process("inherit", start_user="u0")
    for user in ("u1", "u2"):
        engine.task.complete(_open(engine, iid, "vote")[0].id, actor=user)
    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert rebuilt.approve_count == 1  # u2 的冻结票

    engine.task.transfer(_open(engine, iid, "vote")[0].id, to_user="u2", actor="u1")
    engine.task.withdraw(_agree_task_id(engine, iid, "u2"), actor="u2")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert (rebuilt.item_count, rebuilt.approve_count) == (2, 0)  # 修前：(2, 1) 幻影票
    assert [t.assignee for t in _open(engine, iid, "vote")] == ["u2"]  # 不重复建行
    engine.close()


def test_add_countersigner_keeps_inherited_denominator() -> None:
    """继承令牌上加签：分母＝原轮应办数＋新增席位，不被名单重算冲小。"""
    engine = _engine(None, assignees=("'u1'", "'u2'"))
    iid = engine.runtime.start_process("inherit", start_user="u0")
    for user in ("u1", "u2"):
        engine.task.complete(_open(engine, iid, "vote")[0].id, actor=user)
    engine.task.withdraw(_agree_task_id(engine, iid, "u1"), actor="u1")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert (rebuilt.item_count, rebuilt.approve_count) == (2, 1)

    engine.task.add_countersigner(_open(engine, iid, "vote")[0].id, ["u_new"], actor="u2")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert rebuilt.item_count == 3  # 修前：按手动名单重算成 2，全票出口被提前达成
    # 再加原轮已有的人不重复占席
    engine.task.add_countersigner(_open(engine, iid, "vote")[0].id, ["u2"], actor="u2")
    rebuilt = next(t for t in _vote_tokens(engine, iid) if t.state == "unfinished")
    assert rebuilt.item_count == 3
    engine.close()
