"""节点出错处理（on_error）：on_enter 段失败后的存档点回滚与处置。

适用节点：service_task / call_activity（会调用外部代码的节点）。``on_error``
缺省 ``fail``＝技术故障整笔回滚、挂起、落故障单（既有语义不变）；声明
``continue`` / ``route`` 时，节点进入段（声明式 on_enter 钩子 + 行为 on_enter）
在存档点内执行，抛 ``EngineExecutionError`` 即：

1. **回滚到进入段之前**——handler 写了一半的变量、嵌套命令建的行、子实例、
   路由审计行全部撤销；令牌与 node_entered 事件（存档点之前落的）保留；
2. **命令级缓冲复原**——回滚区间内追加的事件不投 outbox、新触及的实例退出
   归因集合（否则故障单会挂到已回滚的实例上）、变量改前快照回到进入段之前
   （否则命令尾会把「撤销」记成一次反向改动）、handler 内嵌套命令失败留下
   的延迟故障单作废（已处置的错误不该在提交后再冒出一张故障单）；
3. **处置**：``error_mappings`` 求值写入实例变量（``error.code`` /
   ``error.message`` 可用）；``continue`` 照常完结走普通出边（节点等于没做成，
   下游要知道出过错就靠 error_mappings 写的变量）；``route`` 按声明顺序求值
   出错连线（``trigger=error``），命中即走、无条件出错连线兜底，无一命中＝
   未被接住，按原错误挂起；
4. 落 ``node_error_handled`` 事件 + 一行路由决策（``mode=on_error``，快照带
   错误码/消息）——处置过的事实进审计面，不进故障单（故障单＝需要人介入）。

节点**不算正常完成**：令牌完结时不走行为 on_exit 与声明式 on_exit 钩子
（节点没做成事，「完成」钩子不该跑），node_exited 照发（令牌时间线配对）。
处置出口挂在内核 ``error_exits``（令牌 id → ErrorExit），由 ``_finish_and_route``
消费——处置与完结在同一条内核推进链内（停靠令牌的两段式扇出也在同一链）。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from procedo.engine.context import RuntimeNodeContext
from procedo.engine.declared_hooks import run_declared_hook
from procedo.engine.errors import EngineExecutionError, RouteError, error_code_of
from procedo.engine.nested_command import _in_dbapi_transaction
from procedo.persistence.savepoint import savepoint
from procedo.runtime.behavior import NodeBehavior, NodeContext

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.kernel import Kernel
    from procedo.engine.ops import CommandContext
    from procedo.engine.route_audit import RoutingAudit
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = ["AUDIT_MODE", "ErrorExit", "ErrorExitBehavior", "enter_with_error_handling"]

# 路由决策行的 mode 值：出错处置的决策行（与 all_match / first_match 并列）
AUDIT_MODE = "on_error"


@dataclass
class ErrorExit:
    """一次已处置的节点出错（内核 error_exits 的值；令牌完结时消费）。"""

    on_error: str
    code: str
    message: str
    flows: list[SequenceFlow] = field(default_factory=list)

    def routing_override(self, node: FlowNode) -> NodeBehavior | None:
        """令牌完结时的路由覆写：route＝出错连线；continue＝None（交还普通路由）。"""
        return ErrorExitBehavior(node, self.flows) if self.on_error == "route" else None


class ErrorExitBehavior(NodeBehavior):
    """出错出口的路由覆写（behavior_override 中介，同 wait 快照注入先例）。

    只给出处置时刻已选定的出错连线——条件求值与路由决策行都已在处置点完成
    （那里才知道错误码；重求一遍既浪费也会让决策行重复）。
    """

    def __init__(self, node: FlowNode, flows: list[SequenceFlow]) -> None:
        super().__init__(node)
        self.flows = flows

    def get_outgoing(self, ctx: NodeContext) -> list[SequenceFlow]:
        return self.flows


def enter_with_error_handling(
    kernel: Kernel, ctx: RuntimeNodeContext, node: FlowNode, on_error: str
) -> None:
    """在存档点内执行节点进入段；失败则回滚并按 ``on_error`` 处置（见模块 docstring）。"""
    from procedo.engine.errors import attribute_node_error

    session, instance, token = ctx.session, ctx.instance, ctx.token
    assert token is not None
    command_ctx: CommandContext | None = getattr(kernel, "command_ctx", None)
    events_start = len(kernel.events)
    touched_before = set(command_ctx.instances_touched) if command_ctx is not None else set()
    history_before = (
        {key: copy.deepcopy(value) for key, value in command_ctx.variable_before.items()}
        if command_ctx is not None
        else {}
    )
    deferred_before = len(command_ctx.deferred_incidents) if command_ctx is not None else 0
    attribution = (
        (
            command_ctx.write_source,
            command_ctx.write_actor,
            command_ctx.write_reason,
            command_ctx.suppress_events,
        )
        if command_ctx is not None
        else None
    )
    behavior = kernel.behavior_of(node)
    savepointed = _in_dbapi_transaction(session)
    try:
        if savepointed:
            with savepoint(session):
                run_declared_hook(ctx, node.hooks.on_enter)
                behavior.on_enter(ctx)
        else:  # 令牌已落库即已在事务中——本分支理论不可达；无存档点就不假装能处置
            run_declared_hook(ctx, node.hooks.on_enter)
            behavior.on_enter(ctx)
    except EngineExecutionError as error:
        if not savepointed:
            raise
        _restore_command_state(
            kernel,
            command_ctx,
            events_start,
            touched_before,
            history_before,
            deferred_before,
            attribution,
        )
        try:
            kernel.error_exits[token.id] = _resolve_exit(
                kernel, session, instance, node, token, on_error, error
            )
        except EngineExecutionError as handling_error:
            attribute_node_error(handling_error, node.code)
            raise


def _restore_command_state(
    kernel: Kernel,
    command_ctx: CommandContext | None,
    events_start: int,
    touched_before: set[str],
    history_before: dict[str, dict[str, Any]],
    deferred_before: int,
    attribution: tuple[str, str | None, str | None, bool] | None,
) -> None:
    """回滚区间内动过的命令级缓冲复原（存档点只管行，不管这些 Python 态）。"""
    del kernel.events[events_start:]  # 对应行已回滚，事件不能先行
    if command_ctx is None:
        return
    command_ctx.instances_touched.intersection_update(touched_before)
    command_ctx.variable_before.clear()
    command_ctx.variable_before.update(history_before)
    del command_ctx.deferred_incidents[deferred_before:]
    if attribution is not None:
        (
            command_ctx.write_source,
            command_ctx.write_actor,
            command_ctx.write_reason,
            command_ctx.suppress_events,
        ) = attribution


def _resolve_exit(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
    on_error: str,
    error: EngineExecutionError,
) -> ErrorExit:
    """处置一次已回滚的节点出错：写 error_mappings → 选路 → 落事件与决策行。"""
    from procedo.definitions.contract import check_variable_write, input_schema_of
    from procedo.engine.command_tail import variable_write_source
    from procedo.engine.mapping_values import WRITE_SOURCE_ERROR_MAPPING, evaluate_mappings
    from procedo.engine.route_audit import RoutingAudit, persist_route_decision, snapshot_of
    from procedo.engine.routing import evaluation_variables, select_outgoing
    from procedo.errors import ProcedoError
    from procedo.events.domain import DomainEvent
    from procedo.expr.context import expression_functions_of
    from procedo.tasks.facts import attach_node

    config = kernel.config
    code = error_code_of(error)
    message = str(error)
    fact = {"code": code, "message": message}
    engine = getattr(kernel, "engine", None)
    # 回滚后重建上下文：旧 ctx 持有的变量字典引用已随回滚失效
    fresh = RuntimeNodeContext(kernel, session, instance, node, token)

    def context() -> dict[str, Any]:
        return {
            **evaluation_variables(instance, fresh.variables, session=session, now=config.now()),
            "error": dict(fact),
        }

    def functions(audit: RoutingAudit | None = None) -> Any:
        return attach_node(
            expression_functions_of(getattr(engine, "config", None)),
            session,
            instance.id,
            node_calls=audit.node_calls if audit is not None else None,
        )

    mappings = getattr(node, "error_mappings", None) or {}
    if mappings:
        values = evaluate_mappings(
            f"节点 {node.code} error_mappings", mappings, variables=context(), functions=functions()
        )
        try:
            check_variable_write(
                values,
                {**fresh.variables, **values},
                input_schema_of(instance),
                boundary="node_output",
            )
        except ProcedoError as exc:  # 处置自身产出违约＝技术故障（挂起+故障单）
            raise EngineExecutionError(
                f"节点 {node.code} 出错处置的 error_mappings 写入被拒：{exc}"
            ) from error
        with variable_write_source(
            getattr(kernel, "command_ctx", None), WRITE_SOURCE_ERROR_MAPPING
        ):
            fresh.variables.update(values)

    audit = RoutingAudit()
    selected: list[SequenceFlow] = []
    if on_error == "route":
        try:
            selected = select_outgoing(
                kernel.definition_of(session, instance).error_outgoing(node.code),
                context(),
                mode="first_match",
                functions=functions(audit),
                audit=audit,
            )
        except RouteError:
            raise EngineExecutionError(
                f"节点 {node.code} 出错（{code}: {message}）且出错连线无一命中"
                "——按未处置的技术故障挂起"
            ) from error
        audit.mode = AUDIT_MODE
    else:
        audit.source = node.code
        audit.mode = AUDIT_MODE
        audit.snapshot = snapshot_of(context(), {})
    audit.snapshot["error"] = {**fact, "on_error": on_error}
    # 决策行在处置点落（两种模式同一处）：continue 一行（selected 为空）、
    # route 一行（逐条出错连线的公式与结果）——试跑报告与审计面据此呈现
    persist_route_decision(session, instance.id, token.id, audit)
    kernel.record_event(
        DomainEvent.NODE_ERROR_HANDLED,
        {
            "activity_code": node.code,
            "token_id": token.id,
            "on_error": on_error,
            "code": code,
            "message": message,
            "selected": [flow.flow_code() for flow in selected],
        },
        instance.id,
    )
    return ErrorExit(on_error, code, message, selected)
