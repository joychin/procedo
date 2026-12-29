"""撤回面（TaskService 组合件，入口 engine.task.withdraw 不变）。

加签拆至 task_countersign_add.py、协办拆至 task_assist.py；本文件保留撤回（含同令牌撤票重建）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from procedo.engine.ops import CommandContext
from procedo.errors import TaskNotAvailableError
from procedo.events.domain import DomainEvent
from procedo.persistence.orm import TaskHistoryRow, TokenRow
from procedo.runtime.lifecycle import FROZEN_INSTANCE_STATES, InstanceState, TokenState
from procedo.tasks.models import TaskInfo

if TYPE_CHECKING:
    from procedo.engine.engine import ProcessEngine
    from procedo.persistence.orm import ProcessInstanceRow, TaskRow

__all__ = ["TaskReworkMixin"]


class TaskReworkMixin:
    """加签/撤回；宿主 TaskService 提供 _engine 与共享助手（_ready_task/_clone_task 等）。"""

    _engine: ProcessEngine

    def _instance(self, ctx: CommandContext, instance_id: str) -> ProcessInstanceRow:
        """实例加载由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def _ready_task(
        self,
        ctx: CommandContext,
        task_id: str,
        expected_type: str | None = None,
        *,
        action: str | None = None,
    ) -> TaskRow:
        """待办加载与守卫（含动作表判定）由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def _clone_task(
        self,
        ctx: CommandContext,
        task: TaskRow,
        *,
        assignee: str,
        operator: str,
        task_type: str | None = None,
        root: str | None = None,
    ) -> TaskRow:
        """任务克隆由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def _task_info(self, task: TaskRow) -> TaskInfo:
        """任务视图由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def withdraw(self, task_id: str, actor: str, comment: str = "") -> TaskInfo:
        """撤回本人已办任务：取消其后已激活的下游令牌，并在原节点重建待办。"""
        result: TaskInfo = self._engine.execute(
            lambda ctx: self._withdraw(ctx, task_id, actor, comment)
        )
        return result

    def _withdraw(self, ctx: CommandContext, task_id: str, actor: str, comment: str) -> TaskInfo:
        from sqlalchemy import select

        history = ctx.session.scalars(
            select(TaskHistoryRow).where(TaskHistoryRow.task_id == task_id)
        ).first()
        from procedo.tasks.candidates import person_key

        if (
            history is None
            # 撤回只接受表决行（审批类 + agree）：咨询/协办意见不是投票，
            # 若放行会在主节点令牌上重建 approval 待办=咨询人凭空得票
            or history.task_type != "approval"
            or history.outcome != "agree"
            or person_key(history.acted_by) != person_key(actor)
        ):
            raise TaskNotAvailableError(
                f"任务不可撤回（未办理/非本人/非同意；咨询与协办意见不可撤回）：{task_id}"
            )
        instance = self._instance(ctx, history.instance_id)
        if instance.state != InstanceState.RUNNING.value:
            if instance.state in FROZEN_INSTANCE_STATES:
                # 暂停/挂起只是冻结（恢复后可撤），措辞不得说成「已结束」
                raise TaskNotAvailableError("实例已暂停或挂起，恢复后才可撤回")
            raise TaskNotAvailableError("实例已结束，不可撤回")
        ctx.touch(instance)
        kernel = self._engine.kernel_for(ctx)
        from procedo.engine.withdraw_support import assert_downstream_idle

        assert_downstream_idle(self._engine, ctx, instance, history.activity_code)
        # 重复撤回守卫：本人在本节点已有
        # 在办待办＝上次撤回已生效（重建任务未办），再撤会产生双令牌双待办
        # （其一永久无人收口）。只认本人在办——并行会签他人的任务同节点在办
        # 不拦合法撤票。
        from procedo.persistence.orm import TaskRow

        own_live = next(
            (
                row
                for row in ctx.session.scalars(
                    select(TaskRow).where(
                        TaskRow.instance_id == instance.id,
                        TaskRow.activity_code == history.activity_code,
                    )
                )
                # person_key 互认：user: 前缀与裸 id 是同一人（claim/候选同口径）
                if person_key(row.assignee) == person_key(history.assignee)
            ),
            None,
        )
        if own_live is not None:
            raise TaskNotAvailableError(
                f"节点 {history.activity_code} 已有你的在办待办（上次撤回已生效），"
                f"不能重复撤回：{own_live.id}"
            )
        # 一票一撤（动作风暴 DoD seed=20261078 发现）：上述「本人在办」是代理
        # 判据，重建待办被转走/办结后即失效——同一 agree 行可被二次撤回，票数
        # 二次回退（计数被 max(0,·) 钳住但 task_withdrawn 双发）账目漂移。
        # 事件守卫：该任务已有 task_withdrawn 留痕 → 拒绝（撤回只可一次）。
        from procedo.persistence.orm import EventOutboxRow

        withdrawn_before = ctx.session.scalars(
            select(EventOutboxRow).where(
                EventOutboxRow.instance_id == instance.id,
                EventOutboxRow.event_name == DomainEvent.TASK_WITHDRAWN.value,
            )
        ).all()
        if any(row.payload.get("task_id") == task_id for row in withdrawn_before):
            raise TaskNotAvailableError(
                f"该票已撤回过（一票只可撤一次，重建待办转走亦然）：{task_id}"
            )
        # 只取消下游盆内的未完令牌：此前的「取消全部
        # 未完」在含并行分叉的图上会把仍在办理的兄弟分支一并砍掉——兄弟令牌不在
        # 本节点下游、闸门不拦，其审批人待办被静默作废；拍板④「取消全部与只取消
        # 下游等价」只在无并行分叉时成立，不能当不变量。串行图全部未完令牌本就
        # 在盆内，行为不变。
        from procedo.definitions.graph import downstream_basin

        definition = kernel.definition_of(ctx.session, instance)
        downstream = downstream_basin(definition, history.activity_code) - {history.activity_code}
        for token in kernel.tokens(ctx.session, instance.id, states=(TokenState.UNFINISHED.value,)):
            if token.activity_code in downstream:
                kernel.cancel_token(ctx.session, token, cause="withdraw", actor=actor)

        node = definition.node(history.activity_code)
        assert node is not None
        # 撤回分流（同令牌撤票）：原令牌仍在该节点未完结（并行会签
        # 出口未达成）→ 撤票回退计数 + 同令牌重建待办——实证修复前该场景建第二
        # 令牌：撤回的票仍算数（原令牌 approve 不回退）、双令牌双推进（下游出现
        # 重复待办）。原令牌已完结（单任务节点）→ 既有路径：新令牌重建。
        original_token = ctx.session.get(TokenRow, history.token_id)
        if (
            original_token is not None
            and original_token.state == TokenState.UNFINISHED.value
            and original_token.activity_code == history.activity_code
        ):
            from procedo.definitions.builtin import UserTaskSpec

            spec = node if isinstance(node, UserTaskSpec) else None
            assert spec is not None
            if spec.multi_instance is not None and spec.multi_instance.mode == "sequential":
                # 串行换棒的轮次语义与撤回纠缠（轮次已消耗/下棒在办）——不支持，
                # 指路驳回（驳回有完整的复活圈定语义）
                raise TaskNotAvailableError(
                    "串行会签节点的已办暂不支持撤回（轮次已交棒）：请使用驳回"
                )
            original_token.approve_count = max(0, original_token.approve_count - 1)
            new_task = kernel.create_task(
                ctx.session,
                instance,
                original_token,
                node,
                assignee=history.assignee,
                name=history.name,
            )
            ctx.session.flush()
            # 时限随票回来：原任务归档不删 Job，
            # 按旧任务 id 寻 Job 重绑到重建待办（串行换棒同款）——修前重建待办
            # due_at 为 None、旧 Job 到期指向已归档任务被静默 skipped，SLA 消失
            from procedo.tasks.deadlines import carry_deadline_jobs_of

            carry_deadline_jobs_of(ctx.session, task_id, instance.id, new_task)
            kernel.record_event(
                DomainEvent.TASK_WITHDRAWN,
                {
                    "task_id": task_id,
                    "activity_code": history.activity_code,
                    "actor": actor,
                    "comment": comment,
                    "token_id": original_token.id,
                    "vote_retracted": True,
                    "new_token": None,  # 键集与重建分支对齐
                },
                instance.id,
            )
            tasks = kernel.tasks(ctx.session, instance.id, token_id=original_token.id)
            return self._task_info(tasks[-1])
        # 原节点重建。节点上已有撤回重建的在办令牌（同节点另一票此前已撤回）
        # → 并入该令牌（新增一席），不另建令牌；否则新建令牌 + 原办理人待办
        from procedo.engine.withdraw_support import join_rebuilt_token, live_rebuilt_token

        live = live_rebuilt_token(ctx.session, instance.id, node.code)
        if live is not None:
            joined = join_rebuilt_token(
                kernel, ctx, instance, live, node, history, actor=actor, comment=comment
            )
            return self._task_info(joined)
        token = kernel.activate(
            ctx.session,
            instance,
            node,
            source_activity_code=None,
            manual_participants={node.code: [history.assignee]},
        )
        kernel.record_event(
            DomainEvent.TASK_WITHDRAWN,
            {
                "task_id": task_id,
                "activity_code": history.activity_code,
                "actor": actor,
                "comment": comment,
                "token_id": history.token_id,  # 被撤回的原令牌
                "vote_retracted": False,
                "new_token": token.id,
            },
            instance.id,
        )
        tasks = kernel.tasks(ctx.session, instance.id, token_id=token.id)
        return self._task_info(tasks[0])
