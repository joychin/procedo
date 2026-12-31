"""回归 batch-review-2026-12-31 F-P2-01：C9/C12 假绿漏洞收紧（假宿主行为探针实测）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from procedo.contrib.conformance.badhost import create_badhost
from procedo.contrib.conformance.badhost import testclient_transport as _tc_transport
from procedo.contrib.conformance.cases_audit import (
    c9_evidence_three_faces,
    c12_withdraw_contract,
)
from procedo.contrib.conformance.cases_base import CaseContext, CaseFail
from procedo.contrib.conformance.config import ConformanceConfig
from procedo.contrib.conformance.coverage import resolve_world_dir
from procedo.contrib.conformance.oracle import build_oracle
from procedo.contrib.conformance.transport import HostClient, Reply


class _CtxProxy:
    """委托真实 CaseContext，仅覆盖指定方法模拟宿主的坏行为。"""

    def __init__(self, base: CaseContext, **overrides: Any) -> None:
        object.__setattr__(self, "_base", base)
        object.__setattr__(self, "_overrides", overrides)

    def __getattr__(self, name: str) -> Any:
        ov = object.__getattribute__(self, "_overrides")
        if name in ov:
            return ov[name]
        return getattr(object.__getattribute__(self, "_base"), name)


def _real_ctx(tmp_path: Path) -> tuple[CaseContext, ConformanceConfig]:
    db_file = str(tmp_path / "audit.db")
    app = create_badhost(db_file, "clean")
    transport = _tc_transport(TestClient(app))
    cfg = ConformanceConfig.model_validate(
        {
            "app": {
                "base_url": "http://testserver",
                "auth": {"type": "query", "name": "as"},
                "routes": {
                    "todos": ["GET", "/api/todos"],
                    "act": ["POST", "/api/todos/{task_id}/{action}"],
                    "evidence": ["GET", "/api/evidence/{instance_id}"],
                    "done": ["GET", "/api/done"],
                    "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
                    "page": ["GET", "/"],
                },
            },
            "engine": {"mode": "db", "db_file": db_file},
            "world": {"start": "engine"},
            "allow_withdraw": True,
        }
    )
    world_dir = resolve_world_dir(cfg.world.dir)
    oracle = build_oracle(cfg, world_dir, transport)
    oracle.deploy_world(world_dir)
    return (
        CaseContext(
            config=cfg,
            client=HostClient(cfg.app, transport),
            oracle=oracle,
            world_dir=world_dir,
        ),
        cfg,
    )


def test_c9_catches_inflated_event_count(tmp_path: Path) -> None:
    base, _ = _real_ctx(tmp_path)
    msg = c9_evidence_three_faces(base)
    assert "条数一致（已办另核首条 outcome）" in msg

    # 构造宿主 evidence 里 events 虚报为 99 条（旧判例用 < 会误判 PASS）
    real_call = base.client.call

    class _InflatedClient:
        def call(self, route: str, *args: Any, **kwargs: Any) -> Reply:
            rep = real_call(route, *args, **kwargs)
            if route == "evidence" and isinstance(rep.body, dict):
                body = dict(rep.body)
                evs = list(body.get("events") or [])
                body["events"] = evs + [{"type": "forged_event"}] * max(50, len(evs) + 1)
                return Reply(status=rep.status, body=body, text=str(body))
            return rep

    proxy = _CtxProxy(base, client=_InflatedClient())
    with pytest.raises(CaseFail, match="events 条数不一致"):
        c9_evidence_three_faces(proxy)  # type: ignore[arg-type]


def test_c12_rejects_missing_source_rebuild_even_when_other_tasks_exist(tmp_path: Path) -> None:
    base, _ = _real_ctx(tmp_path)
    state: dict[str, Any] = {"activity": "", "iid": ""}
    real_start = base.start_main
    real_tasks = base.oracle_tasks

    def _start(*args: Any, **kwargs: Any) -> Any:
        s = real_start(*args, **kwargs)
        if not state["iid"]:
            state["iid"] = s.instance_id
            state["activity"] = s.activity
        return s

    def _tasks(iid: str) -> list[dict[str, Any]]:
        items = real_tasks(iid)
        if iid == state["iid"] and state["activity"]:
            # 抹掉源节点重建项并保留换过 id 的其他节点任务（报告 F-P2-01 触发场景①）
            others = [t for t in items if str(t.get("activity_code")) != state["activity"]]
            if not others:
                others = [
                    {
                        "id": "other_node_task_new_id",
                        "activity_code": "other_node",
                        "assignee": state["activity"],
                    }
                ]
            return others
        return items

    proxy = _CtxProxy(base, start_main=_start, oracle_tasks=_tasks)
    with pytest.raises(CaseFail, match="源节点未按原 activity 与本人重建待办"):
        c12_withdraw_contract(proxy)  # type: ignore[arg-type]


def test_c12_rejects_broken_reject_endpoint_instead_of_skipping(tmp_path: Path) -> None:
    base, _ = _real_ctx(tmp_path)
    real_act = base.act

    def _act(task_id: str, action: str, *args: Any, **kwargs: Any) -> Reply:
        if action == "reject":
            return Reply(status=500, body={"error": "reject broken"}, text="reject broken")
        return real_act(task_id, action, *args, **kwargs)

    proxy = _CtxProxy(base, act=_act)
    with pytest.raises(CaseFail, match="前置 reject 失败"):
        c12_withdraw_contract(proxy)  # type: ignore[arg-type]


def test_c12_rejects_when_terminal_never_reaches_completed(tmp_path: Path) -> None:
    base, _ = _real_ctx(tmp_path)
    counter = {"n": 0, "term_iid": ""}
    real_start = base.start_main
    base_oracle = base.oracle

    def _start(*args: Any, **kwargs: Any) -> Any:
        s = real_start(*args, **kwargs)
        counter["n"] += 1
        if counter["n"] == 4:  # A=1, B=2, C=3, D=4
            counter["term_iid"] = s.instance_id
        return s

    class _StuckOracle:
        def instance_state(self, iid: str) -> str:
            if iid == counter["term_iid"]:
                return "running"
            return base_oracle.instance_state(iid)

        def __getattr__(self, name: str) -> Any:
            return getattr(base_oracle, name)

    proxy = _CtxProxy(base, start_main=_start, oracle=_StuckOracle())
    with pytest.raises(CaseFail, match="未推进到 completed"):
        c12_withdraw_contract(proxy)  # type: ignore[arg-type]
