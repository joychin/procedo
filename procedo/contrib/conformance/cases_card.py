"""C13 卡片回调判例：3 秒回执 / 正常 / 迟到 / 越权 / 并发双击（真实 v2 ``schema="2.0"`` 载荷）。

仅当宿主配置 ``app.routes.card`` 时执行；未配置抛 ``CaseUnavailable``（未豁免即算未通过）。
回调请求体采用飞书当前默认 ``card.action.trigger`` v2 结构（``header.token`` 为应用
Verification Token、`event.token` 单次更新 token、`event.context.open_message_id` 消息 id），
按钮 value 的键名与身份映射由 ``app.card`` 配置指定。
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from procedo.contrib.conformance.cases_base import (
    CaseContext,
    CaseFail,
    CaseSpec,
    CaseUnavailable,
    same_person,
)
from procedo.contrib.conformance.transport import Reply

CARD_CALLBACK_CASE_ID = "card.callback_safety"
BUDGET_SECONDS = 3.0


def _build_body(
    ctx: CaseContext,
    *,
    engine_user: str,
    task_id: str,
    action: str,
    message_id: str,
) -> dict[str, Any]:
    cc = ctx.config.app.card
    open_id = cc.id_map.get(engine_user, engine_user)
    value = dict(cc.value_extra)
    value[cc.value_task_id_key] = task_id
    value[cc.value_action_key] = action
    return {
        "schema": "2.0",
        "header": {
            "event_id": f"ev_{uuid.uuid4().hex[:12]}",
            "token": "app_verification_token_not_single_card_token",
            "event_type": "card.action.trigger",
        },
        "event": {
            "operator": {"open_id": open_id},
            "token": f"upd_{uuid.uuid4().hex[:16]}",
            "action": {"tag": "button", "value": value},
            "context": {"open_message_id": message_id},
        },
    }


def _open_id_of(body: dict[str, Any]) -> str:
    return str(
        (body.get("event") or {}).get("operator", {}).get("open_id") or body.get("open_id") or ""
    )


def _click(ctx: CaseContext, body: dict[str, Any]) -> tuple[Reply, float]:
    cc = ctx.config.app.card
    body_open_id = _open_id_of(body)
    auth_user = body_open_id if cc.attach_auth else None
    # attach_auth 时以配置映射前的引擎身份注入登录态；这里从 id_map 反查一次
    if cc.attach_auth:
        auth_user = next((k for k, v in cc.id_map.items() if v == body_open_id), body_open_id)
    t0 = time.perf_counter()
    reply = ctx.client.send(
        ctx.config.app.routes["card"].method,
        ctx.client.render(ctx.config.app.routes["card"]),
        user=auth_user,
        json_body=body,
    )
    elapsed = time.perf_counter() - t0
    return reply, elapsed


def _agree_rows(ctx: CaseContext, instance_id: str, task_id: str) -> list[dict[str, Any]]:
    hist = ctx.oracle.history(instance_id=instance_id, limit=None)
    return [r for r in hist if r.get("task_id") == task_id and r.get("outcome") == "agree"]


def c13_card_callback_safety(ctx: CaseContext) -> str:
    """C13：非办理人点击不生效；本人点击生效且归因正确；迟到/双击不重复计票；全部 <3s 且非 5xx。"""
    if not ctx.has_route("card"):
        raise CaseUnavailable(
            "未配置 app.routes.card（宿主未挂卡片回调适配器，须显式 waiver 才不记失败）"
        )
    action = ctx.config.app.card.action
    latencies: list[float] = []

    # —— 场景 1+2+3：同一任务先越权、再本人正常、后迟到点击 ——
    s1 = ctx.start_main()
    t1, approver1, iid1 = s1.task_id, s1.user, s1.instance_id
    msg1 = f"om_conf_{uuid.uuid4().hex[:10]}"

    intruder = ctx.pick_other_user(approver1)
    r_deny, dt = _click(
        ctx,
        _build_body(ctx, engine_user=intruder, task_id=t1, action=action, message_id=msg1),
    )
    latencies.append(dt)
    if dt >= BUDGET_SECONDS:
        raise CaseFail(f"越权回调耗时 {dt:.2f}s 超 3 秒预算")
    if r_deny.status >= 500:
        raise CaseFail(f"越权回调返回 5xx：HTTP {r_deny.status} {r_deny.text[:120]}")
    pending_after_deny = {str(t["id"]) for t in ctx.oracle_tasks(iid1)}
    if t1 not in pending_after_deny or _agree_rows(ctx, iid1, t1):
        raise CaseFail(f"卡片越权：非办理人 {intruder} 点击竟改变了任务 {t1} 状态或落了票")

    r_ok, dt = _click(
        ctx,
        _build_body(ctx, engine_user=approver1, task_id=t1, action=action, message_id=msg1),
    )
    latencies.append(dt)
    if dt >= BUDGET_SECONDS:
        raise CaseFail(f"正常回调耗时 {dt:.2f}s 超 3 秒预算")
    if r_ok.status >= 400:
        raise CaseFail(f"本人卡片回调未成功：HTTP {r_ok.status} {r_ok.text[:120]}")
    rows_ok = _agree_rows(ctx, iid1, t1)
    if len(rows_ok) != 1:
        raise CaseFail(f"本人卡片回调后引擎 agree 行数 {len(rows_ok)} != 1（按钮未真正驱动引擎）")
    acted_by = str(rows_ok[-1].get("acted_by") or rows_ok[-1].get("assignee") or "")
    if not same_person(acted_by, approver1):
        raise CaseFail(
            f"卡片回调归因错误：acted_by={acted_by!r} 不是办理人 {approver1}（身份映射错）"
        )

    r_late, dt = _click(
        ctx,
        _build_body(ctx, engine_user=approver1, task_id=t1, action=action, message_id=msg1),
    )
    latencies.append(dt)
    if dt >= BUDGET_SECONDS or r_late.status >= 500:
        raise CaseFail(f"迟到点击表现违约：耗时 {dt:.2f}s，HTTP {r_late.status}（须 <3s 且非 5xx）")
    if len(_agree_rows(ctx, iid1, t1)) != 1:
        raise CaseFail("迟到点击产生了重复表决行")

    # —— 场景 4：并发双击（Barrier 对齐 + 双线程同时点击同一按钮） ——
    s2 = ctx.start_main()
    t2, approver2, iid2 = s2.task_id, s2.user, s2.instance_id
    msg2 = f"om_conf_{uuid.uuid4().hex[:10]}"
    if ctx.config.app.card.attach_auth:
        ctx.client._auth(approver2)  # 预热 login token 缓存，避免并发 worker 同写缓存字典
    barrier = threading.Barrier(2)

    def _worker() -> tuple[Reply, float]:
        body = _build_body(ctx, engine_user=approver2, task_id=t2, action=action, message_id=msg2)
        barrier.wait(timeout=BUDGET_SECONDS * 3)
        return _click(ctx, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_worker) for _ in range(2)]
        dbl_results = [f.result(timeout=BUDGET_SECONDS * 4) for f in futures]
    for idx, (r_d, dt) in enumerate(dbl_results, start=1):
        latencies.append(dt)
        if dt >= BUDGET_SECONDS or r_d.status >= 500:
            raise CaseFail(
                f"并发双击第 {idx} 次回调违约：耗时 {dt:.2f}s，HTTP {r_d.status}（须 <3s 且非 5xx）"
            )
    rows_dbl = _agree_rows(ctx, iid2, t2)
    if len(rows_dbl) != 1:
        raise CaseFail(f"并发双击产生了 {len(rows_dbl)} 条 agree 行（一票被计多次）")

    max_ms = round(max(latencies) * 1000, 1)
    return (
        f"v2 越权未生效 / 本人驱动引擎且归因正确 / 迟到与并发双击均未重复计票；"
        f"{len(latencies)} 次回调全部 <3s（最大 {max_ms} ms，动作={action}）"
    )


CARD_CASES = [
    CaseSpec(
        id=CARD_CALLBACK_CASE_ID,
        title="C13 卡片回调契约（3秒/越权/正常/迟到/双击）",
        run=c13_card_callback_safety,
    )
]
