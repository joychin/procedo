"""撤回重建策略注册表（behavior.py 契约整改 C6）：重建算法与行为声明解耦。

行为（NodeBehavior.plan_withdraw_rebuild）只产出数据化的 ``WithdrawRebuildPlan``
（``strategy`` 名称 + ``participants`` 席位参数）；本模块的策略对象承载具体重建算法。
引擎（task_rework）只经 ``cancels_source`` 属性与 ``rebuild`` 方法执行策略，不再按
策略名/布尔旗标分支。第三方扩展：实现 ``WithdrawRebuildStrategy`` 协议对象并注册到
``EngineConfig.withdraw_strategies``，自定义行为返回对应 ``strategy`` 即可。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from procedo.engine.withdraw.withdraw_support import (
    apply_inherited_counts,
    first_rebuilt_task,
    join_rebuilt_token,
    live_rebuilt_token,
)
from procedo.errors import ProcedoError
from procedo.runtime.behavior import RebuildStrategy, WithdrawRebuildPlan
from procedo.runtime.lifecycle import TokenState
from procedo.tasks.deadlines import carry_deadline_jobs_of

if TYPE_CHECKING:
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.engine.pipeline.ops import CommandContext
    from procedo.persistence.orm import ProcessInstanceRow, TaskHistoryRow, TaskRow, TokenRow

__all__ = [
    "RebuildRequest",
    "RebuildResult",
    "WithdrawRebuildRegistry",
    "WithdrawRebuildStrategy",
    "create_withdraw_rebuild_registry",
]


@dataclass(frozen=True)
class RebuildRequest:
    """一次源节点重建的完整输入（命令事务内只读快照 + 计划参数）。"""

    instance: ProcessInstanceRow
    node: FlowNode
    original_token: TokenRow
    history: TaskHistoryRow
    plan: WithdrawRebuildPlan
    actor: str
    comment: str


@dataclass(frozen=True)
class RebuildResult:
    """一次源节点重建的结果（供撤回主流程落事件与返回待办）。"""

    task: TaskRow
    token_id: str
    vote_retracted: bool = False
    count_base_token_id: str | None = None


class WithdrawRebuildStrategy(Protocol):
    """撤回重建策略协议：结构满足即可，无需继承特定基类。"""

    cancels_source: bool  # True＝源令牌未完结时先取消原令牌（串行整链换棒用）

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult: ...


def _unfinished_rebuild(
    kernel: Kernel, request: RebuildRequest, ctx: CommandContext
) -> RebuildResult:
    """原令牌未完：撤票减票、同令牌补建撤回人待办并承接时限 Job。"""
    session = ctx.session
    token = request.original_token
    token.approve_count = max(0, token.approve_count - 1)
    session.flush()
    task = kernel.create_task(
        session,
        request.instance,
        token,
        request.node,
        assignee=request.history.assignee,
        name=request.history.name,
    )
    carry_deadline_jobs_of(session, request.history.task_id, request.instance.id, task)
    return RebuildResult(task=task, token_id=token.id, vote_retracted=True)


def _finished_rebuild(
    kernel: Kernel,
    ctx: CommandContext,
    request: RebuildRequest,
    *,
    reject_flag: bool,
    inherit_counts: bool,
) -> RebuildResult:
    """原令牌已完结：优先并入已有非重报重建令牌，否则新建单席令牌（可选继承票数基数）。"""
    session = ctx.session
    node, token, history = request.node, request.original_token, request.history
    live = live_rebuilt_token(session, request.instance.id, node.code)
    if live is not None:
        task = join_rebuilt_token(
            kernel,
            ctx,
            request.instance,
            live,
            node,
            history,
            actor=request.actor,
            comment=request.comment,
        )
        return RebuildResult(task=task, token_id=live.id)
    rebuilt = kernel.activate(
        session,
        request.instance,
        node,
        source_activity_code=token.source_activity_code if reject_flag else None,
        manual_participants={node.code: [history.assignee]},
        reject_flag=reject_flag,
    )
    count_base: str | None = None
    if inherit_counts and token.approval_exit == "agree":
        # 仅同意侧完结的轮次继承基数；否决侧完结保持单席重建
        apply_inherited_counts(rebuilt, token)
        count_base = token.id
    task = first_rebuilt_task(kernel, session, request.instance.id, rebuilt.id, history.assignee)
    return RebuildResult(task=task, token_id=rebuilt.id, count_base_token_id=count_base)


class DefaultRebuildStrategy:
    """默认策略：原令牌未完减票补席；已完结并入已有重建令牌或新建单席令牌。"""

    cancels_source = False

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult:
        if request.original_token.state == TokenState.UNFINISHED.value:
            return _unfinished_rebuild(kernel, request, ctx)
        return _finished_rebuild(kernel, ctx, request, reject_flag=False, inherit_counts=False)


class SerialSuffixRebuildStrategy:
    """串行后缀重建：取消未完源令牌，按后缀名单新建令牌换棒。

    固定 ``reject_flag=False`` 与 ``source_activity_code=None`` 是刻意契约，不可改为继承源令牌：
    二者与 ``manual_participants`` 共同构成「手动名单撤回重建令牌」判据，供
    ``task_countersign_add.manual_roster``（加签分母按手动后缀而非定义重算）与
    ``live_rebuilt_token``（后续撤回并入重建令牌）识别；若继承源令牌的 ``reject_flag=True``，
    手动名单判据失效会导致加签重算分母、出口人数错算。

    源令牌 ``original_token.reject_flag=True``（如驳回到串行节点后重跑）时内置
    ``UserTaskBehavior`` 同样声明本策略，属合法组合——不得加「源令牌为驳回令牌即拒绝」校验。
    开始节点重报须用 ``RESUBMIT`` 而非本策略；误用 ``SERIAL_SUFFIX`` 会因开始节点不留待办，
    由 ``first_rebuilt_task`` 抛 ``TaskNotAvailableError`` 整笔回滚（响亮失败，非静默变语义）。
    """

    cancels_source = True

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult:
        session = ctx.session
        node, history = request.node, request.history
        suffix = list(request.plan.participants) or [history.assignee]
        rebuilt = kernel.activate(
            session,
            request.instance,
            node,
            source_activity_code=None,
            manual_participants={node.code: suffix},
            reject_flag=False,
        )
        task = first_rebuilt_task(kernel, session, request.instance.id, rebuilt.id, suffix[0])
        return RebuildResult(task=task, token_id=rebuilt.id)


class ResubmitRebuildStrategy:
    """发起人重报策略（开始节点 withdraw 重入）：重建「修改后重新提交」任务。"""

    cancels_source = False

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult:
        if request.original_token.state == TokenState.UNFINISHED.value:
            return _unfinished_rebuild(kernel, request, ctx)
        return _finished_rebuild(kernel, ctx, request, reject_flag=True, inherit_counts=False)


class ParallelInheritRebuildStrategy:
    """并行会签完结后撤回：新建令牌继承原轮票数基数（仅同意侧完结），只重开撤回人一席。"""

    cancels_source = False

    def rebuild(
        self, kernel: Kernel, ctx: CommandContext, request: RebuildRequest
    ) -> RebuildResult:
        if request.original_token.state == TokenState.UNFINISHED.value:
            return _unfinished_rebuild(kernel, request, ctx)
        return _finished_rebuild(kernel, ctx, request, reject_flag=False, inherit_counts=True)


class WithdrawRebuildRegistry:
    """撤回重建策略名 → 策略对象（实例级隔离，经 EngineConfig.withdraw_strategies 持有）。"""

    def __init__(self) -> None:
        self._strategies: dict[str, WithdrawRebuildStrategy] = {}

    def register(
        self,
        name: RebuildStrategy | str,
        strategy: WithdrawRebuildStrategy,
        *,
        replace: bool = False,
    ) -> None:
        key = str(name)
        if not key:
            raise ValueError("撤回重建策略名不能为空")
        if key in self._strategies and not replace:
            raise ValueError(f"撤回重建策略 {key!r} 已注册（如需覆盖请 replace=True）")
        self._strategies[key] = strategy

    def resolve(self, name: RebuildStrategy | str) -> WithdrawRebuildStrategy:
        key = str(name)
        strategy = self._strategies.get(key)
        if strategy is None:
            raise ProcedoError(
                f"未注册的撤回重建策略：{key!r}（已注册：{sorted(self._strategies)}）"
            )
        return strategy

    def names(self) -> tuple[str, ...]:
        return tuple(self._strategies)


def create_withdraw_rebuild_registry() -> WithdrawRebuildRegistry:
    """创建含四种内置策略的新注册表（策略名与行为声明一一对应）。"""
    registry = WithdrawRebuildRegistry()
    registry.register(RebuildStrategy.DEFAULT, DefaultRebuildStrategy())
    registry.register(RebuildStrategy.SERIAL_SUFFIX, SerialSuffixRebuildStrategy())
    registry.register(RebuildStrategy.RESUBMIT, ResubmitRebuildStrategy())
    registry.register(RebuildStrategy.PARALLEL_INHERIT, ParallelInheritRebuildStrategy())
    return registry
