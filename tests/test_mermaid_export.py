"""Mermaid 只读导出投影（procedo.definitions.mermaid）的形状与转义测试。

覆盖：八种 kind 的形状映射、条件边公式标签（管道/引号转义）、缺省边虚线、
多实例/候选池标注、标签引号转义、examples 全模板可渲染。
"""

from __future__ import annotations

import json
from pathlib import Path

from procedo.api import create_registry, export_mermaid, load_definition, load_definition_file

# 全 kind 定义（覆盖八种形状映射；service_task handler 未注册不影响导出）
_ALL_KINDS = {
    "code": "all_kinds",
    "name": "全形状",
    "nodes": [
        {"code": "start", "name": "开始", "kind": "start"},
        {"code": "ask", "name": "人工审批", "kind": "user_task"},
        {"code": "call", "name": "服务调用", "kind": "service_task", "handler": "noop"},
        {"code": "route", "name": "分流", "kind": "branch", "route_mode": "first_match"},
        {"code": "cc", "name": "传阅", "kind": "cc_task", "recipients": ["initiator"]},
        {"code": "child", "name": "子流程", "kind": "call_activity", "sub_definition_code": "sub"},
        {
            "code": "hold",
            "name": "等待",
            "kind": "wait",
            "wait": {"mode": "duration", "after_minutes": 30},
        },
        {"code": "stop", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "ask"},
        {"source": "ask", "target": "route"},
        {"source": "route", "target": "call", "condition": "amount > 100"},
        {"source": "route", "target": "cc", "is_default": True},
        {"source": "call", "target": "child"},
        {"source": "child", "target": "hold"},
        {"source": "hold", "target": "stop"},
        {"source": "cc", "target": "stop"},
    ],
}


def _render(spec_text: str) -> str:
    return export_mermaid(load_definition(spec_text, create_registry()))


def test_shapes_for_all_kinds() -> None:
    text = _render(json.dumps(_ALL_KINDS))
    assert 'start(["开始"])' in text
    assert 'ask["人工审批"]' in text
    assert 'route{"分流"}' in text
    assert 'cc[/"传阅"/]' in text
    assert 'child[["子流程"]]' in text
    assert 'hold{{"等待"}}' in text
    assert 'stop(["结束"])' in text


def test_condition_formula_label_and_default_dashed() -> None:
    text = _render(json.dumps(_ALL_KINDS))
    assert 'route -->|"amount > 100"| call' in text
    assert "route -.->|缺省| cc" in text


def test_edge_label_escapes_pipes_and_quotes() -> None:
    spec = {
        "code": "esc",
        "nodes": [
            {"code": "s", "name": "s", "kind": "start"},
            {"code": "a", "name": "a", "kind": "user_task", "assignee": "'u_bob'"},
            {"code": "e", "name": "e", "kind": "end"},
        ],
        "flows": [
            {"source": "s", "target": "a", "condition": 'x == "a|b"'},
            {"source": "a", "target": "e", "name": "通过|放行"},
        ],
    }
    text = _render(json.dumps(spec))
    assert 's -->|"x == &quot;a&#124;b&quot;"| a' in text
    assert 'a -->|"通过&#124;放行"| e' in text


def test_node_annotations_and_quote_escaping() -> None:
    spec = {
        "code": "anno",
        "nodes": [
            {"code": "s", "name": '含"引号"的名字', "kind": "start"},
            {
                "code": "multi",
                "name": "会签",
                "kind": "user_task",
                "assignees": ["'u_a'", "'u_b'"],
                "multi_instance": {
                    "mode": "parallel",
                    "approve_exit": "task.approve_count * 2 > task.item_count",
                },
            },
            {
                "code": "pool",
                "name": "财务",
                "kind": "user_task",
                "candidate_groups": ["'role:finance'"],
            },
            {"code": "e", "name": "e", "kind": "end"},
        ],
        "flows": [
            {"source": "s", "target": "multi"},
            {"source": "multi", "target": "pool"},
            {"source": "pool", "target": "e"},
        ],
    }
    text = _render(json.dumps(spec))
    assert "s([\"含'引号'的名字\"])" in text
    assert 'multi["会签（parallel多实例）"]' in text
    assert 'pool["财务（候选池）"]' in text


def test_all_examples_render() -> None:
    """examples 全流程模板可渲染：flowchart 开头、每个节点 code 都出现。

    examples/ 里还有场景/演练剧本（*_scenario.json 等，非流程定义）——加载
    失败且无 nodes 键的按剧本型跳过；有 nodes 键而加载失败＝真坏模板，照常红。
    """
    from procedo.errors import ProcedoError

    examples = sorted((Path(__file__).parent.parent / "examples").glob("*.json"))
    assert examples, "examples 模板缺失"
    for path in examples:
        raw = json.loads(path.read_text())
        try:
            spec = load_definition_file(path, create_registry())
        except ProcedoError:
            assert "nodes" not in raw, f"{path.name}: 有 nodes 却不是合法定义"
            continue
        text = export_mermaid(spec)
        assert text.startswith("flowchart TD"), path.name
        for node in spec.nodes:
            assert node.code in text, f"{path.name}: 节点 {node.code} 未渲染"


def test_multi_instance_call_activity_label_does_not_crash() -> None:
    """回归（按数据展开批顺带修）：带 multi_instance 的子流程节点导出不崩。

    修前标注只认会签配置的 ``mode`` 字段——多实例子流程的配置没有 mode，
    ``procedo graph <含 MI 子流程的模板>`` 直接 AttributeError。
    """
    spec = load_definition(
        {
            "code": "mi_graph",
            "nodes": [
                {"code": "s", "name": "开始", "kind": "start"},
                {
                    "code": "each",
                    "name": "逐项确认",
                    "kind": "call_activity",
                    "process_code": "child",
                    "multi_instance": {"items": ["assets"]},
                },
                {"code": "e", "name": "结束", "kind": "end"},
            ],
            "flows": [{"source": "s", "target": "each"}, {"source": "each", "target": "e"}],
        },
        create_registry(),
    )
    text = export_mermaid(spec)
    assert "逐项确认（多实例子流程）" in text
