"""Skill 引导面守卫：skills/approval-workflow/SKILL.md 是给 coding agent 的「接入操作手册」，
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
_SKILL = _REPO / "skills" / "approval-workflow" / "SKILL.md"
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
    assert "name: approval-workflow" in front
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


def test_skill_org_rules_before_formal_flow() -> None:
    """找人规则先对齐再写正式定义；写死人名只许出现在假人演示模式。

    来源：2027-01-02 ZCode 接入 superQE_Bonding「异常闭环」走查反馈——旧版把「登录」当组织、
    鼓励「先写死人名跑通」，导致 agent 未确认组织规则就抛问卷。
    """
    text = _text()
    for needle in (
        "先定找人规则",
        "没跟用户确认「每一步按什么组织规则找人」，不写正式流程定义",
        "假人演示模式",
        "流程文档（有先读）",
        "有登录态和用户表不等于组织架构可用",
    ):
        assert needle in text, needle
    for stale in (
        "没有登录就先写死几个名字跑通",
        "先只写死人名",
        "org 与 expression_functions 两行可以不要",
        "先写死人名。配一条场景",
    ):
        assert stale not in text, f"默认写死人名/跳过组织的旧指引回流了：{stale}"


def test_skill_plain_language_and_question_budget() -> None:
    """对用户禁术语、每轮最多 2 问、首轮不强迫讲接管，且给正反对照示例。

    来源：同 2027-01-02 走查——SKILL 一面说收起 instance_id，一面要求第一次对话就讲
    「接管 + instance_id」，agent 原样复述给用户并一次抛 3～6 个问题。
    """
    text = _text()
    for needle in (
        "对人说话的规矩",
        "禁词与替换说法",
        "每轮最多问 2 个问题",
        "「老单子怎么办」不在第一次对话讲",
        "已经在办的老单子照旧走完，新提的单走新流程",
        "错误示范",
        "正确示范",
    ):
        assert needle in text, needle

    opening = text.split("## 开场", 1)[1].split("## 对齐流程", 1)[0]
    for jargon in ("instance_id", "ORM", "JWT", "RBAC"):
        assert jargon not in opening, f"开场指引不应示范技术词 {jargon}，agent 会复述给用户"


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
