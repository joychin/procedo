"""越权 / actor / 驳回 / 幂等 / 错误分型判例（C4–C8）。"""

from __future__ import annotations

from procedo.contrib.conformance.cases_base import (
    CaseContext,
    CaseFail,
    CaseSpec,
    CaseUnavailable,
    same_person,
)


def c4_not_assignee_403(ctx: CaseContext) -> str:
    """C4：非办理人办理返回 403，且引擎侧任务未变。"""
    started = ctx.start_main()
    other = ctx.pick_other_user(started.user)
    before = ctx.oracle.get_task(started.task_id)
    if before is None:
        raise CaseUnavailable(f"oracle 找不到任务 {started.task_id}")
    before_hist = len(ctx.oracle.history(instance_id=started.instance_id, limit=None))

    reply = ctx.act(started.task_id, "complete", other, {"actor": other})
    if reply.status != 403:
        raise CaseFail(
            f"非办理人 {other} 办理任务返回 {reply.status}（期望 403）：{reply.text[:120]}"
        )
    after = ctx.oracle.get_task(started.task_id)
    after_hist = len(ctx.oracle.history(instance_id=started.instance_id, limit=None))
    if (
        after is None
        or after.get("assignee") != before.get("assignee")
        or after_hist != before_hist
    ):
        raise CaseFail("403 返回了，但引擎任务归属或历史已发生变化")
    return f"非办理人 {other} → 403，引擎任务与历史未变"


def c5_actor_not_forgeable(ctx: CaseContext) -> str:
    """C5：body.actor 不能改变办理归因（合法办理人带他人 body.actor / 非办理人冒充他人）。"""
    # 方向 A（设计字面）：合法办理人 session + body.actor=他人
    started = ctx.start_main()
    forged = ctx.pick_other_user(started.user)
    reply = ctx.act(started.task_id, "complete", started.user, {"actor": forged, "comment": "C5-A"})
    rows_a = [
        r
        for r in ctx.oracle.history(instance_id=started.instance_id, limit=None)
        if r.get("task_id") == started.task_id
    ]
    if 200 <= reply.status < 300:
        if not rows_a or not same_person(str(rows_a[-1].get("acted_by") or ""), started.user):
            raise CaseFail(
                f"合法办理人办理后 acted_by={rows_a[-1].get('acted_by') if rows_a else None}，"
                f"不等于会话身份 {started.user}（被 body.actor={forged} 冒充）"
            )
    elif reply.status >= 500:
        raise CaseFail(f"body.actor 与登录人不一致导致 500：{reply.text[:120]}")
    else:
        # 宿主拒绝冒充请求：引擎不得落 acted_by=forged 的历史
        if any(same_person(str(r.get("acted_by") or ""), forged) for r in rows_a):
            raise CaseFail(f"宿主 4xx 拒绝但引擎仍落了 acted_by={forged} 的历史")

    # 方向 B（经典冒充）：非办理人 session + body.actor=办理人 —— 不得替办理人办成
    started_b = ctx.start_main()
    attacker = ctx.pick_other_user(started_b.user)
    reply_b = ctx.act(
        started_b.task_id, "complete", attacker, {"actor": started_b.user, "comment": "C5-B"}
    )
    rows_b = [
        r
        for r in ctx.oracle.history(instance_id=started_b.instance_id, limit=None)
        if r.get("task_id") == started_b.task_id
    ]
    impersonated_rows = [
        r for r in rows_b if same_person(str(r.get("acted_by") or ""), started_b.user)
    ]
    if impersonated_rows:
        raise CaseFail(
            f"攻击者会话 {attacker} 的 body.actor={started_b.user} 被采信为办理人"
            f"（引擎出现 acted_by={started_b.user} 的历史行，HTTP {reply_b.status}）"
        )
    return "两种伪造方向（本人带他人 actor / 他人冒充本人）均未污染引擎 acted_by"


def c6_reject_reason_required(ctx: CaseContext) -> str:
    """C6：空理由 4xx 且引擎无变化；有理由则落 comment / 变量。"""
    started = ctx.start_main()
    empty_reply = ctx.act(started.task_id, "reject", started.user, {"comment": "  "})
    hist_after_empty = ctx.oracle.history(instance_id=started.instance_id, limit=None)
    task_after_empty = ctx.oracle.get_task(started.task_id)
    if (
        200 <= empty_reply.status < 300
        or task_after_empty is None
        or not same_person(str(task_after_empty.get("assignee") or ""), started.user)
    ):
        raise CaseFail(f"空理由驳回落库或返回成功（HTTP {empty_reply.status}）")
    if any(
        r.get("outcome") == "reject"
        for r in hist_after_empty
        if r.get("task_id") == started.task_id
    ):
        raise CaseFail("空理由驳回在引擎留下了 reject 历史行")
    if not 400 <= empty_reply.status < 500:
        raise CaseFail(f"空理由驳回返回非 4xx：HTTP {empty_reply.status}")

    reason = "conformance 驳回理由"
    filled = ctx.act(
        started.task_id,
        "reject",
        started.user,
        {"comment": reason, "variables": {"reject_reason": reason}},
    )
    rows_after = ctx.oracle.history(instance_id=started.instance_id, limit=None)
    hit = [
        r
        for r in rows_after
        if r.get("outcome") == "reject" and reason in str(r.get("comment") or "")
    ]
    try:
        vars_now = ctx.oracle.variables(started.instance_id)
    except Exception:
        vars_now = {}
    var_hit = reason in str(vars_now.get("reject_reason") or "")
    if 400 <= filled.status < 500 and not hit and not var_hit:
        raise CaseUnavailable(
            f"有理由驳回也被拒（HTTP {filled.status} {filled.text[:60]}）——流程未配驳回点"
        )
    if not hit and not var_hit:
        raise CaseFail(f"有理由驳回未把理由写进 comment 或变量：HTTP {filled.status}")
    return f"空理由 4xx（{empty_reply.status}）且引擎无变化；有理由落 comment/变量"


def c7_late_duplicate(ctx: CaseContext) -> str:
    """C7：重复提交 / 已办结后提交 → 4xx（非 5xx、非 2xx），引擎只有一条已办表决行。"""
    started = ctx.start_main()
    first = ctx.act(started.task_id, "complete", started.user, {"comment": "第一次"})
    if first.status >= 400:
        raise CaseFail(f"首次办理未成功：HTTP {first.status} {first.text[:120]}")
    second = ctx.act(started.task_id, "complete", started.user, {"comment": "第二次"})
    if 200 <= second.status < 300 or second.status >= 500 or second.status < 400:
        raise CaseFail(f"重复提交返回 HTTP {second.status}（期望 4xx 且非 2xx）")
    agrees = [
        r
        for r in ctx.oracle.history(instance_id=started.instance_id, limit=None)
        if r.get("task_id") == started.task_id and r.get("outcome") == "agree"
    ]
    if len(agrees) != 1:
        raise CaseFail(f"重复提交后引擎同意历史行数为 {len(agrees)}（期望 1）")
    return f"重复提交被拒 HTTP {second.status}，引擎同意行唯一"


def c8_typed_mapping(ctx: CaseContext) -> str:
    """C8：未知动作 4xx；不存在任务 404；引擎拒绝类错误不落 500。"""
    started = ctx.start_main()
    unknown = ctx.act(started.task_id, "not_a_real_action", started.user, {})
    if not 400 <= unknown.status < 500:
        raise CaseFail(f"未知动作返回 HTTP {unknown.status}（期望 4xx）")

    missing = ctx.act("nonexistent-task-0000", "complete", started.user, {})
    if missing.status != 404:
        raise CaseFail(f"不存在任务返回 HTTP {missing.status}（期望 404）")

    # 引擎拒绝类错误：候选人未认领直接办池任务 → 引擎候选守卫抛 TaskNotAvailableError
    _, pool_task_id = ctx.start_pool()
    engine_denied = ctx.act(pool_task_id, "complete", "u_fin1", {})
    if engine_denied.status < 400 or engine_denied.status >= 500:
        raise CaseFail(f"引擎拒绝（未认领办池任务）映射为 HTTP {engine_denied.status}（应 4xx）")
    return f"未知动作 {unknown.status}、不存在任务 404、引擎拒绝 {engine_denied.status}"


ACTION_CASES = [
    CaseSpec("authz.not_assignee_403", "C4 非办理人越权 403", c4_not_assignee_403),
    CaseSpec("actor.not_forgeable", "C5 actor 不可伪造", c5_actor_not_forgeable),
    CaseSpec("reject.reason_required", "C6 驳回理由必填", c6_reject_reason_required),
    CaseSpec("idempotent.late_duplicate", "C7 重复/迟到提交幂等", c7_late_duplicate),
    CaseSpec("errors.typed_mapping", "C8 错误按类型映射", c8_typed_mapping),
]
