"""加签面（TaskService 组合件，入口 engine.task.add_countersigner 不变）。

加签人各占一票；重复加签整笔回拒；克隆任务独立满档
deadline；规模护栏与 assist/consult 同守。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from procedo.engine.pipeline.ops import CommandContext
from procedo.errors import TaskNotAvailableError
from procedo.events.domain import DomainEvent
from procedo.persistence.orm import (
    TaskRow,
    TokenRow,
)
from procedo.tasks.models import TaskInfo

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.persistence.orm import ProcessInstanceRow

__all__ = ["TaskCountersignAddMixin"]


def _dedupe_people(names: list[str]) -> list[str]:
    """按 person_key 去重并保持首见写法顺序（user: 前缀与裸 id 不重复占名）。"""
    from procedo.tasks.candidates import person_key

    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        key = person_key(name)
        if key not in seen:
            seen.add(key)
            result.append(name)
    return result


class TaskCountersignAddMixin:
    """加签：向当前令牌追加会签人（新票人独立满档 SLA）。"""

    _engine: ProcessEngine  # 由 TaskService.__init__ 提供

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

    def add_countersigner(
        self, task_id: str, users: list[str], actor: str, comment: str = ""
    ) -> list[TaskInfo]:
        """加签：向当前令牌追加会签人（item_count 同步增加，新待办立即生成）。

        前加签/后加签在并签池中语义等价（均需完成）。串行会签上同款**立即并行**
        生成（原「按剩余顺序排队」与实现不符；
        顺序排队语义挂 backlog）。
        """
        result: list[TaskInfo] = self._engine.execute(
            lambda ctx: self._add_countersigner(ctx, task_id, users, actor, comment)
        )
        return result

    def _add_countersigner(
        self, ctx: CommandContext, task_id: str, users: list[str], actor: str, comment: str
    ) -> list[TaskInfo]:
        from procedo.definitions.builtin import UserTaskSpec
        from procedo.tasks.candidates import require_people

        require_people(users, "加签名单")
        task = self._ready_task(ctx, task_id, action="add_countersigner")
        token = ctx.session.get(TokenRow, task.token_id)
        assert token is not None
        # 名单口径对齐：节点原名单 ∪ 已有手动名单 ∪ 新人 → item_count 与可办名单一致
        kernel = self._engine.kernel_for(ctx)
        instance = self._instance(ctx, task.instance_id)
        ctx.touch(instance)
        node = kernel.definition_of(ctx.session, instance).node(task.activity_code)
        base_participants: list[str] = []
        base_seats = 0
        org = self._engine.config.org
        existing = list((token.manual_participants or {}).get(task.activity_code, []))
        # 手动名单建的令牌（撤回重建/管理员激活）：创建时手动名单优先、不看定义
        # 取人，席位＝其自身名单去重人数——再按定义重算会把名单外的人算进分母
        # （票永远凑不齐，出口不可达挂起）
        manual_roster = (
            token.source_activity_code is None and not token.reject_flag and bool(existing)
        )
        inherited_base = token.count_base_token_id  # 撤回重建继承计数基数的来源令牌
        if isinstance(node, UserTaskSpec) and not manual_roster and inherited_base is None:
            # 名单与分母都走创建同一条管线：
            # 求值 → 自动通过策略分流 → 发起人席位移交 → 委托替换。只做
            # 「求值 + 席位移交」会漏掉策略分流：与 auto_pass_participated/
            # previous 组合时，被策略跳过的人（创建时计入分母并预投同意票）
            # 在加签时被换座/弃座，分母少 1，一票即全员出口。
            from procedo.engine.pipeline.context import RuntimeNodeContext
            from procedo.expr.context import expression_functions_of
            from procedo.participants.resolver import delegation_replace
            from procedo.participants.roster import dedupe, evaluated_roster

            node_ctx = RuntimeNodeContext(kernel, ctx.session, instance, node, token)
            resolution = evaluated_roster(
                node_ctx, node, expression_functions_of(self._engine.config), org=org
            )
            # 存下来的名单＝现时求值的人名（原始人名，委托替换前；复活时按当时
            # 策略/委托再替换）。跳过的席位也在名单里——创建时它们同样占席。
            base_participants = [*resolution.todo, *resolution.skipped]
            # 席位＝自动通过席（预投同意票）+ 委托替换去重后的待办席（创建口径）
            base_seats = len(resolution.skipped)
            todo_names = resolution.todo
            if org is not None and todo_names:
                todo_names, _delegation = delegation_replace(
                    todo_names, org, now=self._engine.config.now()
                )
            base_seats += len(dedupe(todo_names))
        elif inherited_base is not None:
            # 继承基数的重建令牌：分母＝原轮应办数（含冻结票席位）。基名单只算占席席位
            # （有效表决 + auto_pass 席位，排除 consult 不占票、transfer 已转出与已撤票行），
            # 不能把历史 TaskHistoryRow.assignee 全表塞入——会把咨询人与转出原办理人混进名单。
            from sqlalchemy import select

            from procedo.persistence.orm import TaskHistoryRow
            from procedo.tasks.vote import seat_holder_criteria

            chain_ids: list[str] = []
            seen_ids = {token.id}
            cursor_base: str | None = inherited_base
            while cursor_base and cursor_base not in seen_ids:
                seen_ids.add(cursor_base)
                chain_ids.append(cursor_base)
                base_row = ctx.session.get(TokenRow, cursor_base)
                cursor_base = base_row.count_base_token_id if base_row is not None else None
            base_actors = (
                list(
                    ctx.session.scalars(
                        select(TaskHistoryRow.assignee).where(
                            TaskHistoryRow.token_id.in_(chain_ids),
                            *seat_holder_criteria(),
                        )
                    )
                )
                if chain_ids
                else []
            )
            base_participants = _dedupe_people([*existing, *base_actors])
            base_seats = token.item_count
        elif manual_roster:
            base_participants = list(existing)
            base_seats = len(dict.fromkeys(existing))

        from sqlalchemy import select

        from procedo.persistence.orm import TaskHistoryRow
        from procedo.tasks.candidates import person_key
        from procedo.tasks.vote import vote_criteria

        # 重复加签守卫（先校验后写令牌）：同令牌在办审批人、已投有效表决（含继承基数链
        # 冻结票）的人再被加签＝一人两票。整笔回拒不部分生效；同请求重复写同一人同拒。
        active_keys = {
            person_key(str(assignee))
            for assignee, task_type in ctx.session.execute(
                select(TaskRow.assignee, TaskRow.task_type).where(
                    TaskRow.token_id == task.token_id, TaskRow.state == "ready"
                )
            )
            if task_type == "approval"
        }
        vote_token_ids = [task.token_id]
        if inherited_base is not None:
            vote_token_ids.extend(tid for tid in chain_ids if tid != task.token_id)
        voted_keys = {
            person_key(str(assignee))
            for (assignee,) in ctx.session.execute(
                select(TaskHistoryRow.assignee).where(
                    TaskHistoryRow.token_id.in_(vote_token_ids), *vote_criteria()
                )
            )
        }
        base_names = {person_key(name) for name in base_participants}
        if len({person_key(u) for u in users}) != len(users):
            raise TaskNotAvailableError("加签名单包含重复人员（user: 前缀与裸 id 视同一人）")
        duplicates = sorted(
            {
                user
                for user in users
                if person_key(user) in active_keys
                or person_key(user) in voted_keys
                or (inherited_base is not None and person_key(user) in base_names)
            }
        )
        if duplicates:
            raise TaskNotAvailableError(
                f"加签人已在会签名单（同令牌在办或已有有效票）：{'、'.join(duplicates)}"
            )

        # prior_extras＝先前已加、不在本次定义求值名单里的存量额外席位（只保留分母不重建议任务）；
        # new_users＝本次真正新增席位的人——item_count 增量与克隆审批任务数严格同源。
        prior_extra_names = (
            [name for name in existing if person_key(name) not in base_names]
            if inherited_base is None
            else []
        )
        prior_keys = {person_key(name) for name in prior_extra_names}
        new_users = [
            user
            for user in users
            if person_key(user) not in base_names and person_key(user) not in prior_keys
        ]
        denominator_extras = _dedupe_people([*prior_extra_names, *new_users])
        merged = _dedupe_people([*base_participants, *existing, *new_users])
        limit = self._engine.config.max_participants
        if limit is not None and len(merged) > limit:
            raise TaskNotAvailableError(
                f"节点 {task.activity_code} 加签后名单 {len(merged)} 人超过上限 {limit}"
                "（EngineConfig.max_participants）——拒绝而非截断"
            )
        token.manual_participants[task.activity_code] = merged
        token.item_count = base_seats + len(denominator_extras)
        from procedo.tasks.serial_roster import append_serial_seats

        append_serial_seats(token, list(dict.fromkeys(new_users)))
        ctx.session.flush()
        kernel.record_event(
            DomainEvent.TASK_COUNTERSIGNER_ADDED,
            {
                "task_id": task_id,
                "activity_code": task.activity_code,
                "users": users,
                "actor": actor,
                "comment": comment,
            },
            task.instance_id,
        )
        root = task.root_task_id or task.id
        created = [
            self._clone_task(ctx, task, assignee=user, operator=actor, root=root)
            for user in new_users
        ]
        # 加签人同样进 SLA：克隆任务此前零 timer 零
        # due_at——加签人不办则会签节点无限期悬挂。新票人按并行会签同款独立满档。
        if isinstance(node, UserTaskSpec):
            from procedo.engine.pipeline.context import RuntimeNodeContext
            from procedo.tasks.deadlines import schedule_deadline_jobs

            node_ctx = RuntimeNodeContext(kernel, ctx.session, instance, node, None)
            for new_task in created:
                schedule_deadline_jobs(node_ctx, node, new_task.id)
        return [self._task_info(t) for t in created]
