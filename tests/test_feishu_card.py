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
    kwargs.setdefault(
        "demo_mode", True
    )  # 测试夹具显式声明本地演示模式；安全配置测试直接调 create_app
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
        "schema": "2.0",
        "header": {"token": "app_vt_unused_when_not_configured"},
        "event": {
            "operator": {"open_id": "ou_u_bob"},
            "token": "upd_sig_test_1",
            "context": {"open_message_id": card["msg_id"]},
            "action": {"tag": "button", "value": {"task_id": tid, "action": "complete"}},
        },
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
    ts, nonce = str(int(time.time())), "n2"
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

    # 集成层验证：v2 三个不同任务成功回调但共用 event.token → 只更新 2 次，第 3 次记 skipped
    app = _make_app(tmp_path)
    adapter = app.state.card_adapter
    tc = TestClient(app)
    for i in range(3):
        tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": f"批次{i}"})
    cards = [c for c in adapter.sent_cards if c["user"] == "u_bob"][-3:]
    deferred = []
    for c in cards:
        body = _v2_body(
            "ou_u_bob",
            c["task_id"],
            "complete",
            msg_id=c["msg_id"],
            update_token="shared_token_123",
        )
        _, _, defer = adapter.handle_callback(body, b"{}", {})
        assert defer is not None
        deferred.append(defer)  # 先收集 defer，模拟「回执已先返回、更新还没跑」
    assert len(adapter.card_updates) == 0  # defer 尚未执行 = 回执先发、卡片后更新
    for d in deferred:
        d()
    assert len(adapter.card_updates) == 2 and adapter.token_updates_skipped == 1
    assert adapter.card_updates[0]["update_token"] == "shared_token_123"
    assert adapter.card_updates[0]["msg_id"] == cards[0]["msg_id"]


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

    for name in (
        "feishu_card.py",
        "adapter.py",
        "card_render.py",
        "h5_pages.py",
        "card_security.py",
        "card_store.py",
        "h5_api.py",
    ):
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


def _v2_body(
    open_id: str,
    task_id: str,
    action: str,
    *,
    msg_id: str = "",
    update_token: str = "upd_tok_1",
    app_token: str = "app_vt_static_123",
) -> dict[str, Any]:
    return {
        "schema": "2.0",
        "header": {"token": app_token, "event_type": "card.action.trigger"},
        "event": {
            "operator": {"open_id": open_id},
            "token": update_token,
            "context": {"open_message_id": msg_id or f"om_{task_id}"},
            "action": {"tag": "button", "value": {"task_id": task_id, "action": action}},
        },
    }


def _signed_headers(key: str, raw: bytes, ts: str | None = None) -> dict[str, str]:
    ts_str = ts or str(int(time.time()))
    return {
        "Content-Type": "application/json",
        "X-Lark-Request-Timestamp": ts_str,
        "X-Lark-Request-Nonce": "nonce_sec",
        "X-Lark-Signature": sign_body(ts_str, "nonce_sec", key, raw),
    }


def test_f_p1_08_v2_real_payload_updates_card_and_v1_app_token_not_budget_key(
    tmp_path: Path,
) -> None:
    """回归 batch-review-2026-12-31 F-P1-08：v2 event.token/context 解析与 v1 频控不误伤全局。"""
    app = _make_app(tmp_path)
    adapter = app.state.card_adapter
    tc = TestClient(app)

    # 真实 v2 回调：HTTP 200 且 BackgroundTasks 执行 defer 后卡片确实更新到对应 msg_id
    tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "v2"})
    c1 = adapter.sent_cards[-1]
    b1 = _v2_body(
        "ou_u_bob", c1["task_id"], "complete", msg_id=c1["msg_id"], update_token="ev_upd_1"
    )
    r1 = tc.post("/api/cards/callback", json=b1)
    assert r1.status_code == 200 and r1.json()["x_procedo"]["receipt_kind"] == "ok"
    assert len(adapter.card_updates) == 1, adapter.card_updates
    rec1 = adapter.card_updates[-1]
    assert rec1["msg_id"] == c1["msg_id"]
    assert rec1["update_token"] == "ev_upd_1"
    assert rec1["token"] != b1["header"]["token"]  # 绝不把应用 Verification Token 当更新凭证

    # v1 平铺：3 张不同卡片共用同一应用级 body.token → 频控 key 按 msg_id 各自独立，3 张都能更新
    for i in range(3):
        tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": f"v1-{i}"})
    v1_cards = [c for c in adapter.sent_cards if c["user"] == "u_bob"][-3:]
    before = len(adapter.card_updates)
    for c in v1_cards:
        r = tc.post(
            "/api/cards/callback",
            json={
                "token": "v1_shared_app_verification_token",
                "open_message_id": c["msg_id"],
                "open_id": "ou_u_bob",
                "action": {"value": {"task_id": c["task_id"], "action": "complete"}},
            },
        )
        assert r.status_code == 200 and r.json()["x_procedo"]["receipt_kind"] == "ok"
    new_updates = adapter.card_updates[before:]
    assert len(new_updates) == 3, adapter.card_updates
    assert adapter.token_updates_skipped == 0
    assert {u["msg_id"] for u in new_updates} == {c["msg_id"] for c in v1_cards}
    assert all(
        u["update_token"] is None and u["token"] != "v1_shared_app_verification_token"
        for u in new_updates
    )


def test_f_p1_09_secure_defaults_and_full_auth_enforcement(tmp_path: Path) -> None:
    """回归 batch-review-2026-12-31 F-P1-09：默认零鉴权拒绝、未映射直通关闭、验签+Token+时间窗。"""
    with pytest.raises(ValueError):
        create_app(tmp_path / "no_key")

    # 默认 allow_unmapped_passthrough=False：裸 open_id 直接等于引擎用户 id 也不能冒充
    app_default = _make_app(tmp_path / "defaults")
    tc = TestClient(app_default)
    tc.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "冒充测试"})
    t_bob = tc.get("/api/todos?as=u_bob").json()["items"][0]["task_id"]
    r_imp = tc.post(
        "/api/cards/callback",
        json={"open_id": "u_bob", "action": {"value": {"task_id": t_bob, "action": "complete"}}},
    )
    assert r_imp.status_code == 200 and "未绑定" in r_imp.json()["toast"]["content"]
    assert app_default.state.engine.task.get_task(t_bob) is not None

    # 非 demo 安全配置：encrypt_key + verification_token + ±5min 时间窗
    key = "sec_encrypt_key_9"
    vt = "real_app_verification_token"
    app_sec = create_app(tmp_path / "sec", encrypt_key=key, verification_token=vt)
    tc_sec = TestClient(app_sec)
    ad_sec = app_sec.state.card_adapter
    tc_sec.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "安全"})
    tid = ad_sec.sent_cards[-1]["task_id"]
    payload = _v2_body("ou_u_bob", tid, "complete", update_token="upd_sec", app_token=vt)
    raw = json.dumps(payload).encode()

    # 未签名 → 401
    assert tc_sec.post("/api/cards/callback", content=raw).status_code == 401
    # 签名对但 verification_token 错 → 401
    bad_vt = _v2_body("ou_u_bob", tid, "complete", update_token="upd_sec", app_token="wrong_vt")
    raw_bad = json.dumps(bad_vt).encode()
    assert (
        tc_sec.post(
            "/api/cards/callback", content=raw_bad, headers=_signed_headers(key, raw_bad)
        ).status_code
        == 401
    )
    # 签名对、VT 对，但 timestamp 超 5 分钟窗口（重放）→ 401
    stale = _signed_headers(key, raw, ts=str(int(time.time()) - 600))
    assert tc_sec.post("/api/cards/callback", content=raw, headers=stale).status_code == 401
    # 全部合法 → 200 办结
    r_ok = tc_sec.post("/api/cards/callback", content=raw, headers=_signed_headers(key, raw))
    assert r_ok.status_code == 200 and r_ok.json()["x_procedo"]["receipt_kind"] == "ok"
    assert app_sec.state.engine.task.get_task(tid) is None


def test_f_p2_04_h5_action_params_instance_state_and_claim_text(tmp_path: Path) -> None:
    """回归 batch-review-2026-12-31 F-P2-04：H5 动作参数渲染、实例状态精确查询、认领文案。"""
    app = _make_app(tmp_path)
    tc = TestClient(app)
    adapter = app.state.card_adapter

    # 1) H5 详情页 JS 按 ACTION_SPECS requires/policy 渲染字段并提交 to/users 等参数
    html = tc.get("/task/dummy?as=u_bob").text
    assert "data-param-field" in html and "spec.requires" in html
    assert "body[f]" in html and "'users'" in html

    # 2) 不存在的任务 → instance_state == "unknown"（不是 finished）
    d404 = tc.get("/api/tasks/not_exists_999?as=u_bob").json()
    assert d404["task"] is None and d404["instance_state"] == "unknown"

    # 3) 经理节点办结后任务行删除，但实例仍在 finance 节点 running → 精确报 running
    tc.post("/api/claims?as=u_zhang", json={"amount": 8000, "reason": "大额"})
    t_mgr = tc.get("/api/todos?as=u_bob").json()["items"][0]["task_id"]
    r_done = tc.post(f"/api/todos/{t_mgr}/complete?as=u_bob", json={"comment": "同意"})
    assert r_done.status_code == 200
    d_mid = tc.get(f"/api/tasks/{t_mgr}?as=u_bob").json()
    assert d_mid["task"] is None and d_mid["instance_state"] == "running", d_mid

    # 4) 池任务 claim 成功回执与更新卡片写「已认领，待办理」不误标「已办理」
    pool_card = next(c for c in adapter.sent_cards if c["user"] == "u_fin1")
    r_claim = tc.post(
        "/api/cards/callback",
        json=_v2_body("ou_u_fin1", pool_card["task_id"], "claim", msg_id=pool_card["msg_id"]),
    )
    assert r_claim.status_code == 200
    assert r_claim.json()["toast"]["content"] == "已认领，待办理"
    assert "已办理" not in r_claim.json()["toast"]["content"]
    upd = next(u for u in adapter.card_updates if u["task_id"] == pool_card["task_id"])
    title = upd["card"]["header"]["title"]["content"]
    assert "已认领" in title and "已办理" not in title

    # 5) H5 transfer 传 to 参数可真正转办（证明后端接收 H5 渲染出的参数名）
    tc.post("/api/claims?as=u_zhang", json={"amount": 600, "reason": "转办"})
    t_t = tc.get("/api/todos?as=u_bob").json()["items"][0]["task_id"]
    r_tr = tc.post(f"/api/todos/{t_t}/transfer?as=u_bob", json={"comment": "", "to": "u_ceo"})
    assert r_tr.status_code == 200, r_tr.text
    assert tc.get("/api/todos?as=u_ceo").json()["items"] != []


def test_f_p2_05_callback_pump_deferred_and_dedupe_persistence(tmp_path: Path) -> None:
    """回归 batch-review-2026-12-31 F-P2-05。

    覆盖：返回响应前不同步 pump（放进 BackgroundTasks）；发卡去重按 (task_id, recipient) 持久化。
    """
    import asyncio

    from fastapi import BackgroundTasks
    from starlette.requests import Request

    from examples.feishu_card.adapter import FeishuCardAdapter
    from procedo.api import DomainEvent

    app = _make_app(tmp_path / "app_bg")
    adapter = app.state.card_adapter
    ep = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/api/cards/callback")
    raw = json.dumps(_v2_body("ou_u_bob", "any_task", "complete")).encode()

    async def _recv() -> dict[str, Any]:
        return {"type": "http.request", "body": raw, "more_body": False}

    req = Request({"type": "http", "method": "POST", "headers": []}, receive=_recv)
    pump_calls: list[str] = []
    defer_calls: list[str] = []
    orig_pump = adapter.pump
    adapter.pump = lambda: (pump_calls.append("pump"), orig_pump())[1]  # type: ignore[method-assign]

    bt = BackgroundTasks()
    bt.add_task(lambda: defer_calls.append("defer"))
    # 直接调路由函数（不触发 ASGI 后台任务执行器）验证 pump 是注册为后台任务而非同步调用
    resp = asyncio.run(ep(req, bt))
    assert resp.status_code == 200
    assert pump_calls == [], "回调返回 JSONResponse 前不应同步调用 adapter.pump()"
    pump_in_bg = any(t.func == adapter.pump for t in bt.tasks)
    assert pump_in_bg, [t.func for t in bt.tasks]

    # 持久化去重与部分失败只补发未发收件人
    db_file = tmp_path / "persist_delivery.db"
    sent_log: list[str] = []
    fail_once = {"u_fin2": True}

    def _sender(kind: str, rec: dict[str, Any]) -> str:
        if kind == "send_card" and rec["user"] == "u_fin2" and fail_once["u_fin2"]:
            fail_once["u_fin2"] = False
            raise RuntimeError("模拟第二次发送网络抖动")
        if kind == "send_card":
            sent_log.append(f"{rec['task_id']}:{rec['user']}")
        return f"om_real_{len(sent_log)}"

    eng = app.state.engine
    a1 = FeishuCardAdapter(eng, demo_mode=True, delivery_db_path=db_file, sender=_sender)
    env = {
        "type": DomainEvent.TASK_CREATED.value,
        "data": {"task_id": "task_pool_dedupe", "assignee": "", "name": "池审批"},
    }
    a1.pool_recipients = lambda _d: ["u_fin1", "u_fin2"]
    with pytest.raises(RuntimeError):
        a1.on_envelope(env)  # u_fin1 已发并落库，u_fin2 模拟失败

    # 模拟进程重启：全新适配器实例读同一 SQLite 台账，重放 envelope 只补发 u_fin2 不重发 u_fin1
    a2 = FeishuCardAdapter(eng, demo_mode=True, delivery_db_path=db_file, sender=_sender)
    a2.pool_recipients = lambda _d: ["u_fin1", "u_fin2"]
    a2.on_envelope(env)
    a2.on_envelope(env)  # 再次重放
    assert sent_log == ["task_pool_dedupe:u_fin1", "task_pool_dedupe:u_fin2"], sent_log
    msg1 = a2.delivery_store.sent_at_of_message("om_real_1")
    assert msg1 is not None and abs(msg1 - eng_clock_time()) < 60


def eng_clock_time() -> float:
    return time.time()


def _encrypt_envelope(payload: dict[str, Any], key: str) -> bytes:
    """测试侧加密器：按飞书官方方案构造 {"encrypt": ...} 信封（AES-256-CBC，PKCS7）。"""
    import base64
    import hashlib
    import os

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    padder = PKCS7(128).padder()
    padded = padder.update(json.dumps(payload).encode()) + padder.finalize()
    k = hashlib.sha256(key.encode()).digest()
    iv = os.urandom(16)
    enc = Cipher(algorithms.AES(k), modes.CBC(iv)).encryptor()
    token = base64.b64encode(iv + enc.update(padded) + enc.finalize()).decode()
    return json.dumps({"encrypt": token}).encode()


def test_review_non_ascii_signature_fails_closed_401(tmp_path: Path) -> None:
    """回归 2026-12-31 review P2：非 ASCII 签名头/Token 走 401 原因码，不 TypeError 裸 500。

    真实 HTTP 栈允许头值含非 ASCII 字节（latin-1 解码为 str）；修前 str 版
    ``compare_digest`` 直接 TypeError 穿出 handle_callback → 500。
    """
    app = create_app(tmp_path / "sec_na", encrypt_key="k_nonascii_1", verification_token="real_vt")
    adapter = app.state.card_adapter

    # 签名头非 ASCII → bad_signature（修前 TypeError）
    raw = json.dumps(_v2_body("ou_u_bob", "t_na", "complete", app_token="real_vt")).encode()
    headers = _signed_headers("k_nonascii_1", raw) | {"X-Lark-Signature": "ü" * 64}
    status, resp, defer = adapter.handle_callback(json.loads(raw), raw, headers)
    assert status == 401 and resp["x_procedo"]["auth_error"] == "bad_signature"
    assert defer is None

    # body 内 VT 非 ASCII（解密后同路径）→ bad_verification_token（修前 TypeError）
    raw2 = json.dumps(_v2_body("ou_u_bob", "t_na", "complete", app_token="vérification")).encode()
    status2, resp2, _ = adapter.handle_callback(
        json.loads(raw2), raw2, _signed_headers("k_nonascii_1", raw2)
    )
    assert status2 == 401 and resp2["x_procedo"]["auth_error"] == "bad_verification_token"


def test_review_encrypted_envelope_decrypt_and_challenge(tmp_path: Path) -> None:
    """回归 2026-12-31 review P2：加密信封（官方 AES 方案）验签→解密→办结全链。

    配了 Encrypt Key 的真租户回调（含 URL 配置挑战）是 ``{"encrypt": ...}`` 信封；
    修前适配器不解密，事件静默不可处理、URL 配置完不成。
    """
    key = "enc_key_env_1"
    vt = "enc_app_vt"
    app = create_app(tmp_path / "env", encrypt_key=key, verification_token=vt)
    tc = TestClient(app)
    adapter = app.state.card_adapter
    tc.post("/api/claims?as=u_zhang", json={"amount": 900, "reason": "信封"})
    card = adapter.sent_cards[-1]
    tid = card["task_id"]

    # ① 加密的 URL 配置挑战 → 解密后回 challenge（修前在明文层看不到 challenge 字段）
    enc_challenge = _encrypt_envelope({"type": "url_verification", "challenge": "ch_enc_1"}, key)
    rc = tc.post(
        "/api/cards/callback", content=enc_challenge, headers=_signed_headers(key, enc_challenge)
    )
    assert rc.status_code == 200 and rc.json() == {"challenge": "ch_enc_1"}

    # ② 加密的 v2 动作回调：验签（对密文原文）→ 解密 → VT 比对（解密后的 header.token）→ 办结
    raw = _encrypt_envelope(
        _v2_body("ou_u_bob", tid, "complete", msg_id=card["msg_id"], app_token=vt), key
    )
    r = tc.post("/api/cards/callback", content=raw, headers=_signed_headers(key, raw))
    assert r.status_code == 200 and r.json()["x_procedo"]["receipt_kind"] == "ok"
    assert app.state.engine.task.get_task(tid) is None

    # ③ 签名合法但信封非 base64/AES 密文 → bad_envelope 401（不 5xx）
    bad_env = json.dumps({"encrypt": "%%not-base64%%"}).encode()
    r_bad = tc.post("/api/cards/callback", content=bad_env, headers=_signed_headers(key, bad_env))
    assert r_bad.status_code == 401
    assert r_bad.json()["x_procedo"]["auth_error"] == "bad_envelope"


def test_review_h5_list_page_escapes_untrusted_fields(tmp_path: Path) -> None:
    """回归 2026-12-31 review P3：H5 列表页插值走 esc()（详情页已有，列表页同口径）。"""
    app = _make_app(tmp_path)
    tc = TestClient(app)
    html = tc.get("/m").text
    assert "esc(item.name)" in html and "esc(item.activity_code)" in html
    assert "esc(item.assignee || '候选池')" in html
