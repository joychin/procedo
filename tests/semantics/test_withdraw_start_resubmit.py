"""发起人重报票撤回与重建取任务回归（来源：behavior-withdraw-redesign.md，2026-12-30）。

来源：随机动作风暴 seed=20261019 暴露三处耦合——
1. `start` 节点在 `reject_flag=True` 时的「修改后重新提交」任务默认 `task_type="approval"`，
   发起人办结它是合法 `agree` 票，撤回重建开始节点必须带 `reject_flag=True` 与重报票语义，
   否则开始节点立即完结并无参继续下流（open_tasks 空、原实现抛裸 IndexError）。
2. 重建令牌丢失 `source_activity_code` 会让发起人后续「驳回」找不到回退目标。
3. 并入既有重建令牌时，同一办理人已有打开待办不得再重复建一行。
"""

from __future__ import annotations

import pytest

from procedo.api import EngineConfig, FlowBuilder, ProcessEngine
from procedo.engine.withdraw.withdraw_support import first_rebuilt_task
from procedo.errors import TaskNotAvailableError


def _engine_with_reject_to_start() -> ProcessEngine:
    definition = (
        FlowBuilder("start_withdraw", "发起人重报撤回")
        .start("start")
        .user_task("review", "复核", assignee="'u_rev'", reject_target="start")
        .end("end")
        .flow("start", "review")
        .flow("review", "end")
        .build()
    )
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(definition)
    return engine


def test_withdraw_start_resubmit_vote_restores_initiator_task_with_context() -> None:
    engine = _engine_with_reject_to_start()
    iid = engine.runtime.start_process("start_withdraw", start_user="u_owner")
    review_task = engine.task.list_tasks(assignee="u_rev")[0]
    engine.task.reject(review_task.id, actor="u_rev", comment="退回修改")

    start_tasks = engine.task.list_tasks(assignee="u_owner", instance_id=iid)
    assert len(start_tasks) == 1  # 发起人「修改后重新提交」待办
    engine.task.complete(start_tasks[0].id, actor="u_owner", variables={"v": 2})
    # 流程已推进回 review，但发起人对自己的重报票可撤回
    open_tasks = engine.task.list_tasks(instance_id=iid)
    assert [t.activity_code for t in open_tasks] == ["review"]

    engine.task.withdraw(start_tasks[0].id, actor="u_owner")
    rebuilt_open = engine.task.list_tasks(instance_id=iid)
    start_open = [t for t in rebuilt_open if t.activity_code == "start"]
    assert len(start_open) == 1
    assert start_open[0].assignee == "u_owner"
    # 其余下游在途 review 待办被取消
    assert all(t.activity_code == "start" for t in rebuilt_open)

    # 重建的重报令牌仍保留驳回上下文：发起人既可以修改后再次提交，也可以驳回
    engine.task.complete(start_open[0].id, actor="u_owner", variables={"v": 3})
    review_again = [
        t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "review"
    ]
    assert len(review_again) == 1
    engine.close()


def test_first_rebuilt_task_raises_domain_error_when_node_finishes_instantly() -> None:
    class _NoOpenKernel:
        def tasks(self, session, instance_id, token_id=None):
            return []

    with pytest.raises(TaskNotAvailableError, match="未产生可办理任务"):
        first_rebuilt_task(_NoOpenKernel(), None, "inst-1", "tok-1", "u_a")
