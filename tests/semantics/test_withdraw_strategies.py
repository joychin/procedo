"""S5 撤回重建策略注册表契约测试（behavior.py 契约评审整改批次 S5）。

覆盖：
- 行为 plan 只声明 strategy/participants 纯数据，内置行为映射到对应内置策略；
- 撤回主流程源码不含策略名/reject_flag/inherit_counts 分支（引擎对重建形态零分支）；
- 注册表重复/未知守卫与实例隔离；
- 第三方注册第 5 种自定义策略 + 自定义行为返回该策略名，端到端跑通撤回重建。
"""

from __future__ import annotations

import inspect
from dataclasses import fields
from typing import TYPE_CHECKING, Literal

import pytest

from procedo.api import (
    EngineConfig,
    FlowBuilder,
    MultiInstance,
    ProcedoError,
    ProcessEngine,
    RebuildStrategy,
    WithdrawRebuildPlan,
    create_registry,
)
from procedo.definitions.builtin import StartSpec, UserTaskSpec
from procedo.engine.withdraw.task_rework import TaskReworkMixin
from procedo.engine.withdraw.withdraw_strategies import (
    RebuildRequest,
    RebuildResult,
    create_withdraw_rebuild_registry,
)
from procedo.runtime.behavior import InMemoryNodeContext
from procedo.tasks.behaviors import StartBehavior
from procedo.tasks.user_task import UserTaskBehavior

if TYPE_CHECKING:
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.engine.pipeline.ops import CommandContext

# 来源：behavior.py 契约评审整改批次 S5——错误机制：新增重建形态被迫在引擎写 if/else


def test_plan_is_pure_strategy_and_participants_data() -> None:
    assert [f.name for f in fields(WithdrawRebuildPlan)] == ["strategy", "participants"]
    default_plan = WithdrawRebuildPlan()
    assert default_plan.strategy == RebuildStrategy.DEFAULT and default_plan.participants == ()

    start_plan = StartBehavior(StartSpec(code="s", name="s")).plan_withdraw_rebuild(
        InMemoryNodeContext(StartSpec(code="s", name="s")), actor="u1"
    )
    assert start_plan.strategy == RebuildStrategy.RESUBMIT

    parallel_spec = UserTaskSpec(
        code="v", name="v", assignees=["'u1'"], multi_instance=MultiInstance(mode="parallel")
    )
    assert (
        UserTaskBehavior(parallel_spec)
        .plan_withdraw_rebuild(InMemoryNodeContext(parallel_spec), actor="u1")
        .strategy
        == RebuildStrategy.PARALLEL_INHERIT
    )


def test_task_rework_has_zero_strategy_name_or_flag_branches() -> None:
    source = inspect.getsource(TaskReworkMixin._withdraw)
    for forbidden in ("serial_suffix", "inherit_counts", "reject_flag", "plan.mode"):
        assert forbidden not in source, f"撤回主流程残留策略分支关键词：{forbidden}"


class _RecordingStrategy:
    cancels_source = False

    def __init__(self, target_assignee: str = "u_redirect") -> None:
        self.target_assignee = target_assignee

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult:
        # 自定义重建语义：不复原原办理人，而是在源节点为指定人新建令牌与待办
        token = kernel.create_token(
            ctx.session,
            request.instance,
            request.node.code,
            manual_participants={request.node.code: [self.target_assignee]},
        )
        task = kernel.create_task(
            ctx.session,
            request.instance,
            token,
            request.node,
            assignee=self.target_assignee,
            name=request.node.name or request.node.code,
        )
        return RebuildResult(task=task, token_id=token.id, vote_retracted=False)


def test_registry_duplicate_unknown_and_isolation() -> None:
    r1 = create_withdraw_rebuild_registry()
    r2 = create_withdraw_rebuild_registry()
    custom = _RecordingStrategy()

    r1.register("redirect", custom)
    assert "redirect" in r1.names() and "redirect" not in r2.names()
    with pytest.raises(ValueError, match="已注册"):
        r1.register("redirect", custom)
    replacement = _RecordingStrategy("u2")
    r1.register("redirect", replacement, replace=True)
    assert r1.resolve("redirect") is replacement

    with pytest.raises(ProcedoError, match="未注册的撤回重建策略"):
        r1.resolve("nonexistent")
    with pytest.raises(ValueError, match="不能为空"):
        r1.register("", custom)

    # 结构协议校验：_RecordingStrategy 满足 WithdrawRebuildStrategy 结构
    from procedo.api import WithdrawRebuildStrategy

    strategy: WithdrawRebuildStrategy = custom
    assert strategy.cancels_source is False


class _CustomVoteSpec(UserTaskSpec):
    kind: Literal["custom_vote"] = "custom_vote"


class _RedirectPlanUserTask(UserTaskBehavior):
    """自定义行为：源节点是 ``a`` 时声明使用第 5 种自定义重建策略。"""

    spec_cls = _CustomVoteSpec
    spec: _CustomVoteSpec

    def plan_withdraw_rebuild(self, ctx, *, actor: str) -> WithdrawRebuildPlan:
        if ctx.node.code == "a":
            return WithdrawRebuildPlan(strategy="redirect_assignee", participants=("u_redirect",))
        return super().plan_withdraw_rebuild(ctx, actor=actor)


def test_custom_fifth_strategy_end_to_end_without_engine_change() -> None:
    registry = create_registry()
    registry.register("custom_vote", _CustomVoteSpec, _RedirectPlanUserTask)

    strategies = create_withdraw_rebuild_registry()
    strategies.register("redirect_assignee", _RecordingStrategy("u_redirect"))

    engine = ProcessEngine(EngineConfig(node_registry=registry, withdraw_strategies=strategies))
    engine.repository.deploy(
        FlowBuilder("redirect_demo", "自定义撤回策略")
        .start()
        .node("a", kind="custom_vote", name="节点A", assignee="'u1'")
        .user_task("b", "节点B", assignee="'u9'")
        .end("e")
        .flow("start", "a")
        .flow("a", "b")
        .flow("b", "e")
        .build()
    )
    iid = engine.runtime.start_process("redirect_demo", start_user="u1", business_key="biz-1")
    open_a = [t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "a"]
    assert len(open_a) == 1 and open_a[0].assignee == "u1"
    done_a = engine.task.complete(open_a[0].id, actor="u1")
    # 找到节点 a 刚完结的同意任务
    a_task_id = next(
        r.task_id
        for r in engine.history.task_history(iid, limit=50)
        if r.activity_code == "a" and r.outcome == "agree"
    )
    assert a_task_id == done_a.task_id

    withdrawn = engine.task.withdraw(a_task_id, actor="u1", comment="换人重办")
    # 第 5 种策略把撤回后的待办重建给了 u_redirect 而非原办理人 u1
    assert withdrawn.assignee == "u_redirect" and withdrawn.activity_code == "a"
