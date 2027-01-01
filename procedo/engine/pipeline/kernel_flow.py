"""令牌激活→完成→路由推进序列函数（Kernel 薄方法委托至此，守 300 行红线）。

承载唯一完成序列 ``complete_token_and_route`` 与两段式 ``route``，供 ``Kernel``
（普通完成）、``UserTaskBehavior``（全员自动通过）与 ``finish_wait``（等待收口）
共用——禁止在行为层手抄完成序列。

推进环已迭代化（route_work.py）：``route`` 只决策与停靠入队，停靠/完结由
显式工作栈的泵按 LIFO 深度优先推进，调用栈深度与链长无关——深直通链不再
随节点数爆栈；顺序语义与递归版逐帧一致（route_work 模块 docstring 有全清单）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from procedo.engine.flow.declared_hooks import run_declared_hook
from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.engine.pipeline.error_handling import enter_with_error_handling
from procedo.engine.pipeline.errors import EngineExecutionError, attribute_node_error
from procedo.engine.pipeline.route_work import (
    _ParkStep,
    drain_route_work,
    settle_route_work,
)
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
    # 嵌套链根边界：直调激活（子流程/MI 逐子启动、驳回复活、管理员手术）的
    # 语义是「本链同步跑完再返回」——完结判定后只收束本链入队的工作项
    settle_mark = len(kernel._route_work)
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
            settle_route_work(kernel, session, mark=settle_mark)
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
    route 末尾起泵：本令牌扇出的停靠/完结工作项在此收束（链根）或转交运行中
    的外层泵（泵内调用只入队——防逐帧重入，调用栈深度与链长无关）。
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
    if token.approval_exit == "reject" and kernel.behavior_of(node).reject_exit_via_target:
        # 否决侧出口（进入节点即满足否决条件时走到这里）：与驳回动作同一条回退路径——
        # 并行兄弟令牌归零、激活驳回目标（reject_flag=True）。行为能力标志区分节点。
        from procedo.tasks.reject_exit import activate_reject_exit

        activate_reject_exit(kernel, session, instance, node, token)
        return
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
    """路由：出边列表 → on_take 钩子 → 停靠目标节点 → 完结段入工作栈并起泵。

    两段式语义不变：先全部停靠、再逐个判完结——逐边即时处理时，即时完结臂
    （cc/service）会在兄弟臂令牌创建前的瞬间触发下游 all 汇聚放行（盲窗），
    汇聚双激活、多出的令牌无人收口；先建齐扇出令牌，``should_release`` 的
    可达性判定即健全。完结段不再内联递归：停靠与完结都是工作项（route_work），
    由泵按 LIFO 深度优先逐项推进，调用栈深度与链长无关。
    """
    definition = kernel.definition_of(session, instance)
    ctx = RuntimeNodeContext(kernel, session, instance, node, token)
    if extra_variables:
        ctx.routing_extra = dict(extra_variables)
    flows = outgoing if outgoing is not None else kernel.behavior_of(node).get_outgoing(ctx)
    if not flows:
        return
    kernel._route_work.append(
        _ParkStep(
            instance=instance,
            source_token=token,
            definition=definition,
            flows=list(flows),
            pos=0,
            entered=[],
        )
    )
    drain_route_work(kernel, session)  # 链根起泵（泵内推进由运行中的循环接管）


if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow
