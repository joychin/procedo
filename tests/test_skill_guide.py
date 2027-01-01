"""Skill 引导面守卫：skills/procedo-integration/SKILL.md 是给 coding agent 的「接入操作手册」，
不是参考手册。这里钉四件事：

1. 它保持精简——不把流程定义 JSON 与字段表塞回来（定义骨架放 examples/，技术细节放 docs/manual/）；
2. 它指到的每个仓库路径、每条 CLI 命令、每章手册都真实存在（指针不悬空）；
3. 它内嵌的 Python 片段语法合法；
4. 周边资产章节依赖的手册与发布说明仍然在位（原 test_skill_recipes 的尾部守卫，原样保留）。

来源：2027-01-01 Skill 瘦身批。旧「Skill 配方逐条实跑」守卫随示例迁出——分支无兜底、
会签分裂票、on_error 回滚、多实例 items 等引擎行为本身已由 tests/semantics 覆盖。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from procedo.cli.app import app

_REPO = Path(__file__).resolve().parent.parent
_SKILL = _REPO / "skills" / "procedo-integration" / "SKILL.md"
_MAX_LINES = 240  # 参考内容回流的警报线


def _text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def test_skill_stays_a_playbook() -> None:
    """Skill 是操作手册：行数受限、不内嵌流程定义（定义骨架在 examples/）。"""
    text = _text()
    lines = text.splitlines()
    assert len(lines) <= _MAX_LINES, f"SKILL.md 涨到 {len(lines)} 行，参考内容回流了？"
    assert "```json" not in text, "流程定义 JSON 应放 examples/，skill 只给指针"

    headings = (
        "先读代码",
        "对齐流程",
        "已有应用",
        "从零新建",
        "资产地图",
        "能力菜单",
        "红线",
        "验收",
        "去哪",
    )
    for heading in headings:
        assert heading in text, f"skill 少了关键一节：{heading}"


def test_skill_frontmatter_names_skill_and_triggers() -> None:
    text = _text()
    assert text.startswith("---\n")
    front = text.split("---", 2)[1]
    assert "name: procedo-integration" in front
    assert "description:" in front and "审批" in front and "procedo" in front


def test_skill_referenced_paths_exist() -> None:
    """skill 里反引号标出的仓库路径逐个真实存在。"""
    spans = re.findall(r"`([^`\n]+)`", _text())
    checked = 0
    for span in spans:
        if "*" in span or "<" in span or ">" in span:
            continue
        prefixes = ("examples/", "docs/", "scaffold/", "designer/", "conformance/", "skills/")
        if not span.startswith(prefixes):
            continue
        path = _REPO / span.rstrip("/")
        assert path.exists(), f"SKILL.md 指向不存在的路径：{span}"
        checked += 1
    assert checked >= 15, f"只核对了 {checked} 条路径，指针解析可能坏了"


def test_skill_commands_all_exist() -> None:
    """skill 里写到的每条 `procedo <子命令>` 都能 --help（防写臆想命令）。"""
    text = _text()
    pairs = re.findall(r"procedo ([a-z][a-z0-9-]*)(?: ([a-z][a-z0-9-]*))?", text)
    runner = CliRunner()
    seen: set[tuple[str, ...]] = set()
    for first, second in pairs:
        argv: list[str] = [first]
        if second:
            argv.append(second)
        key = tuple(argv)
        if key in seen:
            continue
        seen.add(key)
        res = runner.invoke(app, [*argv, "--help"])
        assert res.exit_code == 0, f"SKILL.md 提到的命令不存在：procedo {' '.join(argv)}"
    assert len(seen) >= 5, f"识别到的命令太少：{seen}"


def test_skill_manual_pointers_are_real_chapters() -> None:
    """能力菜单与「要查细节」里的手册章节号都有对应文件。"""
    chapters = sorted(set(re.findall(r"docs/manual/(\d{2}-[a-z-]+\.md)", _text())))
    assert len(chapters) >= 9, chapters
    for name in chapters:
        assert (_REPO / "docs" / "manual" / name).is_file(), name


def test_skill_python_snippets_parse() -> None:
    blocks = re.findall(r"```python\n(.*?)```", _text(), flags=re.S)
    assert len(blocks) >= 2
    for block in blocks:
        ast.parse(block)


@pytest.mark.parametrize(
    "needle",
    [
        "examples/01_simple_approval.json",
        "examples/todo_center/",
        "procedo.contrib.hostkit",
        "procedo.contrib.cel_vocabulary",
        "procedo.contrib.callers",
        "procedo.contrib.conformance",
        "procedo scaffold new",
        "procedo assets fetch",
        "available_actions",
        "docs/manual/",
    ],
)
def test_skill_points_at_the_asset_map(needle: str) -> None:
    """资产地图的关键指针不能被删没了（agent 靠它们拿现成资产而不是从零写）。"""
    assert needle in _text(), needle


def test_skill_keeps_setup_pitfalls() -> None:
    """装包与取资产的三个坑不许在精简中丢失（来源：2027-01-01 技能改造之旅对打）。"""
    text = _text()
    for needle in ("pip show", "norecursedirs", "rm -rf vendor"):
        assert needle in text, needle


def test_surrounding_manual_and_release_notes_exist() -> None:
    """手册第 13 章、根目录 CHANGELOG 与产品地图状态行同步收口。"""
    root = _REPO
    manual = root / "docs/manual/13-surrounding-assets.md"
    changelog = root / "CHANGELOG.md"
    assert manual.is_file() and changelog.is_file()

    mt = manual.read_text(encoding="utf-8")
    for cid in (
        "todo.filter_by_user",
        "withdraw.own_only_and_one_vote",
        "surface.same_source",
    ):
        assert cid in mt
    assert "procedo[conformance]" in mt and "oracle" in mt

    ct = changelog.read_text(encoding="utf-8")
    for pkg in (
        "procedo.contrib.hostkit",
        "procedo.contrib.conformance",
        "procedo.contrib.scaffold",
    ):
        assert pkg in ct
    assert "procedo[conformance]" in ct

    pr = (root / "docs/product/README.md").read_text(encoding="utf-8")
    assert "批 1–3、5 全部实施完成" in pr
