"""路由工作栈：推进环的显式迭代化（深直通链根治，语义不变）。

递归版的环 ``route → maybe_complete → finish_and_route → complete_token_and_route
→ route`` 每节点约 7 帧，纯自动直通链约 200 节点即爆栈。迭代化后 ``route``
只做两件事：出边决策（照旧，路由决策行同刻落库）+ 把「逐边停靠」「逐目标
完结」压入 Kernel 的工作栈；``complete_token_and_route`` 末尾起泵
（:func:`drain_route_work`），泵内（``_draining``）再入队不起泵——由运行中
的循环接管，调用栈深度与链长无关。

顺序语义与递归版逐帧一致（工作栈 LIFO ＝ 深度优先）：

- 两段式：停靠段（全部扇出令牌建齐）先于完结段（逐个 ``maybe_complete``），
  all 汇聚放行判据不进盲窗；
- ``on_enter`` 自动通过触发的整棵子树完结发生在兄弟停靠之前（递归版是停靠
  循环内的内联递归，LIFO 天然复现：停靠项处理中入队的子树项压在余边项之上）；
- 竞速收尾（``cancel_racing_arms``）在该目标完结判定前、且在前序目标整棵
  子树落定之后（完结段逐项出栈，余量先行入栈）；
- 嵌套链根（子流程/多实例子流程逐个 ``activate``、驳回复活、管理员手术）
  经 :func:`settle_route_work` 同步收束到 mark——本链跑完才返回，与递归版
  「子链内联跑完」一致；mark 之下的项属外层链，不越界处理。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from procedo.runtime.lifecycle import TERMINAL_INSTANCE_STATES

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.definition import ProcessDefinition
    from procedo.definitions.flow import SequenceFlow
    from procedo.definitions.node import FlowNode
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = ["drain_route_work", "settle_route_work"]


@dataclass
class _ParkStep:
    """停靠段工作项：逐边 ``_take_flow``（令牌+node_entered+on_enter），耗尽转完结段。"""

    instance: ProcessInstanceRow
    source_token: TokenRow
    definition: ProcessDefinition
    flows: list[SequenceFlow]  # 尚未停靠的出边（头部＝下一边）
    entered: list[tuple[FlowNode, TokenRow, bool]]  # 已停靠目标（同一路由的各步共享累积）


@dataclass
class _CompleteBatch:
    """完结段工作项：逐目标竞速收尾＋完结判定；余量先行入栈（子树先于兄弟）。"""

    instance: ProcessInstanceRow
    definition: ProcessDefinition
    targets: list[tuple[FlowNode, TokenRow, bool]]  # 待完结（头部＝下一个）


def drain_route_work(kernel: Kernel, session: Session) -> None:
    """推进工作栈至清空（链根起泵；泵内调用只入队不起泵，防逐帧重入）。

    异常弃单：残余工作项随命令回滚丢弃（清栈防污染同内核的后续命令）——
    与递归版「异常中止循环、上层回滚」同语义。
    """
    stack = kernel._route_work
    if kernel._draining or not stack:
        return
    kernel._draining = True
    try:
        while stack:
            _process_item(kernel, session, stack.pop())
    finally:
        kernel._draining = False
        stack.clear()


def settle_route_work(kernel: Kernel, session: Session, *, mark: int) -> None:
    """嵌套链根的同步收束：处理 mark 之上的全部工作项后返回。

    ``activate(defer_completion=False)`` 的语义是「本链同步跑完再返回」
    （子流程/多实例逐子启动、驳回复活、管理员手术的调用方紧跟着读结果）：
    泵内只收束本链入队的项；泵外（complete_token_and_route 的链根泵已清栈）
    直接收尾。
    """
    if not kernel._draining:
        drain_route_work(kernel, session)
        return
    stack = kernel._route_work
    while len(stack) > mark:
        _process_item(kernel, session, stack.pop())


def _process_item(kernel: Kernel, session: Session, item: _ParkStep | _CompleteBatch) -> None:
    """处理一个工作项；新入队项压在栈顶，由泵的 LIFO 循环接管。"""
    from procedo.engine.pipeline.kernel_flow import maybe_complete  # 防模块环

    if isinstance(item, _CompleteBatch):
        node, token, racing = item.targets[0]
        rest = item.targets[1:]
        if rest:  # 余量先入栈：本目标的整棵子树（后压栈）先于兄弟落定
            kernel._route_work.append(_CompleteBatch(item.instance, item.definition, rest))
        if racing:
            kernel.cancel_racing_arms(session, item.instance, item.definition, node.code)
        maybe_complete(kernel, session, item.instance, node, token)
        return
    if item.instance.state in TERMINAL_INSTANCE_STATES:
        # 递归版 break：弃余边，已停靠目标照常转完结段
        if item.entered:
            kernel._route_work.append(
                _CompleteBatch(item.instance, item.definition, list(item.entered))
            )
        return
    if len(item.flows) > 1:  # 余边先入栈：本边 on_enter 触发的子树完结先落定
        kernel._route_work.append(
            _ParkStep(
                item.instance, item.source_token, item.definition, item.flows[1:], item.entered
            )
        )
    target = kernel._take_flow(
        session, item.instance, item.flows[0], item.source_token, item.definition
    )
    if target is not None:
        item.entered.append(target)
    if len(item.flows) == 1 and item.entered:
        kernel._route_work.append(
            _CompleteBatch(item.instance, item.definition, list(item.entered))
        )
