"""撤回重建与加签分母（2026-12-28，随机动作风暴偶发失败排查发现）。

来源：同节点两票先后撤回，第二次撤回又新建了一张令牌——一个顺序节点上两张在办
令牌，先办结的一张把流程推向下流，另一张留在原地把流程劈成两路（随机风暴里
进一步演变成「出口不可达挂起 → 跳过 → 下游二次激活 → 实例完成残留活令牌」）。
连带发现：撤回重建的令牌以手动名单创建（名单＝撤回人），加签重算分母却按定义
取人表达式——定义里的人不在这张令牌上，分母多算 1，票永远凑不齐。
"""

from __future__ import annotations

from flowork.api import EngineConfig, FlowBuilder, ProcessEngine
from flowork.tasks.models import TokenInfo


def _engine(assignee: str = "'u1'") -> ProcessEngine:
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("dw", "撤回重建")
        .start()
        .user_task("quick", "快审", assignee=assignee)
        .user_task("next", "下一站", assignee="'u9'")
        .end("e", "结束")
        .flow("start", "quick")
        .flow("quick", "next")
        .flow("next", "e")
        .build()
    )
    return engine


def _live(engine: ProcessEngine, iid: str, code: str) -> list[TokenInfo]:
    return [
        t for t in engine.history.tokens(iid) if t.activity_code == code and t.state == "unfinished"
    ]


def _tasks(engine: ProcessEngine, iid: str, code: str) -> list:
    return [t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == code]


def _withdraw_agrees(engine: ProcessEngine, iid: str, code: str) -> list[str]:
    """撤回该节点全部同意票，返回每次撤回后的在办令牌数（按撤回序）。"""
    seen: list[str] = []
    for row in engine.history.task_history(iid, limit=100):
        if row.activity_code != code or row.outcome != "agree":
            continue
        engine.task.withdraw(row.task_id, actor=row.assignee)
        seen.append(",".join(sorted(t.assignee or "" for t in _tasks(engine, iid, code))))
    return seen


def test_second_withdraw_joins_the_rebuilt_token() -> None:
    """两人票都撤回：节点上只留一张在办令牌，两人待办同挂其上；办结后只推进一次。"""
    engine = _engine()
    iid = engine.runtime.start_process("dw", start_user="u0")
    first = _tasks(engine, iid, "quick")[0]
    engine.task.add_countersigner(first.id, ["u2"], actor="u1")
    for task in _tasks(engine, iid, "quick"):
        engine.task.complete(task.id, actor=task.assignee)

    assert _withdraw_agrees(engine, iid, "quick") == ["u1", "u1,u2"]
    live = _live(engine, iid, "quick")
    assert len(live) == 1 and live[0].item_count == 2
    assert len({t.token_id for t in _tasks(engine, iid, "quick")}) == 1

    for task in _tasks(engine, iid, "quick"):
        engine.task.complete(task.id, actor=task.assignee)
    assert _live(engine, iid, "quick") == []
    assert len(_live(engine, iid, "next")) == 1  # 下游只激活一次
    assert [t.assignee for t in _tasks(engine, iid, "next")] == ["u9"]
    withdrawn = [
        e.payload
        for e in engine.history.events(iid, limit=None)
        if e.event_name == "task_withdrawn"
    ]
    assert [p["new_token"] for p in withdrawn] == [live[0].id, live[0].id]  # 第二次撤回并入同一张
    assert [p["vote_retracted"] for p in withdrawn] == [False, False]
    engine.close()


def test_countersign_denominator_counts_the_rebuilt_tokens_own_roster() -> None:
    """定义取人 carol、票转给 dan；dan 撤回后加签 erin：席位 2（dan、erin），不把 carol 算进去。"""
    engine = _engine(assignee="'carol'")
    iid = engine.runtime.start_process("dw", start_user="u0")
    engine.task.transfer(_tasks(engine, iid, "quick")[0].id, to_user="dan", actor="carol")
    engine.task.complete(_tasks(engine, iid, "quick")[0].id, actor="dan")
    assert len(_live(engine, iid, "next")) == 1

    _withdraw_agrees(engine, iid, "quick")
    rebuilt = _live(engine, iid, "quick")
    assert len(rebuilt) == 1 and rebuilt[0].item_count == 1
    engine.task.add_countersigner(_tasks(engine, iid, "quick")[0].id, ["erin"], actor="dan")
    assert _live(engine, iid, "quick")[0].item_count == 2  # 修前 3：carol 被按定义名单算进分母

    for task in _tasks(engine, iid, "quick"):
        engine.task.complete(task.id, actor=task.assignee)
    instance = engine.runtime.get_instance(iid)
    assert instance.state == "running"  # 修前：2/3 全票不可达 → 挂起+故障单
    assert [t.state for t in engine.history.tokens(iid) if t.activity_code == "quick"] == [
        "finished",
        "finished",
    ]
    engine.close()


def test_withdraw_on_paused_instance_names_the_real_reason() -> None:
    """暂停只是冻结（恢复后可撤）：拒绝理由不得说成「实例已结束」。

    来源：随机动作风暴的动作序列——实例暂停期间两次撤回，日志一律记「实例已结束，
    不可撤回」，紧接着恢复实例后撤回即成功，措辞与事实矛盾、误导排障。
    """
    import pytest

    from flowork.api import FloworkError

    engine = _engine()
    iid = engine.runtime.start_process("dw", start_user="u0")
    engine.task.complete(_tasks(engine, iid, "quick")[0].id, actor="u1")
    engine.runtime.pause_process(iid, actor="admin")
    row = engine.history.task_history(iid, limit=100)[0]

    with pytest.raises(FloworkError, match="暂停或挂起"):
        engine.task.withdraw(row.task_id, actor="u1")

    engine.runtime.resume_process(iid, actor="admin")
    engine.task.withdraw(row.task_id, actor="u1")  # 恢复后同一票可撤
    assert len(_live(engine, iid, "quick")) == 1
    engine.close()
