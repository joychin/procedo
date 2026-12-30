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

上下文：钩子统一接收 ``NodeContext``；引擎实际传入 ``RuntimeNodeContext``
（含内核服务）。需要内核服务（建任务/完成实例等）的行为在钩子内以
``assert isinstance(ctx, RuntimeNodeContext)`` 收窄类型（类型与运行时双保险）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from procedo.definitions.flow import SequenceFlow

if TYPE_CHECKING:
    from procedo.definitions.node import FlowNode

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
    """行为与钩子上下文基类：node / variables / info / emit。"""

    node: FlowNode
    variables: dict[str, Any]

    def __init__(self, node: FlowNode, variables: dict[str, Any] | None = None) -> None:
        self.node = node
        if variables is not None:
            self.variables = variables  # 子类以 property 覆写时不传入

    @property
    def kernel(self) -> Any:
        """内核服务（仅引擎运行上下文提供；内存上下文访问即报错）。"""
        raise NotImplementedError("内核服务仅 RuntimeNodeContext 提供")

    def info(self, message: str) -> None:  # pragma: no cover - 由子类实现
        """记录结构化日志（附节点编码）。"""
        raise NotImplementedError

    def emit(self, event_name: str, payload: Mapping[str, Any]) -> None:  # pragma: no cover
        """发出领域事件（写入事件 outbox）。"""
        raise NotImplementedError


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

    def __init__(self, spec: FlowNode) -> None:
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

        definition = ctx.kernel.definition_of(ctx.session, ctx.instance)  # type: ignore[attr-defined]
        outgoing = definition.normal_outgoing(ctx.node.code)
        engine = getattr(ctx.kernel, "engine", None)
        audit = RoutingAudit()
        selected = select_outgoing(
            outgoing,
            evaluation_variables(
                ctx.instance,  # type: ignore[attr-defined]
                ctx.variables,
                session=ctx.session,  # type: ignore[attr-defined]
                now=ctx.kernel.config.now(),
            ),
            mode="all_match",
            functions=attach_node(
                expression_functions_of(getattr(engine, "config", None)),
                ctx.session,  # type: ignore[attr-defined]
                ctx.instance.id,  # type: ignore[attr-defined]
                node_calls=audit.node_calls,
            ),
            audit=audit,
        )
        persist_route_decision(
            ctx.session,  # type: ignore[attr-defined]
            ctx.instance.id,  # type: ignore[attr-defined]
            ctx.token.id if ctx.token else None,  # type: ignore[attr-defined]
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
