"""并发撤回同一票竞态测试 T17（来源：behavior-withdraw-redesign.md §14 T17，2026-12-30）。

双副本文件库 + Barrier 同时起跑：两个线程并发撤回同一张同意票，必须恰一个成功、
败方为领域异常，历史只追加一条 withdrawn，令牌 approve_count 只减一次、本人只多一条待办。
"""

from __future__ import annotations

import threading
from typing import Any

from procedo.api import FlowBuilder, MultiInstance
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import ProcedoError


def test_concurrent_withdraw_same_vote_exactly_once(edge_engines) -> None:
    setup: ProcessEngine = edge_engines("withdraw_race")
    setup.repository.deploy(
        FlowBuilder("wd_race")
        .start()
        .user_task(
            "a",
            assignees=["'u_a'", "'u_b'", "'u_c'"],
            multi_instance=MultiInstance(mode="parallel"),
        )
        .user_task("d", assignee="'u_d'")
        .end()
        .connect("start", "a")
        .connect("a", "d")
        .connect("d", "end")
        .build()
    )
    iid = setup.runtime.start_process("wd_race", start_user="u_s")
    vote_task_id = ""
    for user in ("u_a", "u_c"):
        t = setup.task.list_tasks(instance_id=iid, assignee=user)[0]
        if user == "u_a":
            vote_task_id = t.id
        setup.task.complete(t.id, actor=user)
    # 3 人会签已 2 票 agree、出口未达成，原令牌 approve_count=2 且仍 UNFINISHED
    vote_hist = next(h for h in setup.history.task_history(iid, limit=None) if h.outcome == "agree")
    original_token_id = vote_hist.token_id

    replica_x: ProcessEngine = edge_engines("withdraw_race")
    replica_y: ProcessEngine = edge_engines("withdraw_race")
    barrier = threading.Barrier(2)
    results: list[Any] = [None, None]

    def _withdraw(idx: int, engine: ProcessEngine) -> None:
        barrier.wait(timeout=10)
        try:
            results[idx] = (True, engine.task.withdraw(vote_task_id, actor="u_a"))
        except ProcedoError as exc:
            results[idx] = (False, type(exc))
        except Exception as exc:  # 非领域异常（如裸数据库错）直接暴露为测试失败
            results[idx] = (False, exc)

    t1 = threading.Thread(target=_withdraw, args=(0, replica_x))
    t2 = threading.Thread(target=_withdraw, args=(1, replica_y))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    winners = [entry for entry in results if entry[0]]
    losers = [entry for entry in results if not entry[0]]
    assert len(winners) == 1, f"并发撤回同票应恰一次成功：{results!r}"
    for _, loser in losers:
        assert isinstance(loser, type) and issubclass(loser, ProcedoError), repr(loser)

    histories = [
        h
        for h in setup.history.task_history(iid, limit=None)
        if h.task_id == vote_task_id and h.outcome == "withdrawn"
    ]
    assert len(histories) == 1  # 只追加一条 withdrawn 行

    with setup.session_factory() as session:
        from procedo.persistence.orm import TokenRow

        token = session.get(TokenRow, original_token_id)
        assert token is not None
        assert token.approve_count == 1  # 2 → 1，只减一次（不是 0）

    open_a = [
        t for t in setup.task.list_tasks(instance_id=iid, assignee="u_a") if t.activity_code == "a"
    ]
    assert len(open_a) == 1  # 本人只有一条重建待办
