"""证据面与撤回判例（C9、C12）。"""

from __future__ import annotations

from typing import Any

from procedo.contrib.conformance.cases_base import (
    CaseContext,
    CaseFail,
    CaseSpec,
    CaseUnavailable,
    same_person,
)


def c9_evidence_three_faces(ctx: CaseContext) -> str:
    """C9：证据三面存在且与引擎一致（条数 + 关键字段）。"""
    ctx.require_route("evidence")
    started = ctx.start_main()
    r = ctx.act(started.task_id, "complete", started.user, {"comment": "证据标记"})
    if r.status >= 400:
        raise CaseFail(f"证据判例的前置办理失败：HTTP {r.status} {r.text[:120]}")
    reply = ctx.client.call("evidence", started.user, instance_id=started.instance_id)
    data: Any = reply.body
    if reply.status >= 400 or not isinstance(data, dict):
        raise CaseFail(f"证据端点返回非对象或错误：HTTP {reply.status} {reply.text[:120]}")
    for key in ("task_history", "route_decisions", "events"):
        if not isinstance(data.get(key), list):
            raise CaseFail(f"证据面缺少列表字段 {key}")

    oracle_hist = ctx.oracle.history(instance_id=started.instance_id, limit=None)
    if len(data["task_history"]) != len(oracle_hist):
        raise CaseFail(
            f"task_history 条数不一致：宿主 {len(data['task_history'])} != 引擎 {len(oracle_hist)}"
        )
    if oracle_hist and data["task_history"]:
        first_host = data["task_history"][0]
        first_oracle = oracle_hist[0]
        if str(first_host.get("outcome")) != str(first_oracle.get("outcome")):
            raise CaseFail(
                f"首条 outcome 不一致：宿主 {first_host.get('outcome')} "
                f"!= 引擎 {first_oracle.get('outcome')}"
            )
    oracle_routes = ctx.oracle.routes(started.instance_id)
    if len(data["route_decisions"]) != len(oracle_routes):
        raise CaseFail(
            f"route_decisions 条数不一致：宿主 {len(data['route_decisions'])} "
            f"!= 引擎 {len(oracle_routes)}"
        )
    oracle_events = ctx.oracle.events(started.instance_id)
    if len(data["events"]) != len(oracle_events) or not oracle_events:
        raise CaseFail(
            f"events 条数不一致：宿主 {len(data['events'])} != 引擎 {len(oracle_events)}"
        )
    return "证据三面（已办/路由决策/事件）条数一致（已办另核首条 outcome）"


def _withdraw(ctx: CaseContext, task_id: str, user: str, comment: str = "") -> Any:
    return ctx.client.call(
        "withdraw", user, json_body={"task_id": task_id, "comment": comment}, task_id=task_id
    )


def c12_withdraw_contract(ctx: CaseContext) -> str:
    """C12（拍板 A）：仅本人 + 一票一撤 + 追加行不改原票 + 源节点重建。

    另核下游重跑、终态/冻结/非 agree 拒撤。
    """
    if not ctx.config.allow_withdraw:
        raise CaseUnavailable("配置 allow_withdraw=False（宿主未开启撤回面）")
    ctx.require_route("withdraw")
    ctx.require_route("act")

    # A. 主撤回链路：complete 进下游 → 他人撤拒 → 本人撤成（追加行+源重建）→ 二撤拒
    main = ctx.start_main()
    approver = main.user
    done = ctx.act(main.task_id, "complete", approver, {"comment": "同意"})
    if done.status >= 400:
        raise CaseFail(f"撤回前置 complete 失败：HTTP {done.status}")
    downstream = [t for t in ctx.oracle_tasks(main.instance_id) if str(t["id"]) != main.task_id]
    down_ids_before = {str(t["id"]) for t in downstream}

    original_agree_rows = [
        r
        for r in ctx.oracle.history(instance_id=main.instance_id, limit=None)
        if r.get("task_id") == main.task_id and r.get("outcome") == "agree"
    ]
    if not original_agree_rows:
        raise CaseFail("办理完成后引擎无 agree 历史行")
    original_row_id = original_agree_rows[-1]["id"]

    stranger = ctx.pick_other_user(approver)
    other_w = _withdraw(ctx, main.task_id, stranger, "他人撤回")
    if 200 <= other_w.status < 300 or other_w.status >= 500:
        raise CaseFail(f"他人撤回未返回 4xx：HTTP {other_w.status}")
    if other_w.status < 400:
        raise CaseFail(f"他人撤回返回非 4xx：HTTP {other_w.status}")

    own_w = _withdraw(ctx, main.task_id, approver, "本人撤回")
    if own_w.status >= 400:
        raise CaseFail(f"本人撤回被拒：HTTP {own_w.status} {own_w.text[:140]}")

    hist_now = ctx.oracle.history(instance_id=main.instance_id, limit=None)
    withdrawn_rows = [
        r for r in hist_now if r.get("outcome") == "withdrawn" and r.get("task_id") == main.task_id
    ]
    if not withdrawn_rows:
        raise CaseFail("撤回后引擎未追加 outcome=withdrawn 行")
    original_still = [
        r for r in hist_now if r.get("id") == original_row_id and r.get("outcome") == "agree"
    ]
    if not original_still:
        raise CaseFail("撤回修改了原表决行（原 agree 行被改动或删除）")

    pending_now = ctx.oracle_tasks(main.instance_id)
    rebuilt = [
        t
        for t in pending_now
        if str(t.get("activity_code") or "") == main.activity
        and same_person(str(t.get("assignee") or ""), approver)
    ]
    if not rebuilt:
        raise CaseFail("撤回后源节点未按原 activity 与本人重建待办")
    if (
        down_ids_before
        and (down_ids_before & {str(t["id"]) for t in pending_now}) == down_ids_before
    ):
        raise CaseFail("撤回后下游旧未完任务原样保留（未按重跑语义取消/重建）")

    again_w = _withdraw(ctx, main.task_id, approver, "二次撤回")
    if 400 <= again_w.status < 500:
        withdrawn_after = [
            r
            for r in ctx.oracle.history(instance_id=main.instance_id, limit=None)
            if r.get("outcome") == "withdrawn" and r.get("task_id") == main.task_id
        ]
        if len(withdrawn_after) != 1:
            raise CaseFail("重复撤回被返回 4xx 但引擎落了两条 withdrawn 行")
    else:
        raise CaseFail(f"重复撤回（一票一撤）未被拒：HTTP {again_w.status}")

    # B. 撤 reject 拒：rejected 结果不可撤（前置 reject 失败不得静默跳过）
    rej = ctx.start_main()
    rj = ctx.act(rej.task_id, "reject", rej.user, {"comment": "驳回"})
    if rj.status >= 400:
        raise CaseFail(f"撤回前置 reject 失败：HTTP {rj.status} {rj.text[:120]}")
    rej_w = _withdraw(ctx, rej.task_id, rej.user, "撤驳回")
    if not 400 <= rej_w.status < 500:
        raise CaseFail(f"撤回 reject 结果未被拒（HTTP {rej_w.status}）")

    # C. 冻结态撤：complete 后 pause → withdraw 拒
    frz = ctx.start_main()
    frz_c = ctx.act(frz.task_id, "complete", frz.user, {"comment": "同意"})
    if frz_c.status >= 400:
        raise CaseFail(f"冻结撤前置 complete 失败：HTTP {frz_c.status}")
    ctx.oracle.pause(frz.instance_id)
    frz_w = _withdraw(ctx, frz.task_id, frz.user, "暂停中撤回")
    if not 400 <= frz_w.status < 500:
        raise CaseFail(f"暂停实例撤回未被拒（HTTP {frz_w.status}）")

    # D. 终态撤：把主流程走完到 completed → withdraw 最后一票拒（未达 completed 不得计 PASS）
    term = ctx.start_main()
    term_c = ctx.act(term.task_id, "complete", term.user, {"comment": "同意"})
    if term_c.status >= 400:
        raise CaseFail(f"终态撤前置 complete 失败：HTTP {term_c.status}")
    # 只读引擎 oracle 待办推进（不依赖宿主 todos 列表，避免把 C1 待办过滤轴的问题误算到 C12）
    for _ in range(12):
        if ctx.oracle.instance_state(term.instance_id) == "completed":
            break
        pending = ctx.oracle_tasks(term.instance_id)
        if not pending:
            break
        for task in pending:
            tid_p = str(task["id"])
            actor_u = str(task.get("assignee") or "")
            if not actor_u:
                for cand in ("u_fin1", "u_fin2", "u_ceo", "u_bob", "u_zhang"):
                    cl = ctx.act(tid_p, "claim", cand)
                    if cl.status < 400:
                        actor_u = cand
                        break
            if actor_u:
                ctx.act(tid_p, "complete", actor_u, {"comment": "推进到终态"})
    cur_state = ctx.oracle.instance_state(term.instance_id)
    if cur_state != "completed":
        raise CaseFail(
            f"终态撤子场景未推进到 completed（实际 {cur_state}），终态撤回断言未覆盖，不计 PASS"
        )
    term_hist = [
        r
        for r in ctx.oracle.history(instance_id=term.instance_id, limit=None)
        if r.get("outcome") == "agree"
    ]
    if not term_hist:
        raise CaseFail("终态实例无 agree 历史行，无法执行终态撤回验证")
    term_w = _withdraw(
        ctx,
        str(term_hist[-1]["task_id"]),
        str(term_hist[-1].get("acted_by") or term.user),
        "终态撤回",
    )
    if not 400 <= term_w.status < 500:
        raise CaseFail(f"终态实例撤回未被拒（HTTP {term_w.status}）")

    return "他人撤/reject撤/冻结撤/终态撤/二撤均拒；本人撤追加行不改原票且源节点重建"


AUDIT_CASES = [
    CaseSpec("evidence.three_faces", "C9 证据三面", c9_evidence_three_faces),
    CaseSpec("withdraw.own_only_and_one_vote", "C12 撤回契约", c12_withdraw_contract),
]
