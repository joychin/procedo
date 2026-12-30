"""conformance 套件测试（批 2）：world 覆盖、参考实现全绿、waiver/hidden 口径、BadHost 变异自检。

回归来源：docs/product/surrounding-delivery-design.md §4 批 2（2026-12-30）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from examples.todo_center.todo_center import create_app
from procedo.api import (
    KNOWN_TASK_ACTIONS,
    EngineConfig,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition_file,
)
from procedo.contrib import cel_vocabulary
from procedo.contrib.conformance import (
    ConformanceConfig,
    load_config,
    run_conformance,
    verify_world_coverage,
)
from procedo.contrib.conformance.badhost import (
    EXPECTED_KILL,
    run_badhost_selftest,
)
from procedo.contrib.conformance.badhost import (
    testclient_transport as _transport,
)
from procedo.contrib.conformance.coverage import PACKAGED_WORLD_DIR

REPO = Path(__file__).resolve().parents[1]
ROUTES = {
    "todos": ["GET", "/api/todos"],
    "act": ["POST", "/api/todos/{task_id}/{action}"],
    "evidence": ["GET", "/api/evidence/{instance_id}"],
    "done": ["GET", "/api/done"],
    "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
    "page": ["GET", "/"],
}


def _config(db_file: str, **overrides):
    raw = {
        "app": {
            "base_url": "http://testserver",
            "auth": {"type": "query", "name": "as"},
            "routes": dict(ROUTES),
        },
        "engine": {"mode": "db", "db_file": db_file},
        "world": {"start": "engine"},
        "allow_withdraw": True,
        "waivers": {
            "card.callback_safety": (
                "参考实现 todo_center 未挂飞书卡片适配器（另在 tests/test_feishu_card.py 实测）"
            )
        },
    }
    raw.update(overrides)
    return ConformanceConfig.model_validate(raw)


@pytest.fixture()
def world_engine():
    org = StaticOrgDirectory.from_yaml(PACKAGED_WORLD_DIR / "org.yaml")
    engine = ProcessEngine(
        EngineConfig(db_file=":memory:", org=org, expression_functions=cel_vocabulary(org))
    )
    for path in sorted((PACKAGED_WORLD_DIR / "flows").glob("*.json")):
        engine.repository.deploy(load_definition_file(path, create_registry()))
    yield engine
    engine.close()


def test_world_coverage_ten_actions_two_frozen_and_cleanup(world_engine) -> None:
    result = verify_world_coverage(world_engine)
    assert set(result["actions"]) == set(KNOWN_TASK_ACTIONS)
    assert result["actions"] == dict.fromkeys(KNOWN_TASK_ACTIONS, True)
    assert result["frozen"] == {"paused": True, "suspended": True}
    assert result["missing"] == []
    # 覆盖守卫自清理，不留运行态待办
    assert world_engine.task.list_tasks() == []


def test_world_repo_mirror_byte_identical() -> None:
    mirror = REPO / "conformance"
    assert (mirror / "org.yaml").read_bytes() == (PACKAGED_WORLD_DIR / "org.yaml").read_bytes()
    packaged_flows = {p.name: p for p in (PACKAGED_WORLD_DIR / "flows").glob("*.json")}
    mirror_flows = {p.name: p for p in (mirror / "flows").glob("*.json")}
    assert set(packaged_flows) == set(mirror_flows)
    for name in packaged_flows:
        assert mirror_flows[name].read_bytes() == packaged_flows[name].read_bytes()


@pytest.mark.parametrize("world_start", ["engine", "host"])
def test_reference_app_passes_full_contract(tmp_path: Path, world_start: str) -> None:
    app = create_app(tmp_path)
    cfg = _config(str(tmp_path / "procedo.db"), world={"start": world_start})
    report = run_conformance(cfg, transport=_transport(TestClient(app)))
    assert report.ok, report.render_text()
    assert report.passed == 13 and len(report.cases) == 14
    assert len(report.waived) == 1
    assert report.failed == [] and report.unwaived_unavailable == []


def test_header_auth_reference_app_passes(tmp_path: Path) -> None:
    """§11 风险项：非 query 鉴权（header X-Actor）跑通同一套件。"""
    app = create_app(tmp_path)
    cfg = _config(
        str(tmp_path / "procedo.db"),
        app={
            "base_url": "http://testserver",
            "auth": {"type": "header", "name": "X-Actor"},
            "routes": dict(ROUTES),
        },
        waivers={"card.callback_safety": "参考实现未挂卡片适配器"},
    )
    report = run_conformance(cfg, transport=_transport(TestClient(app)))
    assert report.ok, report.render_text()


def test_hidden_actions_and_field_map_rename(tmp_path: Path) -> None:
    """显式隐藏 transfer + 自定义字段名映射：C3 按引擎事实减 hidden 比对，报告固定打印。"""
    app = create_app(tmp_path)
    base_tr = _transport(TestClient(app))

    def renamed_tr(method, url, params, headers, json_body):
        rep = base_tr(method, url, params, headers, json_body)
        if isinstance(rep.body, dict) and isinstance(rep.body.get("items"), list):
            for item in rep.body["items"]:
                item["buttons"] = [a for a in item.pop("available_actions", []) if a != "transfer"]
        return rep

    cfg = _config(
        str(tmp_path / "procedo.db"),
        app={
            "base_url": "http://testserver",
            "auth": {"type": "query", "name": "as"},
            "routes": dict(ROUTES),
            "fields": {"actions": "buttons"},
        },
        hidden_actions=["transfer"],
        waivers={"card.callback_safety": "参考实现未挂卡片适配器"},
    )
    report = run_conformance(cfg, transport=renamed_tr)
    assert report.ok, report.render_text()
    assert "['transfer']" in report.render_text()


def test_unavailable_requires_explicit_waiver(tmp_path: Path) -> None:
    """拍板①：unavailable 默认算失败；显式 waiver 给非空理由后计 waived（仍标注未覆盖）。"""
    app = create_app(tmp_path, allow_withdraw=False)
    routes = {k: v for k, v in ROUTES.items() if k != "withdraw"}
    app_cfg = {
        "base_url": "http://testserver",
        "auth": {"type": "query", "name": "as"},
        "routes": routes,
    }
    cfg = _config(str(tmp_path / "procedo.db"), app=app_cfg, allow_withdraw=False)
    report = run_conformance(cfg, transport=_transport(TestClient(app)))
    assert not report.ok
    unavail_ids = {c.id for c in report.unwaived_unavailable}
    assert unavail_ids == {"withdraw.own_only_and_one_vote"}
    assert "未豁免 unavailable 1" in report.render_text()

    cfg_waived = _config(
        str(tmp_path / "procedo.db"),
        app=app_cfg,
        allow_withdraw=False,
        waivers={
            "withdraw.own_only_and_one_vote": "部署时显式关闭了撤回功能",
            "card.callback_safety": "参考实现未挂卡片适配器",
        },
    )
    rep2 = run_conformance(cfg_waived, transport=_transport(TestClient(app)))
    assert rep2.ok
    waived_case = rep2.result_for("withdraw.own_only_and_one_vote")
    assert waived_case.status == "skip" and waived_case.skip_reason == "waived"
    assert "未豁免 unavailable 0" in rep2.render_text()


def test_config_validation_and_relative_resolution(tmp_path: Path) -> None:
    from pydantic import ValidationError

    with pytest.raises((ValidationError, ProcedoError)) as exc_info:
        ConformanceConfig.model_validate({"hidden_actions": ["fly_to_moon"]})
    assert exc_info.value is not None
    with pytest.raises((ValidationError, ProcedoError)):
        ConformanceConfig.model_validate({"waivers": {"todo.filter_by_user": "   "}})

    (tmp_path / "w" / "flows").mkdir(parents=True)
    cfg_file = tmp_path / "procedo-conformance.json"
    cfg_file.write_text(
        json.dumps(
            {
                "app": {"base_url": "http://x"},
                "engine": {"mode": "db", "db_file": "data/test.db"},
                "world": {"dir": "w"},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(cfg_file)
    assert loaded.oracle.db_file == str(tmp_path / "data" / "test.db")
    assert loaded.world.dir == str(tmp_path / "w")


def test_badhost_mutation_selftest() -> None:
    result = run_badhost_selftest()
    assert result["baseline_ok"], result
    assert result["ok"], result["mismatches"]
    assert set(result["kills"]) == {
        "no_user_filter",
        "trust_body_actor",
        "no_403",
        "no_reject_reason",
        "hardcoded_actions",
        "everything_500",
        "pool_includes_claimed",
        "no_evidence",
        "card_no_authz",
    }
    # 7 个开关严格精确命中 1 条判例（非空且 == EXPECTED_KILL）
    for switch, expected in EXPECTED_KILL.items():
        got = set(result["kills"][switch])
        assert got == expected and got


def test_c13_unavailable_without_waiver_fails_and_bad_card_host_caught(tmp_path: Path) -> None:
    """C13 未配置 card 路由时未豁免 → report.ok=False；C13 在配了 card 的宿主上真跑绿。"""
    from procedo.contrib.conformance.badhost import run_one_badhost

    app = create_app(tmp_path)
    routes = dict(ROUTES)
    cfg = ConformanceConfig.model_validate(
        {
            "app": {
                "base_url": "http://testserver",
                "auth": {"type": "query", "name": "as"},
                "routes": routes,
            },
            "engine": {"mode": "db", "db_file": str(tmp_path / "procedo.db")},
            "world": {"start": "engine"},
        }
    )
    report = run_conformance(cfg, transport=_transport(TestClient(app)))
    assert not report.ok
    assert {c.id for c in report.unwaived_unavailable} == {"card.callback_safety"}

    # BadHost 自带正确 card 实现：clean 基线 14 条全 pass；card_no_authz 精确打红 C13
    clean = run_one_badhost(None)
    assert clean.ok and clean.passed == 14 and len(clean.cases) == 14, clean.render_text()
    bad_card = run_one_badhost("card_no_authz")
    assert [r.id for r in bad_card.failed] == ["card.callback_safety"], bad_card.render_text()
