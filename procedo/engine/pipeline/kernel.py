"""执行内核：令牌状态机与路由推进（引擎核心，对节点 kind 零分支）。

流程：activate（建令牌→on_enter→完成判定）→ finish（on_exit→记事件→路由）→
route（行为给出出边→逐边推进）。节点语义全部由 NodeBehavior 提供；
内核只负责状态、计数、事件与守卫（死循环/乐观锁）。
令牌/任务记录面拆至 token_records.py / task_records.py（Mixin 组合，入口类不变）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from procedo.definitions.definition import ProcessDefinition, load_definition
from procedo.engine.flow.advance_gate import AdvanceGateMixin
from procedo.engine.pipeline.error_handling import ErrorExit
from procedo.engine.pipeline.errors import (
    DeadLoopError,
    EngineExecutionError,
    NoParticipantError,
    ParticipantCountMismatchError,
    ParticipantLimitError,
    RejectTargetMissing,
    RouteError,
    attribute_node_error,
)
from procedo.engine.records.tasks import TaskRecordsMixin
from procedo.engine.records.tokens import TokenRecordsMixin
from procedo.events.domain import DomainEvent
from procedo.runtime.behavior import NodeBehavior
from procedo.runtime.lifecycle import (
    UNSETTLED_INSTANCE_STATES,
    InstanceState,
)
from procedo.runtime.registry import HandlerRegistry, NodeRegistry

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.config import EngineConfig
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = [
    "DeadLoopError",
    "EngineExecutionError",
    "Kernel",
    "NoParticipantError",
    "ParticipantCountMismatchError",
    "ParticipantLimitError",
    "RejectTargetMissing",
    "RouteError",
    "attribute_node_error",
]


class Kernel(AdvanceGateMixin, TaskRecordsMixin, TokenRecordsMixin):
    """单命令内的执行内核（不提交事务；事务由 Command 管线管理）。"""

    def __init__(
        self,
        config: EngineConfig,
        registry: NodeRegistry,
        handlers: HandlerRegistry,
        events: list[tuple[str, dict[str, Any], str | None]],
        engine: Any = None,
    ) -> None:
        self.config = config
        self.registry = registry
        self.handlers = handlers
        self.engine = engine
        self.events = events  # 事件缓冲，由 HistoryInterceptor 统一落库
        self.command_ctx: Any = None  # CommandContext（实例跟踪，引擎装配时绑定）
        self._definition_cache: dict[str, ProcessDefinition] = {}
        # 出错处置出口（令牌 id → ErrorExit）：activate 处置、_finish_and_route 消费
        # ——处置与完结在同一条内核推进链内（含两段式扇出的停靠令牌）
        self.error_exits: dict[str, ErrorExit] = {}
        # 路由工作栈（推进环迭代化）：route 两段式的停靠/完结工作项，泵与项见
        # engine/pipeline/route_work.py；_draining 防泵内重入（Kernel 每命令新建，
        # 栈随命令生灭——异常弃单由泵的 finally 清栈兜底）
        self._route_work: list[Any] = []
        self._draining: bool = False

    # —— 定义 ——

    def definition_of(self, session: Session, instance: ProcessInstanceRow) -> ProcessDefinition:
        """实例的定义 = 发起时快照（模板后续演进不影响在途实例）。"""
        cached = self._definition_cache.get(instance.id)
        if cached is not None:
            return cached
        definition = load_definition(json.loads(instance.definition_snapshot), self.registry)
        self._definition_cache[instance.id] = definition
        return definition

    # —— 事件 ——

    def next_history_id(self) -> str:
        """历史行可排序 id（同事件 id 形：时间前缀+nonce+进程计数）。

        历史行 created_at 走引擎时钟后，冻结钟下同刻行的排序只能靠 id
        次键——uuid4 会随机，故用引擎可排序串保插入序。
        直调内核（无 engine）的测试路径退回 uuid4。
        """
        engine = self.engine
        if engine is not None and hasattr(engine, "next_event_id"):
            return str(engine.next_event_id(self.config.now()))
        import uuid

        return uuid.uuid4().hex

    def record_event(
        self, name: DomainEvent | str, payload: dict[str, Any], instance_id: str | None
    ) -> None:
        """记录领域事件（引擎内部一律传 DomainEvent 成员；端口对宿主开放事件名）。"""
        if self.command_ctx is not None and self.command_ctx.suppress_events:
            return  # 模拟实例：事件不投 outbox（试跑不得惊动订阅方）
        if instance_id and self.command_ctx is not None:
            from procedo.persistence.orm import ProcessInstanceRow

            row = self.command_ctx.session.get(ProcessInstanceRow, instance_id)
            if row is not None and row.simulated:
                # 静默判定下沉到咽喉：模拟驱动器的办理/兑现命令各建新
                # CommandContext（局部 suppress 标志覆盖不到）——凡模拟
                # 实例的事件一律不投 outbox。
                return
        self.events.append((name, payload, instance_id))
        if instance_id and self.command_ctx is not None:
            self.command_ctx.instances_touched.add(instance_id)
            # 变量留痕：钩子路径不经过 touch，此处补 before 快照（幂等）
            self.command_ctx.snapshot_variables(instance_id)

    # —— 实例 ——

    def complete_instance(
        self, session: Session, instance: ProcessInstanceRow, end_status: str
    ) -> None:
        if (
            instance.state == InstanceState.PAUSED.value
            and end_status == InstanceState.COMPLETED.value
        ):
            # 暂停不可直接「完成」（终态跃迁只从运行态走——清档请 resume
            # 或改用 cancel；cancel/terminate 不拦，级联砍树对暂停子照常结算）
            from procedo.errors import TaskNotAvailableError

            raise TaskNotAvailableError("实例已暂停，不可直接完成——先 resume 或改用 cancel")
        if instance.state in UNSETTLED_INSTANCE_STATES:
            instance.state = end_status
            instance.finished_at = self.config.now()
            if end_status == InstanceState.COMPLETED.value:
                # completed 实例恒有结果信封：结束节点已带 outcome/code 写入，
                # 管理员强制完成（未经结束节点）按流程级默认求值
                from procedo.engine.flow.flow_result import ensure_instance_result

                ensure_instance_result(self, session, instance)
            session.flush()
            if end_status == InstanceState.COMPLETED.value:
                # 仅 completed 在此发事件：cancelled/
                # terminated 由调用方独占（带 actor/reason/cascade 溯源）——
                # 此前终止路径双发假 cancelled（状态与事件序列矛盾）。
                # 载荷带结果信封：订阅方不必反查实例即可拿到流程响应
                self.record_event(
                    DomainEvent.PROCESS_COMPLETED,
                    {"end_status": end_status, "result": dict(instance.result or {})},
                    instance.id,
                )
            from procedo.engine.subprocess.subprocess_support import resume_parent_if_waiting

            resume_parent_if_waiting(self, session, instance)

    # —— 执行推进（实现住 engine/kernel_flow.py，方法签名保持不变）——

    def behavior_of(self, node: FlowNode) -> NodeBehavior:
        behavior_cls = self.registry.behavior_cls(node.kind)
        if behavior_cls is None:
            raise EngineExecutionError(f"节点类型 {node.kind!r} 未注册运行行为（Behavior）")
        return behavior_cls(node)

    def activate(
        self,
        session: Session,
        instance: ProcessInstanceRow,
        node: FlowNode,
        *,
        source_activity_code: str | None = None,
        reject_flag: bool = False,
        manual_participants: dict[str, list[str]] | None = None,
        defer_completion: bool = False,
    ) -> TokenRow:
        from procedo.engine.pipeline.kernel_flow import activate

        return activate(
            self,
            session,
            instance,
            node,
            source_activity_code=source_activity_code,
            reject_flag=reject_flag,
            manual_participants=manual_participants,
            defer_completion=defer_completion,
        )

    def _maybe_complete(
        self, session: Session, instance: ProcessInstanceRow, node: FlowNode, token: TokenRow
    ) -> None:
        from procedo.engine.pipeline.kernel_flow import maybe_complete

        maybe_complete(self, session, instance, node, token)

    def _finish_and_route(
        self, session: Session, instance: ProcessInstanceRow, node: FlowNode, token: TokenRow
    ) -> None:
        from procedo.engine.pipeline.kernel_flow import finish_and_route

        finish_and_route(self, session, instance, node, token)

    def complete_token_and_route(
        self,
        session: Session,
        instance: ProcessInstanceRow,
        node: FlowNode,
        token: TokenRow,
        *,
        approval_exit: str | None = None,
        run_exit_hooks: bool = True,
        outgoing: list[SequenceFlow] | None = None,
        extra_variables: Mapping[str, Any] | None = None,
    ) -> None:
        from procedo.engine.pipeline.kernel_flow import complete_token_and_route

        complete_token_and_route(
            self,
            session,
            instance,
            node,
            token,
            approval_exit=approval_exit,
            run_exit_hooks=run_exit_hooks,
            outgoing=outgoing,
            extra_variables=extra_variables,
        )

    def route(
        self,
        session: Session,
        instance: ProcessInstanceRow,
        node: FlowNode,
        token: TokenRow,
        *,
        outgoing: list[SequenceFlow] | None = None,
        extra_variables: Mapping[str, Any] | None = None,
    ) -> None:
        from procedo.engine.pipeline.kernel_flow import route

        route(
            self,
            session,
            instance,
            node,
            token,
            outgoing=outgoing,
            extra_variables=extra_variables,
        )

    def _node(self, definition: ProcessDefinition, code: str) -> FlowNode | None:
        return definition.node(code)

    # advance_after_task（任务提交后的统一推进，含出口不可达兜底）住
    # TaskRecordsMixin——任务推进域。
    # 推进门（_take_flow/_advance/_advance_policy_of，any 吸收与竞速/all 放行）
    # 住 AdvanceGateMixin（engine/advance_gate.py）。
