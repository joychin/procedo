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
import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from procedo.api import (
    EngineConfig,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition,
)
from procedo.cli.app import app
from procedo.contrib import cel_vocabulary
from procedo.definitions.validator import IssueLevel, validate_definition

_REPO = Path(__file__).resolve().parent.parent
_SKILL = _REPO / "skills" / "approval-workflow" / "SKILL.md"
_REF = _SKILL.parent / "references" / "engine-mechanics.md"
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
        "designer/README.md",
        "对话预览",
        "DefinitionManagerShell",
        "examples/web/agent_session.py",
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

    # framework 化（2027-01-02）定位守卫：图形预览是协助确认的通道，不是验收通道；
    # 旧「三模式/单向字段流/自动对账」口径已废止，回流即打回
    for rule_needle in (
        "读回后必须重跑挂 org 校验与 `run_scenario`",
        "已经在办的老单子照旧办完，新提的单走新流程",
        "过期不盲盖手改",
    ):
        assert rule_needle in text, f"designer 图形预览操作规则缺失：{rule_needle}"
    for stale2 in ("三模式设计器", "单向字段流", "打开流程时自动对账"):
        assert stale2 not in text, f"designer 旧定位口径回流了：{stale2}"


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


def test_skill_ships_engine_mechanics_reference() -> None:
    """SKILL 随目录自带引擎机制速查卡（拷进宿主/技能目录后不依赖 vendor 也能读），且互链一致。

    来源：2027-01-02 评估「agent 能否靠 SKILL 把需求翻成流程定义」——原 SKILL 只给字段名+手册链接，
    既漏指 `02-concepts.md`，手册又不在 wheel 里且 vendor 指引要求看完即删。
    """
    text = _text()
    assert _REF.is_file(), "缺少随技能分发的 references/engine-mechanics.md"
    for needle in (
        "references/engine-mechanics.md",
        "docs/manual/02-concepts.md",
        "advance_policy",
        "disapprove_exit",
        "收尾再删",
    ):
        assert needle in text, needle

    ref_text = _REF.read_text(encoding="utf-8")
    assert len(ref_text.splitlines()) <= 320
    assert "seq 所有权在宿主会话" in ref_text, "速查卡缺少对话协同 seq 所有权与防覆盖段"
    for span in re.findall(r"`([^`\n]+)`", ref_text):
        if "*" in span or "<" in span or ">" in span:
            continue
        if span.startswith(("examples/", "docs/")):
            assert (_REPO / span.rstrip("/")).exists(), f"速查卡指向不存在的路径：{span}"


def test_reference_examples_validate_and_route() -> None:
    """速查卡内嵌 JSON：设计期零 ERROR、无意外 WARNING，且分流/会签/并行行为与文中承诺一致。"""
    text = _REF.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text, flags=re.S)
    assert len(blocks) == 2, f"速查卡应保留 2 份完整 JSON 示例，实得 {len(blocks)}"

    org = StaticOrgDirectory.from_yaml(str(_REPO / "examples" / "org.yaml"))
    registry = create_registry()
    engine = ProcessEngine(EngineConfig(org=org, expression_functions=cel_vocabulary(org)))
    try:
        defs = []
        for block in blocks:
            definition = load_definition(json.loads(block), registry)
            issues = validate_definition(
                definition,
                registry,
                org_configured=True,
                expression_functions=cel_vocabulary(org),
            )
            assert [i for i in issues if i.level == IssueLevel.ERROR] == []
            # 只放行一票否决 >=1 的已知提醒 exit.bare_threshold，其余 WARNING（含未知函数）都判失败
            unexpected = [i for i in issues if i.rule != "exit.bare_threshold"]
            assert unexpected == [], f"{definition.code} 出现未预期 WARNING：{unexpected}"
            engine.repository.deploy(definition)
            defs.append(definition)

        # 示例一：大额进会签，一同意一反对退回 apply 重开新待办；小额走 finance 候选池
        high = engine.runtime.start_process(
            defs[0].code, start_user="u_zhang", variables={"amount": 12000}
        )
        first_apply = engine.task.list_tasks(instance_id=high, assignee="u_zhang")[0]
        engine.task.complete(first_apply.id, actor="u_zhang")
        directors = engine.task.list_tasks(instance_id=high)
        assert {t.assignee for t in directors} == {"u_dir_a", "u_dir_b"}
        engine.task.complete(directors[0].id, actor=directors[0].assignee)
        assert len(engine.task.list_tasks(instance_id=high)) == 1, "一票同意后不应直接通过"
        engine.task.reject(
            engine.task.list_tasks(instance_id=high)[0].id, actor="u_dir_b", comment="不同意"
        )
        redo = engine.task.list_tasks(instance_id=high)
        assert len(redo) == 1 and redo[0].activity_code == "apply" and redo[0].id != first_apply.id
        assert engine.runtime.get_instance(high).state == "running"

        low = engine.runtime.start_process(
            defs[0].code, start_user="u_zhang", variables={"amount": 8000}
        )
        engine.task.complete(engine.task.list_tasks(instance_id=low)[0].id, actor="u_zhang")
        low_tasks = engine.task.list_tasks(instance_id=low)
        assert len(low_tasks) == 1 and low_tasks[0].activity_code == "finance"

        # 示例二：只办完一条并行臂时另一条待办不取消、实例不提前完成
        par = engine.runtime.start_process(defs[1].code, start_user="u_zhang")
        engine.task.complete(engine.task.list_tasks(instance_id=par)[0].id, actor="u_zhang")
        arms = engine.task.list_tasks(instance_id=par)
        assert {t.activity_code for t in arms} == {"safety", "device"}
        engine.task.complete(arms[0].id, actor=arms[0].assignee)
        remaining = engine.task.list_tasks(instance_id=par)
        assert len(remaining) == 1 and remaining[0].activity_code == arms[1].activity_code
        assert engine.runtime.get_instance(par).state == "running"
        engine.task.complete(remaining[0].id, actor=remaining[0].assignee)
        assert engine.runtime.get_instance(par).state == "completed"
    finally:
        engine.close()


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
