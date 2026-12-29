"""README 事实守卫：两份 README（英文 / 简体中文）里引用代码的数字与清单不得漂移。

来源：2026-12-29 README 审阅——一天之内三处漂移（公开面 97→98 符号；MCP 自称 21 个
工具但清单只列 19 个；测试数 1467 对 1712）。README 自称「示例全部实跑验证」，这里把
能对照代码的事实钉住：MCP 工具数与清单、领域事件数、公开面符号数、内置节点表、
相对链接与页内锚点、定义示例可部署、两份 README 章节同构。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from procedo import api
from procedo.api import ProcessEngine, create_registry, load_definition
from procedo.contrib.mcp.catalog import TOOL_NAMES
from procedo.events.domain import DomainEvent

_ROOT = Path(__file__).resolve().parent.parent
_READMES = [_ROOT / "README.md", _ROOT / "README.zh-CN.md"]
_INDEXED = [*_READMES, _ROOT / "llms.txt"]

_FENCE = re.compile(r"```.*?```", re.S)
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^#{1,6} (.+)$", re.M)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _numbers(text: str, pattern: str) -> list[str]:
    """提取所有捕获组里的数字（多分支正则每次只命中一组）。"""
    found = []
    for match in re.findall(pattern, text):
        found.extend([match] if isinstance(match, str) else [g for g in match if g])
    return found


def _slug(heading: str) -> str:
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading.strip().lower()))


def _assert_single_value(counts: list[str], expected: int, what: str) -> None:
    assert counts, f"README 未写出{what}"
    assert set(counts) == {str(expected)}, (
        f"{what}漂移：README 写 {sorted(set(counts))}，代码实际 {expected}"
    )


@pytest.mark.parametrize("path", _READMES, ids=lambda p: p.name)
def test_mcp_tool_count_and_list_match_catalog(path: Path) -> None:
    text = _text(path)
    counts = _numbers(text, r"MCP (\d+) 个工具|(\d+) MCP tools")
    assert len(counts) >= 2, "README 至少在导语与 MCP 小节各写一次工具数"
    _assert_single_value(counts, len(TOOL_NAMES), "MCP 工具数")
    missing = sorted(tool for tool in TOOL_NAMES if f"`{tool}`" not in text)
    assert not missing, f"README 的 MCP 工具清单漏了：{missing}"


@pytest.mark.parametrize("path", _READMES, ids=lambda p: p.name)
def test_domain_event_count_matches_enum(path: Path) -> None:
    counts = _numbers(_text(path), r"(\d+) ?种?领域事件|(\d+) domain events")
    _assert_single_value(counts, len(DomainEvent), "领域事件数")


@pytest.mark.parametrize("path", _READMES, ids=lambda p: p.name)
def test_public_surface_size_matches_api(path: Path) -> None:
    counts = _numbers(_text(path), r"(\d+) 符号冻结|(\d+) public symbols")
    _assert_single_value(counts, len(api.__all__), "公开面符号数")


@pytest.mark.parametrize("path", _READMES, ids=lambda p: p.name)
def test_builtin_kinds_table_matches_registry(path: Path) -> None:
    kinds = set(create_registry().kinds())
    rows = set(re.findall(r"^\| `([a-z_]+)` \|", _text(path), flags=re.M))
    assert rows == kinds, (
        f"内置节点表漂移：README 多出 {sorted(rows - kinds)}，缺 {sorted(kinds - rows)}"
    )


@pytest.mark.parametrize("path", _READMES, ids=lambda p: p.name)
def test_definition_example_deploys(path: Path) -> None:
    """README 的 jsonc 示例照抄即可发布——不是只看不跑的装饰。"""
    blocks = re.findall(r"```jsonc\n(.*?)```", _text(path), flags=re.S)
    assert len(blocks) == 1, "README 应恰有一段 jsonc 流程定义示例"
    definition = load_definition(json.loads(blocks[0]), create_registry())
    engine = ProcessEngine()
    try:
        verdict = engine.repository.deploy(definition)
        assert not verdict.breaking
    finally:
        engine.close()


@pytest.mark.parametrize("path", _INDEXED, ids=lambda p: p.name)
def test_relative_links_and_anchors_resolve(path: Path) -> None:
    body = _FENCE.sub("", _text(path))
    anchors = {_slug(heading) for heading in _HEADING.findall(body)}
    broken: list[str] = []
    for target in _LINK.findall(body):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        file_part, _, anchor = target.partition("#")
        missing_file = bool(file_part) and not (path.parent / file_part).exists()
        missing_anchor = not file_part and anchor not in anchors
        if missing_file or missing_anchor:
            broken.append(target)
    assert not broken, f"{path.name} 有失效链接/锚点：{broken}"


def test_readmes_mirror_each_other() -> None:
    """英文版与中文版章节逐一对应（数量对齐 + 互为语言切换入口）。"""
    texts = [_text(path) for path in _READMES]
    # 先剥掉代码块——否则 Python/bash 注释行会被当成标题
    en, zh = (_HEADING.findall(_FENCE.sub("", text)) for text in texts)
    assert len(en) == len(zh), "两份 README 标题数不一致"
    assert "README.zh-CN.md" in texts[0] and "README.md" in texts[1], "语言切换链接缺失"
