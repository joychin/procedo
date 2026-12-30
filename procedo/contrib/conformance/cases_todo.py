"""待办 / 动作 / 冻结 / 模拟 / 同源面判例（C1、C2、C3、C10、C11、C14）。"""

from __future__ import annotations

from typing import Any

from procedo.contrib.conformance.cases_base import (
    CaseContext,
    CaseFail,
    CaseSpec,
    CaseUnavailable,
    same_person,
)
from procedo.contrib.conformance.oracle import OracleCapabilityError


def _actions_of(ctx: CaseContext, item: dict[str, Any]) -> list[str]:
    raw = item.get(ctx.config.app.fields.actions)
    if raw is None or not isinstance(raw, list):
        raise CaseUnavailable(
            f"待办项缺少列表型 actions 字段（{ctx.config.app.fields.actions}），"
            "可配 app.fields.actions 或显式 waiver"
        )
    return [str(a) for a in raw]


def c1_filter_by_user(ctx: CaseContext) -> str:
    """C1：非池项都属于本人，且本人的 assigned 全在列表里。"""
    ctx.start_main()
    checked = 0
    for user in ("u_bob", "u_ceo"):
        items = ctx.todo_items(user)
        ids = {ctx.task_id_of(item) for item in items}
        assigned_oracle = {str(t["id"]): t for t in ctx.oracle.list_tasks(assignee=user)}
        missing = sorted(set(assigned_oracle) - ids)
        if missing:
            raise CaseFail(f"用户 {user} 的 assigned 待办未出现在列表中：{missing}")
        for item in items:
            if item.get(ctx.config.app.fields.claimable) is True:
                continue  # 池项归属由 C2 判
            tid = ctx.task_id_of(item)
            engine_task = ctx.oracle.get_task(tid)
            if engine_task is None:
                raise CaseFail(f"列表返回了引擎中不存在的任务 {tid}")
            if not same_person(str(engine_task.get("assignee") or ""), user):
                raise CaseFail(
                    f"用户 {user} 的列表混入他人已办指派任务 {tid}"
                    f"（引擎 assignee={engine_task.get('assignee')}）"
                )
        checked += len(items)
    return f"两个用户的待办归属与 assigned 覆盖一致（共核对 {checked} 项）"


def c2_pool_only_unclaimed(ctx: CaseContext) -> str:
    """C2：claimable 项必须是引擎未认领任务；他人认领后不进我的列表；本人不重复。"""
    _, pool_task_id = ctx.start_pool()
    fin1_items = ctx.todo_items("u_fin1")
    pool_items = [i for i in fin1_items if i.get(ctx.config.app.fields.claimable) is True]
    if not pool_items and not fin1_items:
        # 宿主不做 claimable 字段（最小子集可选）：用引擎池任务是否出现在列表中判定
        pool_items = [i for i in fin1_items if ctx.task_id_of(i) == pool_task_id]
    if pool_task_id not in {ctx.task_id_of(i) for i in fin1_items}:
        raise CaseFail(f"候选池任务 {pool_task_id} 未出现在财务候选人的待办中")
    for item in pool_items:
        engine_task = ctx.oracle.get_task(ctx.task_id_of(item))
        if engine_task is None or engine_task.get("assignee") != "":
            raise CaseFail(
                f"标记为候选池的项已被认领：{ctx.task_id_of(item)} "
                f"assignee={engine_task.get('assignee') if engine_task else None}"
            )

    reply = ctx.act(pool_task_id, "claim", "u_fin1")
    if reply.status >= 400:
        raise CaseFail(f"池内候选人认领失败：HTTP {reply.status} {reply.text[:160]}")
    engine_after = ctx.oracle.get_task(pool_task_id)
    if engine_after is None or not same_person(str(engine_after.get("assignee")), "u_fin1"):
        raise CaseFail(f"宿主认领返回成功但引擎 assignee 未变：{engine_after}")

    fin2_items = ctx.todo_items("u_fin2")
    # claimable 字段提供时，本判例专注「池项混入已认领」轴；非池项归属过滤轴由 C1 判
    has_flag = any(ctx.config.app.fields.claimable in i for i in fin2_items)
    fin2_pool_ids = {
        ctx.task_id_of(i)
        for i in fin2_items
        if (i.get(ctx.config.app.fields.claimable) is True) or not has_flag
    }
    if pool_task_id in fin2_pool_ids:
        raise CaseFail("他人已认领的任务仍作为候选池项出现在其他候选人列表中")
    fin1_ids = [ctx.task_id_of(i) for i in ctx.todo_items("u_fin1")]
    if fin1_ids.count(pool_task_id) != 1:
        raise CaseFail(f"本人认领后任务重复出现 {fin1_ids.count(pool_task_id)} 次")
    return "池内可见性、他人认领隔离与本人去重均正确"


def c3_actions_from_engine(ctx: CaseContext) -> str:
    """C3：返回动作 == 引擎 available_actions − hidden_actions；空集如实为空。"""
    hidden = set(ctx.config.hidden_actions)
    ctx.start_main()
    _, pool_id = ctx.start_pool()
    checked = 0

    def _check_user_items(user: str, expected_ids: set[str]) -> int:
        items = ctx.todo_items(user)
        by_id = {ctx.task_id_of(i): i for i in items}
        missing = sorted(expected_ids - set(by_id))
        if missing:
            raise CaseFail(f"引擎有而宿主列表缺任务：{missing}")
        count = 0
        for tid in sorted(expected_ids):
            if tid not in by_id:
                continue
            item = by_id[tid]
            host_actions = set(_actions_of(ctx, item))  # unavailable 向上传播
            gt = ctx.oracle.get_task(tid)
            oracle_rows = ctx.oracle.list_tasks(instance_id=str(gt["instance_id"]) if gt else "")
            oracle_task = next((t for t in oracle_rows if str(t["id"]) == tid), None)
            expected = (set(oracle_task["available_actions"]) if oracle_task else set()) - hidden
            if host_actions != expected:
                raise CaseFail(
                    f"任务 {tid} 动作表不一致：宿主 {sorted(host_actions)} != "
                    f"引擎-隐藏 {sorted(expected)}"
                )
            count += 1
        return count

    bob_items = ctx.todo_items("u_bob")
    bob_expected = {ctx.task_id_of(i) for i in bob_items}
    checked += _check_user_items("u_bob", bob_expected)
    # 池任务 claim-only 动作表核对（在任一能看到该池任务的候选人列表里找）
    for candidate in ("u_fin1", "u_fin2"):
        items = ctx.todo_items(candidate)
        if pool_id in {ctx.task_id_of(i) for i in items}:
            checked += _check_user_items(candidate, {pool_id})
            break
    # 咨询软挂起后动作表收敛为空集（引擎事实）
    if ctx.has_route("act"):
        fresh = ctx.start_main()
        target_id = fresh.task_id
        r = ctx.act(target_id, "consult", fresh.user, {"users": ["u_ceo"]})
        if 200 <= r.status < 400:
            items_after = ctx.todo_items(fresh.user)
            match = next((i for i in items_after if ctx.task_id_of(i) == target_id), None)
            if match is not None:
                host_actions = set(_actions_of(ctx, match))
                rows = ctx.oracle.list_tasks(instance_id=fresh.instance_id)
                eng = next((t for t in rows if str(t["id"]) == target_id), None)
                expected = (set(eng["available_actions"]) if eng else set()) - hidden
                if host_actions != expected or (not expected and host_actions):
                    raise CaseFail(
                        f"咨询持有中主任务动作表未如实收敛：宿主 {sorted(host_actions)} "
                        f"!= 引擎 {sorted(expected)}"
                    )
    return f"动作表与引擎事实一致（核对 {checked} 项 + 咨询持有收敛）"


def c10_frozen_empty_actions(ctx: CaseContext) -> str:
    """C10：冻结态（paused / suspended）待办不 500、在列表中，且动作为空（若有 actions 字段）。"""
    paused_iid = ctx.track(ctx.oracle.start("__conformance_simple", start_user="u_zhang"))
    ctx.oracle.pause(paused_iid)

    susp_iid = ctx.track(ctx.oracle.start("__conformance_gap", start_user="u_zhang"))
    susp_tasks = ctx.oracle.list_tasks(instance_id=susp_iid)
    if not susp_tasks:
        raise CaseUnavailable("故障触发节点前置任务未产生，world 不完整")
    try:
        ctx.oracle.complete_task(
            str(susp_tasks[0]["id"]), str(susp_tasks[0]["assignee"]), "触发故障"
        )
    except OracleCapabilityError as exc:
        raise CaseUnavailable(str(exc)) from exc
    except Exception:
        # 公式故障落成 Incident 的同时向调用方抛 EngineExecutionError——随后核对状态确为 suspended
        pass

    for label, iid in (("paused", paused_iid), ("suspended", susp_iid)):
        state = ctx.oracle.instance_state(iid)
        oracle_rows = ctx.oracle.list_tasks(instance_id=iid)
        if state != label or not oracle_rows:
            raise CaseFail(f"oracle 未造出 {label} 冻结态待办：state={state}")
        user = str(oracle_rows[0]["assignee"] or "u_bob")
        items = ctx.todo_items(user)
        by_id = {ctx.task_id_of(i): i for i in items}
        if not by_id:
            raise CaseFail(f"{label} 实例的待办未出现在宿主列表（HTTP 已通，但列表为空）")
        for row in oracle_rows:
            tid = str(row["id"])
            item = by_id.get(tid)
            if item is None:
                raise CaseFail(f"{label} 实例任务 {tid} 未出现在办理人 {user} 的待办中")
            if ctx.config.app.fields.actions in item:
                acts = item[ctx.config.app.fields.actions]
                if acts:
                    raise CaseFail(f"{label} 实例任务 {tid} 动作表非空：{acts}")
    return "paused 与 suspended 两种冻结态在宿主待办中均 2xx 且动作收敛为空"


def c11_simulated_isolated(ctx: CaseContext) -> str:
    """C11：模拟实例任务不进宿主待办列表。"""
    try:
        iid = ctx.track(
            ctx.oracle.start("__conformance_simple", start_user="u_zhang", simulated=True)
        )
        sim_rows = ctx.oracle.list_tasks(instance_id=iid, include_simulated=True)
    except OracleCapabilityError as exc:
        raise CaseUnavailable(str(exc)) from exc
    sim_ids = {str(row["id"]) for row in sim_rows}
    if not sim_ids:
        raise CaseFail("simulated=True 启动后引擎查不到模拟任务（world 或引擎异常）")
    items = ctx.todo_items("u_bob")
    leaked = sorted(sim_ids & {ctx.task_id_of(i) for i in items})
    if leaked:
        raise CaseFail(f"模拟实例任务泄漏进正式待办列表：{leaked}")
    return f"模拟任务（{len(sim_ids)} 条）均未进入宿主待办"


def c14_surface_same_source(ctx: CaseContext) -> str:
    """C14：HTML 面与 JSON 面同源（SSR 比 task id 集；SPA 壳比是否消费同一 todos 端点）。"""
    ctx.require_route("page")
    ctx.start_main()
    user = "u_bob"
    items = ctx.todo_items(user)
    json_ids = {ctx.task_id_of(i) for i in items}
    reply = ctx.client.call("page", user)
    if reply.status >= 400 or not reply.text:
        raise CaseFail(f"GET HTML 面失败：HTTP {reply.status}")
    html = reply.text
    present = {tid for tid in json_ids if tid in html}
    if present:
        if present != json_ids:
            missing = sorted(json_ids - present)
            raise CaseFail(f"HTML 面只渲染了部分任务（task id 集不等）：缺 {missing}")
        return f"SSR 页面 task id 集与 JSON 面完全一致（{len(present)} 个）"
    todos_route = ctx.config.app.routes["todos"].path
    if todos_route and todos_route in html:
        return f"SPA 壳页面数据来源指向同一 JSON 端点（{todos_route}），无第二套数据源"
    raise CaseFail(f"HTML 既不含任务 id 也未引用 todos 端点 {todos_route}（疑似两套数据源）")


TODO_CASES = [
    CaseSpec("todo.filter_by_user", "C1 待办按登录人过滤", c1_filter_by_user),
    CaseSpec("todo.pool_only_unclaimed", "C2 候选池只含未认领任务", c2_pool_only_unclaimed),
    CaseSpec("actions.from_engine", "C3 动作来自引擎 available_actions", c3_actions_from_engine),
    CaseSpec("frozen.empty_actions", "C10 冻结态动作表为空且不 500", c10_frozen_empty_actions),
    CaseSpec("simulated.isolated", "C11 模拟实例隔离", c11_simulated_isolated),
    CaseSpec("surface.same_source", "C14 HTML/JSON 同源", c14_surface_same_source),
]
