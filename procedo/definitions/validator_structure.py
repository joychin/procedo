"""结构规则（validator 编排件的规则组二）：唯一性 / kind 注册 / 端点 / 可达性 /
平行重边。

入口符号经 validator_rules
原位再导出，编排方 import 路径不变。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from procedo.definitions.builtin import KIND_END, KIND_START, KIND_USER_TASK
from procedo.definitions.graph import forward_reachable

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition
    from procedo.runtime.registry import NodeRegistry

__all__ = ["check_node_fields", "check_structure"]

IssueFn = Callable[..., None]


def check_structure(
    definition: ProcessDefinition,
    registry: NodeRegistry,
    error: IssueFn,
    warning: IssueFn,
) -> None:
    """唯一性 / kind 注册 / start-end 结构 / 端点存在 / 出入边完备 / 可达性。"""
    nodes = {n.code: n for n in definition.nodes}

    # —— 唯一性与编码 ——
    seen: set[str] = set()
    for node in definition.nodes:
        if not node.code:
            error("node.code.empty", "节点编码为空")
        if node.code in seen:
            error("node.code.duplicate", f"节点编码重复：{node.code}", node=node.code)
        seen.add(node.code)

    # —— kind 注册（G2：未知 kind 设计期拦截）——
    for node in definition.nodes:
        if node.kind not in registry:
            error(
                "node.kind.unregistered",
                f"未注册的节点类型 kind={node.kind!r}（已注册：{', '.join(registry.kinds())}）",
                node=node.code,
            )

    # —— start/end 结构 ——
    starts = [n for n in definition.nodes if n.kind == KIND_START]
    ends = [n for n in definition.nodes if n.kind == KIND_END]
    if len(starts) != 1:
        error("structure.start.count", f"必须有且仅有一个 start 节点，当前 {len(starts)} 个")
    if not ends:
        error("structure.end.missing", "至少需要一个 end 节点")

    for node in definition.nodes:
        if node.kind == KIND_START and definition.incoming(node.code):
            error("structure.start.incoming", "start 节点不允许有入边", node=node.code)
        if node.kind == KIND_END and definition.outgoing(node.code):
            error("structure.end.outgoing", "end 节点不允许有出边", node=node.code)

    # —— 平行重边：同一对节点多条连线＝改版对比与破坏性
    # —— 判定的半盲形态（diff/R4 按 source→target 建键只见一条）——设计期
    # —— 禁止；多条件到同一目标用多条不同 source 或改条件表达式。
    edge_pairs: dict[tuple[str, str], str] = {}
    for flow in definition.flows:
        pair = (flow.source, flow.target)
        if pair in edge_pairs:
            error(
                "structure.flow.duplicate",
                f"节点 {flow.source} → {flow.target} 存在平行重边（与 "
                f"{edge_pairs[pair]} 重复）：改版对比与破坏性判定对该形态半盲，"
                "请合并为一条（多条件用 && / || 表达）",
                flow=flow.flow_code(),
            )
        else:
            edge_pairs[pair] = flow.flow_code()

    # —— 连线端点存在性 ——
    for flow in definition.flows:
        for end, role in ((flow.source, "source"), (flow.target, "target")):
            if end not in nodes:
                error(
                    "flow.endpoint.missing",
                    f"连线 {role} 节点不存在：{end}",
                    flow=flow.flow_code(),
                )

    # —— 入边/出边完备性 ——
    # reject_target 是运行期的真实转移（驳回令牌落目标节点，
    # tasks/reject_flow：显式 target > 节点 reject_target > 来源节点）——
    # 可达性判定必须把它算作入边，否则「驳回进专用重报/驳回节点」的合法形态
    # 会被误报不可达（2026-12-31 冷启动与多智能体对打走查发现）。
    reject_incoming: set[str] = set()
    for node in definition.nodes:
        target = getattr(node, "reject_target", None)
        if target and target in nodes:
            reject_incoming.add(target)

    for node in definition.nodes:
        if node.kind == KIND_START:
            continue
        if not definition.incoming(node.code) and node.code not in reject_incoming:
            warning("structure.node.unreachable", "节点不可达（无入边）", node=node.code)
        if node.kind != KIND_END and not definition.outgoing(node.code):
            error("structure.node.deadend", "非 end 节点必须有出边", node=node.code)

    # —— 从 start 出发的可达性（转移边＝连线 + reject_target 隐式引用）——
    reachable = forward_reachable(definition)
    if reachable is not None:
        for node in definition.nodes:
            if node.code not in reachable:
                warning("structure.node.unreachable", "节点从 start 不可达", node=node.code)

    # —— 会签出口字段错位：approve_exit/disapprove_exit 写在
    # —— 节点顶层会被 extra 袋静默收下，而行为只读 multi_instance 内同名字段——
    # —— 出口公式零告警失效、静默回退全票。设计期拦下并指路（可见优于静默）。
    for node in definition.nodes:
        if node.kind != KIND_USER_TASK:
            continue
        for field in ("approve_exit", "disapprove_exit"):
            if getattr(node, field, None) is not None:
                error(
                    "user_task.exit.misplaced",
                    f"{field} 写在节点顶层不生效（行为只读 multi_instance 内同名字段）——"
                    f"请放进 multi_instance",
                    node=node.code,
                )


def check_node_fields(
    definition: ProcessDefinition,
    registry: NodeRegistry,
    warning: IssueFn,
) -> None:
    """节点未知字段 lint。

    ``FlowNode`` 为模板往返与宿主扩展保留 ``extra="allow"``（``properties``
    是官方扩展袋），代价是拼错的键会被扩展袋静默收下——行为层按声明字段
    读取，未知键零信号失效。三档形态里两档此前完全无信号：可选带缺省
    字段拼错（route_mode/advance_policy…）＝语义静默漂移；字段挂错 kind
    （deadlines 写上 service_task）＝静默忽略；必配字段拼错由
    ``user_task.no_participant`` 等既有规则兜底，但报的是「槽位为空」、
    点不到拼错的键。本规则补齐精确信号：点名键、就地改名；宿主自定义
    数据放 properties（声明字段，不触发）。
    节点对象只装了基类袋（FlowBuilder 不带 registry 构建，全部 kind 字段
    落袋）时不误报：键属于本 kind spec 的声明字段即放行。
    """
    for node in definition.nodes:
        if node.kind not in registry:
            continue  # node.kind.unregistered 已拦，不叠加噪音
        declared = set(registry.spec_cls(node.kind).model_fields)
        extras = node.model_extra or {}
        for key in sorted(extras):
            if key in declared:
                continue
            warning(
                "node.field.unknown",
                f"未声明的字段 {key!r}：会被扩展袋静默收下、行为层读不到"
                "（多为拼写错误；宿主自定义数据请放 properties）",
                node=node.code,
            )
