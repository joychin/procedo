"""引擎运行时节点上下文：行为（Behavior）与内核交互的唯一通道。

继承 NodeContext（node / variables / info / emit），并暴露内核服务
（建任务、完成实例、令牌查询等）供内置行为使用；自定义行为只依赖
基类子集即可移植（见 examples/ai_review_demo.py）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from procedo.events.domain import DomainEvent
from procedo.runtime.behavior import NodeContext

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TaskRow, TokenRow

__all__ = ["RuntimeNodeContext"]


class RuntimeNodeContext(NodeContext):
    """一次节点生命周期（激活/完成判定）内的上下文（引擎传入行为钩子）。"""

    def __init__(
        self,
        kernel: Kernel,
        session: Session,
        instance: ProcessInstanceRow,
        node: FlowNode,
        token: TokenRow | None,
    ) -> None:
        super().__init__(node, session=session, instance=instance, token=token)
        self._kernel = kernel
        self._logs: list[str] = []
        # on_fail 载体：仅故障单事务的 run_fail_hooks 置值——
        # 声明式 on_fail handler 签名统一 (ctx, params)，错误从这里取
        # （行为层 on_fail(ctx, error) 直接收参数，不经此字段）
        self.failure: BaseException | None = None

    # —— NodeContext 协议 ——

    @property
    def variables(self) -> dict[str, Any]:
        # 直接引用实例行字典：原地写经 MutableDict 追踪持久化
        return self.instance.variables

    @property
    def kernel(self) -> Kernel:
        return self._kernel

    def info(self, message: str) -> None:
        self._logs.append(f"[{self.node.code}] {message}")

    def emit(self, event_name: str | DomainEvent, payload: Mapping[str, Any]) -> None:
        name = event_name.value if isinstance(event_name, DomainEvent) else str(event_name)
        self.kernel.record_event(name, dict(payload), self.instance.id)

    # —— 内核服务（内置行为可用）——

    def create_task(
        self,
        *,
        assignee: str,
        name: str = "",
        task_type: str = "approval",
        context_payload: Mapping[str, Any] | None = None,
        root_task_id: str | None = None,
        emit_event: bool = True,
        priority: int = 50,
    ) -> TaskRow:
        assert self.token is not None, "无令牌节点不能创建任务"
        return self.kernel.create_task(
            self.session,
            self.instance,
            self.token,
            self.node,
            assignee=assignee,
            priority=priority,
            name=name or self.node.name or self.node.code,
            task_type=task_type,
            context_payload=dict(context_payload or {}),
            root_task_id=root_task_id,
            emit_event=emit_event,
        )

    def complete_instance(self, end_status: str = "completed") -> None:
        self.kernel.complete_instance(self.session, self.instance, end_status)

    def open_tasks(self) -> list[TaskRow]:
        token_id = self.token.id if self.token else None
        return self.kernel.tasks(self.session, self.instance.id, token_id=token_id)

    def token_updated(self) -> None:
        if self.token is not None:
            self.kernel.touch_token(self.session, self.token)

    def complete_and_route(
        self,
        *,
        approval_exit: str | None = None,
        outgoing: list[SequenceFlow] | None = None,
        extra_variables: Mapping[str, Any] | None = None,
        run_exit_hooks: bool = True,
    ) -> None:
        assert self.token is not None, "无令牌节点不能完成推进"
        self.kernel.complete_token_and_route(
            self.session,
            self.instance,
            self.node,
            self.token,
            approval_exit=approval_exit,
            outgoing=outgoing,
            extra_variables=extra_variables,
            run_exit_hooks=run_exit_hooks,
        )
