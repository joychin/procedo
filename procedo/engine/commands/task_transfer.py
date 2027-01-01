"""转办面（TaskService 组合件，入口 engine.task.transfer 不变）。

从 task_actions.py 拆出（单文件 ≤300 行回归）；含任务克隆助手 ``_clone_task``
（协办 / 咨询也复用它生成派生任务）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from procedo.engine.pipeline.ops import CommandContext
from procedo.errors import TaskNotAvailableError
from procedo.events.domain import DomainEvent
from procedo.persistence.orm import TaskRow
from procedo.tasks.deadlines import carry_deadline_jobs
from procedo.tasks.models import TaskInfo
from procedo.tasks.serial_roster import sync_transfer_serial_seat

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.persistence.orm import ProcessInstanceRow

__all__ = ["TaskTransferMixin"]


class TaskTransferMixin:
    """转办：当前任务归档（outcome=transfer），同令牌为对方生成新待办。"""

    _engine: ProcessEngine  # 由 TaskService.__init__ 提供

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

    def _instance(self, ctx: CommandContext, instance_id: str) -> ProcessInstanceRow:
        """实例加载由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def _task_info(self, task: TaskRow) -> TaskInfo:
        """任务视图由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def _emit_task_event(
        self, ctx: CommandContext, event: DomainEvent, task: TaskRow, actor: str
    ) -> None:
        """事件发射由 TaskOpsMixin 提供。"""
        raise NotImplementedError

    def transfer(self, task_id: str, to_user: str, actor: str, comment: str = "") -> TaskInfo:
        """转办：当前任务归档（outcome=transfer），同令牌为 to_user 生成新待办。"""
        result: TaskInfo = self._engine.execute(
            lambda ctx: self._transfer(ctx, task_id, to_user, actor, comment)
        )
        return result

    def _transfer(
        self, ctx: CommandContext, task_id: str, to_user: str, actor: str, comment: str
    ) -> TaskInfo:
        from procedo.tasks.candidates import require_people

        require_people([to_user], "转办目标")
        task = self._ready_task(ctx, task_id, action="transfer")
        self._assert_transfer_target_free(ctx, task, to_user, actor)
        ctx.touch(self._instance(ctx, task.instance_id))
        kernel = self._engine.kernel_for(ctx)
        self._emit_task_event(ctx, DomainEvent.TASK_TRANSFERRED, task, actor)
        new_task = self._clone_task(
            ctx, task, assignee=to_user, operator=actor, root=task.root_task_id or task.id
        )
        carry_deadline_jobs(ctx.session, task, new_task)
        sync_transfer_serial_seat(ctx.session, task.token_id, task.assignee, to_user)
        kernel.archive_task(ctx.session, task, outcome="transfer", comment=comment, actor=actor)
        return self._task_info(new_task)

    def _assert_transfer_target_free(
        self, ctx: CommandContext, task: TaskRow, to_user: str, actor: str
    ) -> None:
        """人工转办：同一轮同一节点一人只能占一席，不能转给本节点上正在办或已投过票的人。

        转办是把这一席换人，不是加席；转给名单里的人会让一人持两票（会签「一席一人」），
        撤回重建又按人只补一席，轻则多算票、重则撤回后出口不可达挂起。
        系统改派（超时策略，``actor`` 以 ``system:`` 开头）跳过本检查：既有语义允许
        一个节点的多席都由超时改派交给同一接收人
        （test_deadline_reassign_hits_every_knot_item 钉住）。
        """
        from sqlalchemy import select

        from procedo.persistence.orm import TaskHistoryRow
        from procedo.tasks.candidates import person_key

        if actor.startswith("system:"):
            return
        target = person_key(to_user)
        if target == person_key(task.assignee):
            raise TaskNotAvailableError("转办目标不能是当前办理人本人")
        open_tasks = ctx.session.scalars(
            select(TaskRow).where(
                TaskRow.token_id == task.token_id,
                TaskRow.activity_code == task.activity_code,
            )
        )
        for open_task in open_tasks:
            if person_key(open_task.assignee or "") == target:
                raise TaskNotAvailableError(f"目标人已在该节点有在办任务：{to_user}")
        history_rows = ctx.session.scalars(
            select(TaskHistoryRow).where(
                TaskHistoryRow.token_id == task.token_id,
                TaskHistoryRow.activity_code == task.activity_code,
                TaskHistoryRow.task_type == "approval",
                TaskHistoryRow.outcome.in_(("agree", "reject")),
            )
        )
        for row in history_rows:
            if person_key(row.assignee or "") == target:
                raise TaskNotAvailableError(f"目标人已在该节点投过票：{to_user}")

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
        import uuid

        new_task = TaskRow(
            created_at=self._engine.config.now(),  # 与原任务同源时钟
            id=uuid.uuid4().hex,
            instance_id=task.instance_id,
            token_id=task.token_id,
            activity_code=task.activity_code,
            name=task.name,
            assignee=assignee,
            task_type=task_type or task.task_type,
            priority=task.priority,  # 转办/加签/协办后优先级不回落默认
            context_payload=dict(task.context_payload),
            root_task_id=root,
        )
        ctx.session.add(new_task)
        ctx.session.flush()
        # actor=发起克隆的人（修前误记被指派人）
        self._emit_task_event(ctx, DomainEvent.TASK_CREATED, new_task, operator)
        return new_task
