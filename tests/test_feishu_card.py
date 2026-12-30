"""批 4 测试：飞书卡片参考适配器 + 响应式 H5 + C13 契约 + 3 秒预算实测。"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from examples.feishu_card.card_render import TokenBudget, sign_body
from examples.feishu_card.feishu_card import FLOW, create_app
from procedo.api import (
    EngineConfig,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition,
)
from procedo.contrib import cel_vocabulary
from procedo.contrib.conformance import ConformanceConfig, run_conformance

USERS = ("u_zhang", "u_bob", "u_ceo", "u_fin1", "u_fin2")
ID_MAP = {u: f"ou_{u}" for u in USERS}


def _make_app(tmp_path: Path, **kwargs: Any):
    return create_app(tmp_path, **kwargs)


def _conf(cfg_dir: Path, world_start: str = "engine", **app_extra) -> ConformanceConfig:
    raw: dict[str, Any] = {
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
                "card": ["POST", "/api/cards/callback"],
            },
            "card": {"id_map": dict(ID_MAP)},
            **app_extra,
        },
        "engine": {"mode": "db", "db_file": str(cfg_dir / "procedo.db")},
        "world": {"start": world_start},
    }
    return ConformanceConfig.model_validate(raw)


@pytest.mark.parametrize("world_start", ["engine", "host"])
def test_feishu_app_passes_all_14_without_waiver(tmp_path: Path, world_start: str) -> None:
    app = _make_app(
        tmp_path,
        open_id_to_user=dict(ID_MAP),
        allow_unmapped_passthrough=False,  # 强制走绑定表，证明 IM open_id → 引擎 id 映射真实生效
    )
    from procedo.contrib.conformance.badhost import testclient_transport

    cfg = _conf(tmp_path, world_start=world_start)
    rep = run_conformance(cfg, transport=testclient_transport(TestClient(app)))
    assert rep.ok and rep.passed == 14 and rep.waived == [] and rep.failed == [], rep.render_text()


def test_outbox_push_cards_pool_expansion_and_dedupe(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    tc = TestClient(app)
    adapter = app.state.card_adapter

    r = tc.post("/api/claims?as=u_zhang", json={"amount": 8000, "reason": "差旅"})
    assert r.status_code == 200
    cards = adapter.sent_cards
    assert any(c["user"] == "u_bob" and c["open_id"] == "ou_u_bob" for c in cards), cards
    card_bob = next(c for c in cards if c["user"] == "u_bob")
    assert card_bob["card"]["elements"][1]["actions"][0]["value"]["action"] == "complete"

    # 再 pump 多次（模拟 outbox 重投/轮询）：不重复推同一张卡
    count = len(cards)
    adapter.pump()
    adapter.pump()
    assert len(adapter.sent_cards) == count

    # 经理卡片点「同意」→ 8000 进财务池 → 池卡推给 u_fin1 与 u_fin2（认领按钮）
    mgr_task_id = card_bob["task_id"]
    click = {
        "open_id": "ou_u_bob",
        "token": "tok_pool_test",
        "action": {"tag": "button", "value": {"task_id": mgr_task_id, "action": "complete"}},
    }
    resp = tc.post("/api/cards/callback", json=click)
    assert resp.status_code == 200 and resp.json()["x_procedo"]["receipt_kind"] == "ok"
    pool_cards = [
        c
        for c in adapter.sent_cards
        if c["task_id"] != mgr_task_id and c["user"].startswith("u_fin")
    ]
    assert {c["user"] for c in pool_cards} == {"u_fin1", "u_fin2"}
    assert all(
        c["card"]["elements"][1]["actions"][0]["value"]["action"] == "claim" for c in pool_cards
    )


def test_signature_verification_and_challenge(tmp_path: Path) -> None:
    key = "test_encrypt_key_123"
    app = _make_app(tmp_path, encrypt_key=key)
    tc = TestClient(app)
    adapter = app.state.card_adapter
    tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "打车"})
    card = adapter.sent_cards[-1]
    tid = card["task_id"]
    payload = {
        "open_id": "ou_u_bob",
        "action": {"tag": "button", "value": {"task_id": tid, "action": "complete"}},
    }
    raw = json.dumps(payload).encode()

    # 1) 无签名 → 401 且不办事
    r1 = tc.post("/api/cards/callback", content=raw, headers={"Content-Type": "application/json"})
    assert r1.status_code == 401
    assert app.state.engine.task.get_task(tid) is not None

    # 2) 错签名 → 401
    r2 = tc.post(
        "/api/cards/callback",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Lark-Request-Timestamp": "1700000000",
            "X-Lark-Request-Nonce": "n1",
            "X-Lark-Signature": "0" * 64,
        },
    )
    assert r2.status_code == 401

    # 3) 正确签名 → 200 且任务办结
    ts, nonce = "1700000001", "n2"
    r3 = tc.post(
        "/api/cards/callback",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Lark-Request-Timestamp": ts,
            "X-Lark-Request-Nonce": nonce,
            "X-Lark-Signature": sign_body(ts, nonce, key, raw),
        },
    )
    assert r3.status_code == 200 and r3.json()["x_procedo"]["receipt_kind"] == "ok"
    assert app.state.engine.task.get_task(tid) is None

    # 4) URL 验证 challenge 直通
    rc = tc.post("/api/cards/callback", json={"type": "url_verification", "challenge": "ch_99"})
    assert rc.status_code == 200 and rc.json() == {"challenge": "ch_99"}


def test_late_expired_complex_action_and_unmapped_guidance(tmp_path: Path) -> None:
    app = _make_app(tmp_path, open_id_to_user={}, allow_unmapped_passthrough=False)
    tc = TestClient(app)
    adapter = app.state.card_adapter
    tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "采购"})
    card = adapter.sent_cards[-1]
    tid, msg_id = card["task_id"], card["msg_id"]

    # 复杂动作（reject 需要理由）→ 引导 H5，不在卡片执行
    r_complex = tc.post(
        "/api/cards/callback",
        json={"open_id": "ou_u_bob", "action": {"value": {"task_id": tid, "action": "reject"}}},
    )
    assert r_complex.status_code == 200 and "H5" in r_complex.json()["toast"]["content"]
    assert "reject" not in [h.outcome for h in app.state.engine.history.task_history(limit=5)]

    # 卡片超 14 天有效期 → 回执引导 H5，任务仍保持未完
    adapter._messages[msg_id] = adapter.clock() - 15 * 86400
    r_exp = tc.post(
        "/api/cards/callback",
        json={
            "open_message_id": msg_id,
            "open_id": "ou_u_bob",
            "action": {"value": {"task_id": tid, "action": "complete"}},
        },
    )
    assert r_exp.status_code == 200 and "有效期" in r_exp.json()["toast"]["content"]
    assert r_exp.json()["x_procedo"]["h5_url"].endswith(f"/task/{tid}")
    assert app.state.engine.task.get_task(tid) is not None

    # 未绑定 open_id（映射表为空且禁透传）→ 拒绝且不办事
    r_unbound = tc.post(
        "/api/cards/callback",
        json={
            "open_id": "ou_unknown_stranger",
            "action": {"value": {"task_id": tid, "action": "complete"}},
        },
    )
    assert r_unbound.status_code == 200 and "未绑定" in r_unbound.json()["toast"]["content"]
    assert app.state.engine.task.get_task(tid) is not None

    # 清理过期标记，本人正常办理后再迟到点击 → already_handled 且不重复落票
    adapter._messages[msg_id] = adapter.clock()
    r_ok = tc.post(
        "/api/cards/callback",
        json={"open_id": "ou_u_bob", "action": {"value": {"task_id": tid, "action": "complete"}}},
    )
    assert r_ok.json()["x_procedo"]["receipt_kind"] == "ok"
    r_late = tc.post(
        "/api/cards/callback",
        json={"open_id": "ou_u_bob", "action": {"value": {"task_id": tid, "action": "complete"}}},
    )
    assert r_late.status_code == 200
    assert r_late.json()["x_procedo"]["receipt_kind"] == "already_handled"


def test_token_budget_and_deferred_card_update(tmp_path: Path) -> None:
    now = {"t": 1000.0}
    budget = TokenBudget(clock=lambda: now["t"])
    assert [budget.try_consume("tk") for _ in range(3)] == [True, True, False]
    now["t"] += 1801  # 过 30 分钟窗口后恢复额度
    assert budget.try_consume("tk") is True

    # 集成层验证：三个不同任务成功回调但共用一个 token → 只产生 2 次卡片更新，第 3 次记 skipped
    app = _make_app(tmp_path)
    adapter = app.state.card_adapter
    tc = TestClient(app)
    for i in range(3):
        tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": f"批次{i}"})
    cards = [c for c in adapter.sent_cards if c["user"] == "u_bob"][-3:]
    deferred = []
    for c in cards:
        _, _, defer = adapter.handle_callback(
            {
                "token": "shared_token_123",
                "open_id": "ou_u_bob",
                "action": {"value": {"task_id": c["task_id"], "action": "complete"}},
            },
            b"{}",
            {},
        )
        assert defer is not None
        deferred.append(defer)  # 先收集 defer，模拟「回执已先返回、更新还没跑」
    assert len(adapter.card_updates) == 0  # defer 尚未执行 = 回执先发、卡片后更新
    for d in deferred:
        d()
    assert len(adapter.card_updates) == 2 and adapter.token_updates_skipped == 1


def test_h5_pages_and_detail_api_render_actions_from_engine(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    tc = TestClient(app)
    tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "团建"})
    t = tc.get("/api/todos?as=u_bob").json()["items"][0]

    html_m = tc.get("/m").text
    html_task = tc.get(f"/task/{t['task_id']}").text
    for html in (html_m, html_task):
        assert "width=device-width" in html and "min-height: 48px" in html

    detail = tc.get(f"/api/tasks/{t['task_id']}?as=u_bob").json()
    labels = {a["label"] for a in detail["actions"]}
    # 动作标签来自引擎 available_actions + ACTION_SPECS
    assert "同意" in labels and "驳回" in labels

    # H5 驳回走同一 JSON API（带理由）
    rj = tc.post(
        f"/api/todos/{t['task_id']}/reject?as=u_bob",
        json={"comment": "发票不合规，请重传"},
    )
    assert rj.status_code == 200


def test_version_stamps_and_three_second_budget_benchmark(tmp_path: Path) -> None:
    import procedo

    for name in ("feishu_card.py", "adapter.py", "card_render.py", "h5_pages.py"):
        fpath = Path(__file__).resolve().parents[1] / "examples/feishu_card" / name
        text = fpath.read_text(encoding="utf-8")
        line1 = text.splitlines()[0]
        assert f"@{procedo.__version__}" in line1, name
        assert f"@{procedo.__version__}" in line1, line1

    # 3 秒预算基准：SQLite 文件库上测 complete / reject 单事务耗时分布（§7 / §11）
    org = StaticOrgDirectory.from_dict(
        {
            "users": {
                "u_zhang": {"manager": "u_bob", "department": "d", "roles": []},
                "u_bob": {"department": "d", "roles": []},
            },
            "departments": {"d": {"head": "u_bob"}},
        }
    )
    engine = ProcessEngine(
        EngineConfig(
            db_file=str(tmp_path / "bench.db"), org=org, expression_functions=cel_vocabulary(org)
        )
    )
    engine.repository.deploy(load_definition(json.dumps(FLOW), create_registry()))
    comp_lat, rej_lat = [], []
    n = 150
    try:
        for _ in range(n):
            iid = engine.runtime.start_process(
                FLOW["code"], start_user="u_zhang", variables={"amount": 800, "reject_reason": ""}
            )
            t = engine.task.list_tasks(instance_id=iid)[0]
            t0 = time.perf_counter()
            engine.task.complete(t.id, "u_bob", comment="同意")
            comp_lat.append((time.perf_counter() - t0) * 1000)

            iid2 = engine.runtime.start_process(
                FLOW["code"], start_user="u_zhang", variables={"amount": 800, "reject_reason": ""}
            )
            t2 = engine.task.list_tasks(instance_id=iid2)[0]
            t1 = time.perf_counter()
            engine.task.reject(t2.id, "u_bob", comment="补材料")
            rej_lat.append((time.perf_counter() - t1) * 1000)
    finally:
        engine.close()

    def pct(vals: list[float], p: float) -> float:
        s = sorted(vals)
        return round(s[min(len(s) - 1, int(len(s) * p))], 3)

    stats = {
        "n_each": n,
        "complete_ms": {
            "p50": round(statistics.median(comp_lat), 3),
            "p95": pct(comp_lat, 0.95),
            "max": round(max(comp_lat), 3),
        },
        "reject_ms": {
            "p50": round(statistics.median(rej_lat), 3),
            "p95": pct(rej_lat, 0.95),
            "max": round(max(rej_lat), 3),
        },
    }
    print(f"\n[BENCH 3s budget] {json.dumps(stats)}")
    assert stats["complete_ms"]["p95"] < 500 and stats["complete_ms"]["max"] < 3000
    assert stats["reject_ms"]["p95"] < 500 and stats["reject_ms"]["max"] < 3000
