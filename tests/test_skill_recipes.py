"""Skill「从需求到流程」配方守卫：skills/procedo-integration/SKILL.md 里的示例定义、
场景脚本与「常见错法」的后果逐条实跑钉死。

来源：2026-12-29 给 Skill 补「从需求生成流程」一节时立。Skill 开篇承诺「每条配方都经实跑
验证」，此前只靠人工探针；这里把能对照引擎的事实变成测试：Skill 内全部 json 块合法、
示例定义零告警可发布、Skill 内场景脚本全绿、其余四条路径（小额 / 大额 / 会签驳回 / 超时
改派）全绿且五路合起来覆盖全部节点与连线、文档写的命令行用法可用、三条错法的后果如实。
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from procedo.api import ProcessEngine, create_registry, load_definition, validate_definition
from procedo.cli.app import app
from procedo.engine.scenario import run_scenario
from procedo.errors import ProcedoError

_SKILL = Path(__file__).resolve().parent.parent / "skills" / "procedo-integration" / "SKILL.md"
_CODE = "purchase_request"

_OTHER_PATHS: dict[str, dict[str, Any]] = {
    "small": {
        "name": "小额直通",
        "start_user": "u_zhang",
        "variables": {"amount": 20000},
        "steps": [
            {"node": "submit", "by": "u_zhang", "action": "complete"},
            {"node": "manager", "by": "u_manager", "action": "complete"},
        ],
        "assertions": [
            {"type": "final_state", "equals": "completed"},
            {"type": "route", "node": "route", "selected": "route->notify"},
            {"type": "visited", "not_contains": ["sign"]},
        ],
    },
    "big": {
        "name": "大额会签",
        "start_user": "u_zhang",
        "variables": {"amount": 80000},
        "steps": [
            {"node": "submit", "by": "u_zhang", "action": "complete"},
            {"node": "manager", "by": "u_manager", "action": "complete"},
            {"node": "sign", "by": "u_director", "action": "complete"},
            {"node": "sign", "by": "u_finance", "action": "complete"},
        ],
        "assertions": [
            {"type": "final_state", "equals": "completed"},
            {"type": "route", "node": "route", "selected": "route->sign"},
            {"type": "task", "node": "sign", "outcome": "agree", "count": 2},
        ],
    },
    "sign_reject": {
        "name": "会签一人驳回",
        "start_user": "u_zhang",
        "variables": {"amount": 80000},
        "steps": [
            {"node": "submit", "by": "u_zhang", "action": "complete"},
            {"node": "manager", "by": "u_manager", "action": "complete"},
            {"node": "sign", "by": "u_director", "action": "reject", "comment": "单价偏高"},
        ],
        "assertions": [
            {"type": "pending", "node": "submit"},
            {"type": "task", "node": "sign", "outcome": "reject", "count": 1},
        ],
    },
    "timeout": {
        "name": "超时改派",
        "start_user": "u_zhang",
        "variables": {"amount": 20000},
        "steps": [
            {"node": "submit", "by": "u_zhang", "action": "complete"},
            {"clock": {"advance_minutes": 7200}},
            {"node": "manager", "by": "u_director", "action": "complete"},
        ],
        "assertions": [
            {"type": "final_state", "equals": "completed"},
            {
                "type": "task",
                "node": "manager",
                "outcome": "transfer",
                "by": "system:timeout",
                "count": 1,
            },
            {"type": "task", "node": "manager", "outcome": "agree", "by": "u_director", "count": 1},
        ],
    },
}


def _json_blocks() -> list[dict[str, Any]]:
    text = _SKILL.read_text(encoding="utf-8")
    return [json.loads(raw) for raw in re.findall(r"```json\n(.*?)```", text, flags=re.S)]


def _definition() -> dict[str, Any]:
    (spec,) = [block for block in _json_blocks() if block.get("code") == _CODE]
    return spec


def _scenario_in_skill() -> dict[str, Any]:
    (scenario,) = [block for block in _json_blocks() if "steps" in block]
    return scenario


def _issues(spec: dict[str, Any]) -> list[Any]:
    return validate_definition(load_definition(spec, create_registry()), create_registry())


def _rules(spec: dict[str, Any], level: str) -> list[str]:
    return [issue.rule for issue in _issues(spec) if issue.level.value == level]


def _act(engine: ProcessEngine, instance_id: str, node: str, actor: str) -> None:
    """按节点＋办理人定位待办并办结（会签节点同时有多人的待办，必须按人定位）。"""
    (task,) = [
        t
        for t in engine.task.list_tasks(instance_id=instance_id)
        if t.activity_code == node and t.assignee == actor
    ]
    engine.task.complete(task.id, actor=actor)


@pytest.fixture
def engine():
    engine = ProcessEngine()
    yield engine
    engine.close()


def test_every_json_block_in_skill_is_valid_json() -> None:
    assert len(_json_blocks()) >= 3


def test_skill_example_is_publishable_with_zero_warnings() -> None:
    assert _issues(_definition()) == [], [
        (issue.level.value, issue.rule, issue.message) for issue in _issues(_definition())
    ]


def test_every_flow_example_in_skill_is_publishable_with_zero_warnings() -> None:
    """Skill 里每份完整流程示例（带 nodes 的 json 块）都要能零告警发布——示例不是装饰。

    来源：2026-12-30 给 Skill 补「赋值节点 + 出错处理」一节时立；示例随批次只增不减，
    只守 purchase_request 一份会让后加的示例绕过验证。唯一豁免 ``expression.function.unknown``：
    示例引用宿主词汇（manager_of 等）而无注册表时静态无法核对，属环境告警不是图纸缺陷。
    """
    flows = [block for block in _json_blocks() if "nodes" in block]
    assert len(flows) >= 2
    for spec in flows:
        issues = [issue for issue in _issues(spec) if issue.rule != "expression.function.unknown"]
        assert issues == [], [
            (spec.get("code"), issue.level.value, issue.rule, issue.message) for issue in issues
        ]


def test_assign_and_on_error_example_runs_as_documented() -> None:
    """Skill「该算的算、该兜底的兜底」示例实跑：通知失败被忽略、半截写入回滚、赋值照算。"""
    (spec,) = [block for block in _json_blocks() if block.get("code") == "notify_then_calc"]
    engine = ProcessEngine()
    try:
        engine.register_handler(
            "notify",
            lambda ctx, params: (
                ctx.variables.update({"half": 1}),
                (_ for _ in ()).throw(TimeoutError("邮件服务不可达")),
            )[1],
        )
        engine.repository.deploy(load_definition(spec, create_registry()))
        instance_id = engine.runtime.start_process(
            "notify_then_calc", start_user="u_zhang", variables={"amount": 21}
        )
        assert engine.runtime.get_instance(instance_id).state == "completed"
        variables = engine.runtime.variables_of(instance_id)
        assert variables["notify_failed"] is True and variables["total"] == 16.8  # 21 * 0.8
        assert "half" not in variables
        assert engine.runtime.list_incidents() == []
    finally:
        engine.close()


def test_items_example_runs_as_documented() -> None:
    """Skill「清单每条都要走一遍」示例实跑：每条资产一个子流程、保管人确认、结果按序收回。"""
    blocks = {block.get("code"): block for block in _json_blocks() if "nodes" in block}
    engine = ProcessEngine()
    try:
        engine.repository.deploy(load_definition(blocks["asset_confirm"], create_registry()))
        engine.repository.deploy(load_definition(blocks["asset_handover"], create_registry()))
        assets = [{"code": "laptop", "keeper": "u_k1"}, {"code": "badge", "keeper": "u_k2"}]
        instance_id = engine.runtime.start_process(
            "asset_handover", start_user="u_leaver", variables={"assets": assets}
        )
        ready = engine.task.list_tasks(state="ready")
        assert sorted(t.assignee for t in ready) == ["u_k1", "u_k2"]
        for keeper in ("u_k1", "u_k2"):
            (task,) = [t for t in ready if t.assignee == keeper]
            engine.task.complete(task.id, actor=keeper)
        assert engine.runtime.get_instance(instance_id).state == "completed"
        assert engine.runtime.variables_of(instance_id)["receipts"] == ["laptop", "badge"]
    finally:
        engine.close()


def test_scenario_written_in_skill_is_green(engine: ProcessEngine) -> None:
    engine.repository.deploy(load_definition(_definition(), create_registry()))
    report = run_scenario(engine, _CODE, _scenario_in_skill())
    assert report.ok and not report.stopped, (report.failed, report.notes)
    assert report.final_state == "completed"


def test_documented_cli_command_is_green(tmp_path: Path) -> None:
    dpath = tmp_path / "purchase_request.json"
    dpath.write_text(json.dumps(_definition(), ensure_ascii=False), encoding="utf-8")
    spath = tmp_path / "resubmit.json"
    spath.write_text(json.dumps(_scenario_in_skill(), ensure_ascii=False), encoding="utf-8")
    result = CliRunner().invoke(
        app,
        [
            "scenario",
            "run",
            str(dpath),
            str(spath),
            "--db",
            str(tmp_path / "db.sqlite"),
            "--deploy",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "全绿" in result.output
    # Skill 写明 -v 先打印逐步执行表
    verbose = CliRunner().invoke(
        app,
        [
            "scenario",
            "run",
            str(dpath),
            str(spath),
            "--db",
            str(tmp_path / "db.sqlite"),
            "--deploy",
            "-v",
        ],
    )
    assert verbose.exit_code == 0, verbose.output
    assert "逐步执行" in verbose.output


def test_documented_validate_exit_codes(tmp_path: Path) -> None:
    """Skill 写明：validate 零警告零错误退出码 0；有任何警告（不只错误）退出码 1 并列表。"""
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps(_definition(), ensure_ascii=False), encoding="utf-8")
    passed = CliRunner().invoke(app, ["validate", str(clean)])
    assert passed.exit_code == 0, passed.output

    spec = copy.deepcopy(_definition())
    sign = next(node for node in spec["nodes"] if node["code"] == "sign")
    sign["multi_instance"]["disapprove_exit"] = "task.disapprove_count > 0"
    warned = tmp_path / "warned.json"
    warned.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    result = CliRunner().invoke(app, ["validate", str(warned)])
    assert result.exit_code == 1, result.output
    assert "warning" in result.output and "exit.bare_threshold" in result.output


def test_scenario_may_end_in_non_terminal_state(engine: ProcessEngine) -> None:
    """Skill 写明：脚本走完时实例没到终态也算通过——会签一人驳回这条路停在员工的待办上。"""
    engine.repository.deploy(load_definition(_definition(), create_registry()))
    report = run_scenario(engine, _CODE, _OTHER_PATHS["sign_reject"])
    assert report.ok and not report.stopped
    assert report.final_state == "running"


@pytest.mark.parametrize("scenario", list(_OTHER_PATHS.values()), ids=list(_OTHER_PATHS))
def test_other_paths_are_green(engine: ProcessEngine, scenario: dict[str, Any]) -> None:
    engine.repository.deploy(load_definition(_definition(), create_registry()))
    report = run_scenario(engine, _CODE, scenario)
    assert report.ok and not report.stopped, (scenario["name"], report.failed, report.notes)


def test_five_paths_together_cover_every_node_and_flow(engine: ProcessEngine) -> None:
    """Skill 说「至少五份脚本」——五路合起来应走遍全部节点与连线。"""
    spec = _definition()
    engine.repository.deploy(load_definition(spec, create_registry()))
    nodes: set[str] = set()
    edges: set[str] = set()
    for scenario in [_scenario_in_skill(), *_OTHER_PATHS.values()]:
        coverage = run_scenario(engine, _CODE, scenario).coverage
        nodes |= set(coverage["nodes"]["covered"])
        edges |= set(coverage["edges"]["covered"])
    assert nodes == {node["code"] for node in spec["nodes"]}
    assert edges == {f"{flow['source']}->{flow['target']}" for flow in spec["flows"]}


def test_branch_without_default_edge_only_warns_then_suspends(engine: ProcessEngine) -> None:
    """错法一：分流没兜底边——发布期只警告，金额落在条件缝隙的单一办就挂起。"""
    spec = copy.deepcopy(_definition())
    spec["flows"] = [flow for flow in spec["flows"] if not flow.get("is_default")]
    assert _rules(spec, "error") == []
    assert "branch.first_match.all_conditional" in _rules(spec, "warning")

    engine.repository.deploy(load_definition(spec, create_registry()))
    instance_id = engine.runtime.start_process(
        _CODE, start_user="u_zhang", variables={"amount": 20000}
    )
    _act(engine, instance_id, "submit", "u_zhang")
    with pytest.raises(ProcedoError):
        _act(engine, instance_id, "manager", "u_manager")
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    assert engine.runtime.list_incidents(instance_id)
    # 动作表与守卫同判据：实例挂起后待办动作表收敛为空集（照表渲染按钮不再出现必报错项）
    leftover = engine.task.list_tasks(instance_id=instance_id)
    assert leftover and leftover[0].available_actions == []


def test_countersign_without_disapprove_exit_hangs_on_split_vote(engine: ProcessEngine) -> None:
    """错法二：会签只写通过条件——分裂票出口不可达，发布期零提示。"""
    spec = copy.deepcopy(_definition())
    sign = next(node for node in spec["nodes"] if node["code"] == "sign")
    sign["multi_instance"] = {"mode": "parallel"}
    assert _issues(spec) == []

    engine.repository.deploy(load_definition(spec, create_registry()))
    instance_id = engine.runtime.start_process(
        _CODE, start_user="u_zhang", variables={"amount": 80000}
    )
    _act(engine, instance_id, "submit", "u_zhang")
    _act(engine, instance_id, "manager", "u_manager")
    _act(engine, instance_id, "sign", "u_director")
    (finance,) = [
        t
        for t in engine.task.list_tasks(instance_id=instance_id)
        if t.activity_code == "sign" and t.assignee == "u_finance"
    ]
    engine.task.reject(finance.id, actor="u_finance")
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    incidents = engine.runtime.list_incidents(instance_id)
    assert incidents and "出口不可达" in incidents[0]["message"]


def test_any_reject_exit_written_as_ordering_comparison_warns() -> None:
    """错法三：「任一人驳回」写成 > 0 触发裸数字门槛警告；Skill 里的 != 0 不触发。"""
    spec = copy.deepcopy(_definition())
    sign = next(node for node in spec["nodes"] if node["code"] == "sign")
    sign["multi_instance"]["disapprove_exit"] = "task.disapprove_count > 0"
    assert "exit.bare_threshold" in _rules(spec, "warning")
    assert "exit.bare_threshold" not in _rules(_definition(), "warning")


def test_surrounding_assets_section_is_complete_and_cli_real() -> None:
    """SKILL「周边工程怎么取」节覆盖取件命令、5 个 sdist 路径、纪律禁令与跨 IM 清单；
    且节内提到的 CLI 子命令用 CliRunner 实调 --help 全部存在（防写臆想命令）。"""
    text = _SKILL.read_text(encoding="utf-8")
    match = re.search(r"\n## 周边工程怎么取[^\n]*\n(.*?)(?=\n## )", text, flags=re.S)
    assert match is not None
    section = match.group(1)

    for needle in (
        "procedo assets fetch",
        "procedo scaffold new",
        "procedo scaffold check",
        "procedo scaffold apply",
        "procedo conformance run",
        "procedo conformance selftest",
        "procedo[conformance]",
        "--pyargs procedo.contrib.conformance",
        "scaffold.lock.json",
    ):
        assert needle in section, needle

    for rel in (
        "examples/todo_center/",
        "examples/feishu_card/",
        "scaffold/templates/",
        "designer/",
        "conformance/",
    ):
        assert f"`{rel}`" in section, rel
        assert (_SKILL.parents[2] / rel).is_dir(), rel

    assert "版本戳" in section and "拷进" in section and "三条纪律" in section
    assert "--no-binary" in section and "pip install" in section
    for kw in (
        "unavailable",
        "waivers",
        "身份映射",
        "may_act",
        "已处理",
        "3 秒",
        "先回执",
        "30 分钟",
    ):
        assert kw in section, kw

    # 新节不新增带顶层 steps 或 purchase_request 的 json 块（保护上文单元素解构断言）
    for raw in re.findall(r"```json\n(.*?)```", section, flags=re.S):
        block = json.loads(raw)
        assert "steps" not in block and block.get("code") != _CODE

    runner = CliRunner()
    for argv in (
        ["assets", "fetch", "--help"],
        ["scaffold", "new", "--help"],
        ["scaffold", "check", "--help"],
        ["scaffold", "apply", "--help"],
        ["conformance", "run", "--help"],
        ["conformance", "selftest", "--help"],
    ):
        res = runner.invoke(app, argv)
        assert res.exit_code == 0, (argv, res.output)


def test_surrounding_manual_and_release_notes_exist() -> None:
    """手册第 13 章、根目录 CHANGELOG 与产品地图状态行同步收口。"""
    root = _SKILL.parents[2]
    manual = root / "docs/manual/13-surrounding-assets.md"
    changelog = root / "CHANGELOG.md"
    assert manual.is_file() and changelog.is_file()

    mt = manual.read_text(encoding="utf-8")
    for cid in (
        "todo.filter_by_user",
        "withdraw.own_only_and_one_vote",
        "card.callback_safety",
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
    assert "批 1–5 全部实施完成" in pr
