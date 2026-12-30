"""NodeBehavior：节点运行策略基类（生命周期钩子契约）。

行为（Behavior）与定义（Spec）分离：
- Spec 在 procedo.definitions，纯数据、可 JSON 序列化；
- Behavior 承载流转语义，经 NodeRegistry 注册后由引擎按 kind 解析。

编写自定义节点：
1. 继承 FlowNode 声明定义字段（可校验、可序列化）；
2. 继承 NodeBehavior 覆写需要的钩子；
3. ``node_registry.register(kind, spec_cls, behavior_cls)`` —— 引擎核心零改动。

注意（扩展盲区）：设计期静态检查
（validator 的表达式位点清单）只覆盖**内置 kind** 的表达式字段——自定义
kind 上承载的 CEL 字段不做语法/引用/位点检查，公式问题只在运行期暴露。
自定义节点的表达式请在行为内自行求值并处理错误（EngineExecutionError 归因）。

上下文：钩子统一接收 ``NodeContext``。``session``/``instance``/``token``/``variables``
``kernel``/``create_task`` 等运行期能力已在基类契约声明（``RuntimeNodeContext`` 提供真实实现，
``InMemoryNodeContext`` 无会话/内核，访问即报错），内置行为与第三方行为都无需
``isinstance(ctx, RuntimeNodeContext)`` 收窄。Spec 类型配对经 ``spec_cls`` 声明并在
``__init__`` 与注册期双重校验。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar

from procedo.definitions.flow import SequenceFlow
from procedo.definitions.node import FlowNode

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.engine.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TaskRow, TokenRow

__all__ = [
    "InMemoryNodeContext",
    "NodeBehavior",
    "NodeContext",
    "WithdrawReason",
    "WithdrawRebuildPlan",
]


class WithdrawReason(StrEnum):
    """撤回撤销钩子的通知原因（对外仍以字符串传递与持久化）。"""

    SOURCE_WITHDRAWN = "source_withdrawn"
    UPSTREAM_WITHDRAWN = "upstream_withdrawn"


@dataclass(frozen=True)
class WithdrawRebuildPlan:
    """撤回后源节点的重建计划（由行为声明，引擎不判断节点 kind）。

    ``mode="default"``：沿用原令牌的撤票减票 / 完结后的并签或新令牌重建。
    ``mode="serial_suffix"``：串行席位统一新建令牌，按 ``participants`` 后缀换棒。
    ``inherit_counts=True``：原令牌已完结时，新令牌继承原轮计数基数
    （item_count/approve_count-1/disapprove_count），只重开撤回人一席——
    并行会签的绝对门槛出口（>=2）在单人重建令牌上永远不可达，必须继承。
    """

    mode: str = "default"
    participants: tuple[str, ...] = field(default_factory=tuple)
    reject_flag: bool = False  # 开始节点重报撤回置 True：重新产生发起人修改后重报任务
    inherit_counts: bool = False  # 并行会签置 True；仅原令牌经同意侧完结时生效


class NodeContext:
    """行为与钩子上下文基类。

    契约：
    - ``variables`` 返回实例变量字典引用，只准原地写（``update``/键赋值）；整体重绑定
      ``ctx.variables = ...`` 会抛 ``AttributeError``（只读 property）；
    - ``session``/``instance`` 在非引擎运行上下文访问时抛 ``RuntimeError``；``token``
      允许为 ``None``（如 ``on_fail`` 看到回滚后的无令牌场景）；
    - ``create_task``/``complete_instance``/``open_tasks``/``token_updated`` 为受控内核
      原语声明：``RuntimeNodeContext`` 提供实现，内存上下文调用抛 ``NotImplementedError``。
    """

    def __init__(
        self,
        node: FlowNode,
        variables: Mapping[str, Any] | None = None,
        *,
        session: Session | None = None,
        instance: ProcessInstanceRow | None = None,
        token: TokenRow | None = None,
    ) -> None:
        self.node = node
        self._variables: dict[str, Any] = (
            variables if isinstance(variables, dict) else dict(variables or {})
        )
        self._session = session
        self._instance = instance
        self.token: TokenRow | None = token
        # 路由额外求值变量（如 wait 结果快照）：仅当次路由求值可见，不落实例变量
        self.routing_extra: Mapping[str, Any] = {}
        # 声明式 on_fail handler 的错误载体（仅故障单事务的 run_fail_hooks 填充）
        self.failure: BaseException | None = None

    @property
    def variables(self) -> dict[str, Any]:
        return self._variables

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("当前上下文无运行会话（session 仅引擎运行上下文提供）")
        return self._session

    @property
    def instance(self) -> ProcessInstanceRow:
        if self._instance is None:
            raise RuntimeError("当前上下文无流程实例（instance 仅引擎运行上下文提供）")
        return self._instance

    @property
    def kernel(self) -> Kernel:
        """内核服务（仅引擎运行上下文提供；内存上下文访问即报错）。"""
        raise NotImplementedError("内核服务仅引擎运行上下文提供")

    def info(self, message: str) -> None:  # pragma: no cover - 由子类实现
        """记录结构化日志（附节点编码）。"""
        raise NotImplementedError

    def emit(self, event_name: str, payload: Mapping[str, Any]) -> None:  # pragma: no cover
        """发出领域事件（写入事件 outbox）。"""
        raise NotImplementedError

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
        raise NotImplementedError("create_task 仅引擎运行上下文提供")

    def complete_instance(self, end_status: str = "completed") -> None:
        raise NotImplementedError("complete_instance 仅引擎运行上下文提供")

    def open_tasks(self) -> list[TaskRow]:
        raise NotImplementedError("open_tasks 仅引擎运行上下文提供")

    def token_updated(self) -> None:
        raise NotImplementedError("token_updated 仅引擎运行上下文提供")


class NodeBehavior:
    """节点行为基类：钩子全部有默认空实现，按需覆写。

    刻意不使用 ABC/abstractmethod——部分扩展只想覆写个别钩子，
    行为契约由文档、类型注解与测试共同约束。

    契约条款：
    - **无状态实例**：引擎可随时新建或复用行为实例（一次令牌生命周期会构造多次），
      实例属性（如 ``self.xxx``）不得用作跨钩子/跨调用的数据载体——需要跨调用传递的
      数据必须写入 ``ctx.variables``、令牌字段或经显式参数传递；
    - **钩子不改路由**：``on_enter/on_exit/on_cancel/on_withdraw/on_fail`` 只可观察与原地写
      ``ctx.variables``（不得把 ``ctx.variables`` 整体替换为新 dict），不得改变路由
      （路由决策只属于 get_outgoing + 条件求值 + 引擎）；
    - **try_complete 幂等**：``try_complete`` 是纯判定，重复调用必须返回一致结果，
      不得产生副作用（真正推进只发生在返回 True 后的引擎推进序列里）。
    """

    # 四个行为标志集中声明（引擎/registry 只读这些类属性，子类按需覆写）：
    # 「名下有待办域」（出口不可达兜底的判据依据）
    owns_pending_tasks: bool = False
    # 真实运行中执行外部副作用（handler/外部调用）——模拟试跑恒 stub（绝不执行）
    performs_external_work: bool = False
    # Deprecated 兼容属性：撤回 v3 起不参与撤回拦截，仅为第三方行为属性兼容保留
    replay_safe: bool = False
    # 消息命中是否推进本节点（True=推进；False=仅关联事实不推进，供纯订阅式关联）
    advances_on_message: bool = False

    # 本行为消费的 Spec 类型契约：默认 FlowNode 不限制（第三方旧行为零负担）；
    # __init__ 实例校验 + NodeRegistry.register 类级配对校验共用。
    spec_cls: ClassVar[type[FlowNode]] = FlowNode

    def __init__(self, spec: FlowNode) -> None:
        assert isinstance(spec, self.spec_cls), (
            f"{type(self).__name__} 要求 spec 为 {self.spec_cls.__name__}，"
            f"实际为 {type(spec).__name__}"
        )
        self.spec = spec

    def on_enter(self, ctx: NodeContext) -> None:
        """进入节点（令牌创建后）。

        典型用途：UserTask 生成待办、AI 节点调用模型、ServiceTask 执行动作。
        """

    def try_complete(self, ctx: NodeContext) -> bool:
        """拉取式完成判定：返回 True 时引擎调用 on_exit 并推进路由。

        默认进入即完成（如 start/end/连接类节点）。契约：纯判定、幂等、无副作用。
        """
        return True

    def on_exit(self, ctx: NodeContext) -> None:
        """节点完成、令牌离站前。"""

    def on_cancel(self, ctx: NodeContext) -> None:
        """节点被取消（并行分支取消/撤回/实例取消）。"""

    def on_withdraw(self, ctx: NodeContext, reason: str) -> None:
        """上游或本节点发生人工撤回时调用（尽力通知，失败不阻断撤回）。

        源节点收到 ``WithdrawReason.SOURCE_WITHDRAWN``，受影响下游节点收到
        ``WithdrawReason.UPSTREAM_WITHDRAWN``。默认空实现；钩子只可观察与原地写变量，
        不得改变路由。模拟实例不会调用本钩子。
        """

    def plan_withdraw_rebuild(self, ctx: NodeContext, *, actor: str) -> WithdrawRebuildPlan:
        """返回撤回后的源节点重建计划（默认沿用原令牌减票/完结后重建）。"""
        return WithdrawRebuildPlan()

    def on_fail(self, ctx: NodeContext, error: Exception) -> None:
        """节点异常钩子（故障单事务内执行——原命令已整笔回滚）。

        语义口径（engine/fail_hooks.py 成文）：看到的是回滚后的持久状态；
        ``ctx.token`` 可能为 None（节点在失败命令内激活、随整笔回滚）；
        只可观察与写变量，不得改变路由；令牌状态不变（FAILED 态零写入）。
        """

    def on_task_completed(self, ctx: NodeContext, task_id: str, outcome: str) -> None:
        """本节点的任务提交后（UserTask 家族：串行会签推进等）。"""

    def get_outgoing(self, ctx: NodeContext) -> list[SequenceFlow]:
        """路由出口（命中的都走）：无条件边全走 + 条件真者走，默认边兜底。

        命中即走（只走第一条真条件）由 BranchBehavior(FIRST_MATCH) 覆写；
        多条入边的等待/竞速由 kernel 推进门（advance_policy）决定，不经本钩子。
        """
        from procedo.engine.route_audit import RoutingAudit, persist_route_decision
        from procedo.engine.routing import evaluation_variables, select_outgoing
        from procedo.expr.context import expression_functions_of
        from procedo.tasks.facts import attach_node

        definition = ctx.kernel.definition_of(ctx.session, ctx.instance)
        outgoing = definition.normal_outgoing(ctx.node.code)
        engine = getattr(ctx.kernel, "engine", None)
        audit = RoutingAudit()
        selected = select_outgoing(
            outgoing,
            evaluation_variables(
                ctx.instance,
                ctx.variables,
                session=ctx.session,
                now=ctx.kernel.config.now(),
            ),
            mode="all_match",
            functions=attach_node(
                expression_functions_of(getattr(engine, "config", None)),
                ctx.session,
                ctx.instance.id,
                node_calls=audit.node_calls,
            ),
            audit=audit,
        )
        persist_route_decision(
            ctx.session,
            ctx.instance.id,
            ctx.token.id if ctx.token else None,
            audit,
        )
        return selected


class InMemoryNodeContext(NodeContext):
    """内存上下文：测试与示例驱动行为/钩子的轻量载体（无内核服务）。"""

    def __init__(self, node: FlowNode, variables: Mapping[str, Any] | None = None) -> None:
        super().__init__(node, dict(variables or {}))
        self.logs: list[str] = []
        self.events: list[tuple[str, dict[str, Any]]] = []

    def info(self, message: str) -> None:
        self.logs.append(f"[{self.node.code}] {message}")

    def emit(self, event_name: str, payload: Mapping[str, Any]) -> None:
        self.events.append((event_name, dict(payload)))
