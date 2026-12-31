"""令牌激活→完成→路由推进序列函数（Kernel 薄方法委托至此，守 300 行红线）。

承载唯一完成序列 ``complete_token_and_route`` 与两段式 ``route``，供 ``Kernel``
（普通完成）、``UserTaskBehavior``（全员自动通过）与 ``finish_wait``（等待收口）
共用——禁止在行为层手抄完成序列。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from procedo.engine.flow.declared_hooks import run_declared_hook
from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.engine.pipeline.error_handling import enter_with_error_handling
from procedo.engine.pipeline.errors import EngineExecutionError, attribute_node_error
from procedo.events.domain import DomainEvent
from procedo.runtime.lifecycle import TERMINAL_INSTANCE_STATES, TokenState

__all__ = [
    "activate",
    "complete_token_and_route",
    "finish_and_route",
    "maybe_complete",
    "route",
]


def activate(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    *,
    source_activity_code: str | None = None,
    reject_flag: bool = False,
    manual_participants: dict[str, list[str]] | None = None,
    defer_completion: bool = False,
) -> TokenRow:
    """激活节点：建令牌 → node_entered → on_enter → 完成判定。

    defer_completion=True 供 ``route`` 两段式扇出：先停靠（令牌+on_enter），
    完结推迟到兄弟臂令牌建齐后——否则即时完结臂会在兄弟令牌不存在时
    触发下游 all 汇聚放行（盲窗）。终态实例拒绝再建新令牌（业务异常，不转故障单）。
    """
    from procedo.errors import TaskNotAvailableError

    if instance.state in TERMINAL_INSTANCE_STATES:
        raise TaskNotAvailableError(
            f"实例 {instance.id} 已处于终态（{instance.state}），不可再激活节点 {node.code}"
        )
    try:
        token = kernel.create_token(
            session,
            instance,
            node.code,
            source_activity_code=source_activity_code,
            reject_flag=reject_flag,
            manual_participants=manual_participants,
        )
        kernel.record_event(
            DomainEvent.NODE_ENTERED,
            {"activity_code": node.code, "token_id": token.id},  # 并行分支可区分
            instance.id,
        )
        ctx = RuntimeNodeContext(kernel, session, instance, node, token)
        if (getattr(node, "on_error", None) or "fail") == "fail":
            run_declared_hook(ctx, node.hooks.on_enter)  # 声明式先于行为：写变量供行为消费
            kernel.behavior_of(node).on_enter(ctx)
        else:
            # 声明了出错处置：进入段在存档点内执行，失败回滚后按 on_error 处置
            enter_with_error_handling(kernel, ctx, node, getattr(node, "on_error", "fail"))
        if not defer_completion:
            maybe_complete(kernel, session, instance, node, token)
    except EngineExecutionError as error:  # 错误归因：挂起可定位节点
        attribute_node_error(error, node.code)
        raise
    return token


def maybe_complete(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
) -> None:
    if token.state != TokenState.UNFINISHED.value:
        return  # 节点已完成（如会签出口已达成）：重复提交不再推进
    ctx = RuntimeNodeContext(kernel, session, instance, node, token)
    # 出错处置出口不走完成判定（节点没做成，直接按处置完结）
    if token.id in kernel.error_exits or kernel.behavior_of(node).try_complete(ctx):
        finish_and_route(kernel, session, instance, node, token)


def finish_and_route(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
) -> None:
    error_exit = kernel.error_exits.pop(token.id, None)
    if error_exit is None:
        complete_token_and_route(kernel, session, instance, node, token)
        return
    # 出错处置出口：节点未正常完成，不走 on_exit；
    # route 用已选定出错连线，continue 走普通出边
    complete_token_and_route(
        kernel,
        session,
        instance,
        node,
        token,
        run_exit_hooks=False,
        outgoing=error_exit.flows if error_exit.on_error == "route" else None,
    )


def complete_token_and_route(
    kernel: Kernel,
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
    """节点完成唯一序列：死循环防线 → on_exit → 声明式 on_exit → finish_token → 事件 → route。

    普通完成（_finish_and_route）、全员自动通过（UserTaskBehavior）与等待收口
    （finish_wait）全部共用本序列，禁止再手工抄写分叉版本。
    """
    kernel.assert_not_dead_loop(session, instance, node)
    ctx = RuntimeNodeContext(kernel, session, instance, node, token)
    if run_exit_hooks:
        kernel.behavior_of(node).on_exit(ctx)
        run_declared_hook(ctx, node.hooks.on_exit)  # 行为语义完成后、令牌落定前
    kernel.finish_token(
        session,
        token,
        approval_exit=approval_exit if approval_exit is not None else token.approval_exit,
    )
    kernel.record_event(
        DomainEvent.NODE_EXITED,
        {"activity_code": node.code, "token_id": token.id},  # 并行分支可区分
        instance.id,
    )
    route(
        kernel,
        session,
        instance,
        node,
        token,
        outgoing=outgoing,
        extra_variables=extra_variables,
    )


def route(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    node: FlowNode,
    token: TokenRow,
    *,
    outgoing: list[SequenceFlow] | None = None,
    extra_variables: Mapping[str, Any] | None = None,
) -> None:
    """路由：出边列表 → on_take 钩子 → 激活目标节点。

    两段式：先全部停靠、再逐个判完结。逐边
    即时处理时，即时完结臂（cc/service）会在兄弟臂令牌创建前的瞬间
    触发下游 all 汇聚放行（盲窗）——汇聚双激活、多出的令牌无人收口。
    先建齐扇出令牌，``should_release`` 的可达性判定即健全。
    """
    definition = kernel.definition_of(session, instance)
    ctx = RuntimeNodeContext(kernel, session, instance, node, token)
    if extra_variables:
        ctx.routing_extra = dict(extra_variables)
    flows = outgoing if outgoing is not None else kernel.behavior_of(node).get_outgoing(ctx)
    entered: list[tuple[FlowNode, TokenRow, bool]] = []
    for flow in flows:
        if instance.state in TERMINAL_INSTANCE_STATES:
            break  # 兄弟出边先到结束节点：实例已落终态，不再激活
        target = kernel._take_flow(session, instance, flow, token, definition)
        if target is not None:
            entered.append(target)
    for target_node, target_token, racing_cancel in entered:
        if racing_cancel:  # any 放行者的竞速收尾，完结前执行（时序见 _advance）
            kernel.cancel_racing_arms(session, instance, definition, target_node.code)
        maybe_complete(kernel, session, instance, target_node, target_token)


if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow
