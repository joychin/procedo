"""Mermaid 只读导出投影：流程定义 → ``flowchart TD`` 文本。

定位（既有裁定）：Mermaid 只可作**只读导出**，绝不当定义格式或导入来源——
图给「看一眼」（贴 README/评审/任意 Markdown 页），审细节与编辑走设计器。
输出是标准 Mermaid flowchart 语法：GitHub/语雀等原生渲染，零依赖。

形状约定：start/end＝ stadium，branch＝菱形，cc_task＝平行四边形，
call_activity＝ subroutine，wait＝六角，user_task/service_task＝矩形；
条件边带公式标签，缺省边虚线标「缺省」。
"""

from __future__ import annotations

from typing import Any

from procedo.definitions.definition import ProcessDefinition

__all__ = ["export_mermaid"]

# kind → Mermaid 形状包裹（未知 kind 兜底矩形，模板往返无损原则同款）
_SHAPE: dict[str, tuple[str, str]] = {
    "start": ("([", "])"),
    "end": ("([", "])"),
    "branch": ("{", "}"),
    "cc_task": ("[/", "/]"),
    "call_activity": ("[[", "]]"),
    "wait": ("{{", "}}"),
}


def _esc_label(text: str) -> str:
    """节点标签转义：引号换单引号、换行折空格（标签在双引号内，安全）。"""
    return text.replace('"', "'").replace("\n", " ").strip()


def _esc_edge(text: str) -> str:
    """边标签转义：管道符与引号是 Mermaid 边标签的语法字符，转 HTML 实体。"""
    return text.replace("&", "&amp;").replace("|", "&#124;").replace('"', "&quot;")


def _node_label(node: Any) -> str:
    label = _esc_label(node.name or node.code)
    multi = getattr(node, "multi_instance", None)
    if multi is not None:
        # 会签配置有 mode；多实例子流程没有（按人/按数据展开的来源由 items 键区分）
        mode = multi.get("mode") if isinstance(multi, dict) else getattr(multi, "mode", None)
        label += f"（{mode}多实例）" if mode else "（多实例子流程）"
    if getattr(node, "candidate_groups", None) or getattr(node, "candidate_users", None):
        label += "（候选池）"
    return label


def export_mermaid(definition: ProcessDefinition) -> str:
    """把流程定义导出为 Mermaid ``flowchart TD`` 文本（只读投影，不可回导）。"""
    lines = ["flowchart TD"]
    for node in definition.nodes:
        left, right = _SHAPE.get(node.kind, ("[", "]"))
        lines.append(f'    {node.code}{left}"{_node_label(node)}"{right}')
    for flow in definition.flows:
        if flow.condition:
            lines.append(f'    {flow.source} -->|"{_esc_edge(flow.condition)}"| {flow.target}')
        elif flow.is_default:
            lines.append(f"    {flow.source} -.->|缺省| {flow.target}")
        elif flow.name:
            lines.append(f'    {flow.source} -->|"{_esc_edge(flow.name)}"| {flow.target}')
        else:
            lines.append(f"    {flow.source} --> {flow.target}")
    return "\n".join(lines)
