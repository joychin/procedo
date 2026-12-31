"""撤回面（TaskService 组合件，入口 engine.task.withdraw 不变）。

行为契约与撤回重构 v3（2026-12-30）：
- 仅本人 approval+agree 可撤；未办理者只能驳回；追加 withdrawn 行不改原票；
- 引擎不做「下游已进展即禁撤」的业务判断，下游按重跑语义取消重建；
- 撤销钩子 best-effort 隔离；源节点重建策略由行为 ``plan_withdraw_rebuild`` 声明。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.engine.pipeline.ops import CommandContext
from procedo.errors import TaskNotAvailableError
from procedo.events.domain import DomainEvent
from procedo.persistence.orm import ProcessInstanceRow, TaskHistoryRow, TokenRow
from procedo.runtime.lifecycle import (
    FROZEN_INSTANCE_STATES,
    TERMINAL_INSTANCE_STATES,
    InstanceState,
    TokenState,
)
from procedo.tasks.models import TaskInfo

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.persistence.orm import TaskRow

__all__ = ["TaskReworkMixin"]


class TaskReworkMixin:
    """撤回；宿主 TaskService 提供 _engine 与共享助手（_task_info 等）。"""

    _engine: ProcessEngine

    def _task_info(self, task: TaskRow) -> TaskInfo:
        raise NotImplementedError

    def withdraw(self, task_id: str, actor: str, comment: str = "") -> TaskInfo:
        """撤回本人已办任务：收回本人当次同意，流程回到本节点，下游按重跑语义处理。"""
        result: TaskInfo = self._engine.execute(
            lambda ctx: self._withdraw(ctx, task_id, actor, comment)
        )
        return result

    def _withdraw(self, ctx: CommandContext, task_id: str, actor: str, comment: str) -> TaskInfo:
        from procedo.definitions.graph import downstream_basin
        from procedo.engine.withdraw.withdraw_hooks import invoke_withdraw_hook
        from procedo.engine.withdraw.withdraw_strategies import RebuildRequest
        from procedo.engine.withdraw.withdraw_support import (
            append_withdrawal_row,
            assert_source_round_current,
            assert_vote_not_withdrawn,
            emit_downstream_withdraw_events,
            supersede_subscriptions_of_tokens,
        )
        from procedo.runtime.behavior import WithdrawReason
        from procedo.tasks.candidates import person_key

        session = ctx.session
        kernel = self._engine.kernel_for(ctx)
        rows = list(
            session.scalars(
                select(TaskHistoryRow)
                .where(TaskHistoryRow.task_id == task_id)
                .order_by(TaskHistoryRow.created_at.desc(), TaskHistoryRow.id.desc())
            )
        )
        originals = [r for r in rows if r.outcome != "withdrawn"]
        history = originals[0] if originals else None
        if history is None:
            raise TaskNotAvailableError(f"撤回目标任务不存在：{task_id}")
        if history.task_type != "approval":
            raise TaskNotAvailableError(f"仅可撤回本人表决的审批任务，任务类型不符：{task_id}")
        if history.outcome != "agree":
            raise TaskNotAvailableError(
                f"仅可撤回本人同意的审批表决，当前结果 {history.outcome} 不可撤回：{task_id}"
            )
        if person_key(history.acted_by) != person_key(actor):
            raise TaskNotAvailableError(f"仅本人可撤回本人的办理：actor={actor}")

        instance = session.get(ProcessInstanceRow, history.instance_id)
        if instance is None:
            raise TaskNotAvailableError(f"实例不存在：{history.instance_id}")
        if instance.state in FROZEN_INSTANCE_STATES:
            raise TaskNotAvailableError("实例已暂停或挂起，恢复后才可撤回")
        if instance.state != InstanceState.RUNNING.value:
            raise TaskNotAvailableError(f"实例已终态（{instance.state}），不可撤回")
        ctx.touch(instance)
        session.flush()  # 乐观锁先行抢占，避免并发撤回同票双双通过检查

        assert_vote_not_withdrawn(session, history.task_id)
        original_token = session.get(TokenRow, history.token_id)
        if original_token is None:
            raise TaskNotAvailableError(f"原令牌不存在：{history.token_id}")
        node = kernel.definition_of(session, instance).node(history.activity_code)
        if node is None:
            raise TaskNotAvailableError(f"节点不存在：{history.activity_code}")
        # F-P1-01（仅当前有效轮可撤）：在任何重建计划、钩子与写库之前拦截跨轮旧票
        assert_source_round_current(session, instance.id, original_token)
        behavior = kernel.behavior_of(node)
        plan = behavior.plan_withdraw_rebuild(
            RuntimeNodeContext(kernel, session, instance, node, original_token), actor=actor
        )

        withdrawal_row = append_withdrawal_row(
            session, kernel, history, actor=actor, comment=comment
        )

        # 受影响下游令牌（不含源节点）：下游盆内未完令牌 + 源令牌之后完结的下游令牌。
        basin = downstream_basin(kernel.definition_of(session, instance), node.code) - {node.code}
        all_tokens = kernel.tokens(session, instance.id)
        affected = [
            t
            for t in all_tokens
            if t.activity_code in basin
            and (
                t.state == TokenState.UNFINISHED.value
                or (t.state == TokenState.FINISHED.value and t.token_no > original_token.token_no)
            )
        ]
        affected.sort(key=lambda t: t.token_no)

        # 先跑源节点撤销钩子，再逐个通知受影响下游（保存点隔离，失败不阻断）。
        invoke_withdraw_hook(
            kernel,
            ctx,
            session,
            instance,
            node,
            original_token,
            reason=WithdrawReason.SOURCE_WITHDRAWN,
            target_history_id=withdrawal_row.id,
            actor=actor,
        )
        for token_row in affected:
            target_node = kernel.definition_of(session, instance).node(token_row.activity_code)
            if target_node is not None:
                invoke_withdraw_hook(
                    kernel,
                    ctx,
                    session,
                    instance,
                    target_node,
                    token_row,
                    reason=WithdrawReason.UPSTREAM_WITHDRAWN,
                    target_history_id=withdrawal_row.id,
                    actor=actor,
                )

        cancelled_effects: list[tuple[str, str, list[str]]] = []
        completed_effects: list[tuple[str, str]] = []
        for token_row in affected:
            if token_row.state == TokenState.UNFINISHED.value:
                token_row_children = list(
                    session.scalars(
                        select(ProcessInstanceRow.id).where(
                            ProcessInstanceRow.parent_token_id == token_row.id,
                            ProcessInstanceRow.state.not_in(sorted(TERMINAL_INSTANCE_STATES)),
                        )
                    )
                )
                kernel.cancel_token(session, token_row, actor=actor, cause="withdraw")
                cancelled_effects.append(
                    (token_row.activity_code, token_row.id, token_row_children)
                )
            else:
                completed_effects.append((token_row.activity_code, token_row.id))

        # 撤回重建交给策略注册表：引擎只读 cancels_source 属性与调用 rebuild，不判策略名。
        strategy = kernel.config.withdraw_strategies.resolve(plan.strategy)
        if strategy.cancels_source and original_token.state == TokenState.UNFINISHED.value:
            # 串行等换棒策略：源令牌（含其上未办的后缀席位）整体取消
            kernel.cancel_token(session, original_token, actor=actor, cause="withdraw")

        supersede_subscriptions_of_tokens(session, [t.id for t in affected] + [original_token.id])
        rebuilt = strategy.rebuild(
            kernel,
            ctx,
            RebuildRequest(
                instance=instance,
                node=node,
                original_token=original_token,
                history=history,
                plan=plan,
                actor=actor,
                comment=comment,
            ),
        )
        new_task = rebuilt.task
        vote_retracted = rebuilt.vote_retracted
        new_token_id = rebuilt.token_id
        count_base = rebuilt.count_base_token_id

        kernel.record_event(
            DomainEvent.TASK_WITHDRAWN,
            {
                "task_id": task_id,
                "activity_code": history.activity_code,
                "actor": actor,
                "comment": comment,
                "token_id": history.token_id,
                "vote_retracted": vote_retracted,
                "new_token": None if vote_retracted else new_token_id,
                "new_token_id": new_token_id,
                "new_task_id": new_task.id,
                "withdrawal_history_id": withdrawal_row.id,
                "target_history_id": history.id,
                "count_base_token_id": count_base,
                "effect": "cancelled",
            },
            instance.id,
        )
        kernel.record_event(
            DomainEvent.NODE_WITHDRAWN,
            {
                "activity_code": node.code,
                "token_id": original_token.id,
                "effect": "source",
                "actor": actor,
                "target_history_id": history.id,
                "origin_activity_code": node.code,
                "origin_task_id": task_id,
                "cause": "withdraw",
            },
            instance.id,
        )
        emit_downstream_withdraw_events(
            kernel,
            instance,
            origin_activity_code=node.code,
            origin_task_id=task_id,
            target_history_id=history.id,
            actor=actor,
            cancelled_effects=cancelled_effects,
            completed_effects=completed_effects,
        )
        return self._task_info(new_task)
