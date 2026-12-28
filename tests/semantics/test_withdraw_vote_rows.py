"""撤回只接受表决行（全仓 review 2026-12-28 P0-1）。

修前 `_withdraw` 只校验 outcome=agree 与 acted_by 本人、不校验 task_type：
咨询人把意见交回（task_type=consult, outcome=agree）后调 withdraw 可通过，
并在主节点令牌上拿到一条 approval 待办——咨询人凭空投出一票，原审批人
随后被 auto_pass，流程继续推进（绕过审批人，实测试探见
docs_research/全仓review-2026-12-28.md）。
"""

from __future__ import annotations

import pytest

from flowork.api import FlowBuilder, ProcessEngine
from flowork.errors import TaskNotAvailableError


def _flow():
    return (
        FlowBuilder("wd_vote")
        .start()
        .user_task("review", assignee="'u_a'")
        .user_task("mgr", assignee="'u_m'")
        .end()
        .connect("start", "review")
        .connect("review", "mgr")
        .connect("mgr", "end")
        .build()
    )


def test_withdraw_rejects_consult_opinion_row() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(_flow())
    instance_id = engine.runtime.start_process("wd_vote", start_user="u_s")
    main = engine.task.list_tasks(instance_id=instance_id)[0]
    consult = engine.task.consult(main.id, ["u_c"], actor="u_a")[0]
    engine.task.complete_consult(consult.id, actor="u_c", opinion="agree")

    with pytest.raises(TaskNotAvailableError, match=r"咨询|表决|审批"):
        engine.task.withdraw(consult.id, actor="u_c")

    # 主节点令牌计数不变、没有给咨询人生成审批待办
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "review")
    assert (token.approve_count, token.item_count) == (0, 1)
    assert engine.task.list_tasks(instance_id=instance_id)[0].assignee == "u_a"
    assert engine.runtime.get_instance(instance_id).state == "running"
    engine.close()


def test_withdraw_still_allows_approval_vote() -> None:
    """对照：真正的审批票仍可撤回（收口没有收紧过头）。"""

    engine = ProcessEngine()
    engine.repository.deploy(_flow())
    instance_id = engine.runtime.start_process("wd_vote", start_user="u_s")
    main = engine.task.list_tasks(instance_id=instance_id)[0]
    engine.task.complete(main.id, actor="u_a")
    engine.task.withdraw(main.id, actor="u_a")
    revived = engine.task.list_tasks(instance_id=instance_id)[0]
    assert (revived.assignee, revived.activity_code) == ("u_a", "review")
    engine.close()
