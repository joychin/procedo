"""REST /v2 tasks 面：search + 七动作 + anticipate。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request

from flowork.api import (
    AnticipateResult,
    ProcessEngine,
    TaskCompleteResult,
    TaskHistoryInfo,
    TaskInfo,
)
from flowork.contrib.rest._common import (
    ACTOR_HEADER,
    RestRequestError,
    actor_of,
    datetime_of,
    dict_of,
    dump,
    int_or_none,
    page_payload,
    page_request,
    str_list,
    str_or_none,
    text_of,
)
from flowork.contrib.rest._responses import CursorPage, TaskAck

__all__ = ["register_task_routes"]


def _claimant(request: Request, body: dict[str, Any]) -> str:
    """认领人：与全站 actor_of 同一优先级——body.actor > X-Flowork-Actor 头 > body.user。

    body.user 是 claim/unclaim 的历史写法（兼容保留）；三者全缺 422 指路。
    """
    actor = str_or_none(body.get("actor"), "body.actor")
    legacy_user = str_or_none(body.get("user"), "body.user")
    user = actor or request.headers.get(ACTOR_HEADER) or legacy_user
    if not user:
        raise RestRequestError(
            f"未识别认领人：请传 {ACTOR_HEADER} 头或 body.actor（兼容字段 body.user 亦可）"
        )
    return user


# list_tasks 的 state 词表（None=全部）：拼错即 422，不静默空列表。
# 只剩 ready——任务终态（完成/驳回/取消/代投）时行从待办表删除入
# wf_task_history，「state=completed/cancelled」恒空集曾是死档位；
# 已办查询走 /v2/tasks/history/search（2026-10-24 对打修复批）。
_TASK_STATES = ("ready",)


def register_task_routes(app: FastAPI, engine: ProcessEngine) -> None:
    task = engine.task

    @app.post("/v2/tasks/search", response_model=CursorPage[TaskInfo])
    def tasks_search(body: dict[str, Any]) -> dict[str, Any]:
        flt = dict_of(body.get("filter"), "filter")
        instance_id = str_or_none(flt.get("instance_id"), "filter.instance_id")
        assignee = str_or_none(flt.get("assignee"), "filter.assignee")
        candidate = str_or_none(flt.get("candidate"), "filter.candidate")
        state = flt.get("state", "ready")
        if state is not None and state not in _TASK_STATES:
            # 修前拼错静默空列表（AI 误判「无待办」——MCP 面修过同类，REST 补齐）
            raise RestRequestError(
                f"filter.state 不合法：{state!r}（可选 {', '.join(_TASK_STATES)} 或 null；"
                "已办查询走 POST /v2/tasks/history/search）"
            )
        # 三过滤维（spec §12 扩参开放，2026-12-28）：流程编码/优先级精确值/到期上限
        priority = int_or_none(flt.get("priority"), "filter.priority")
        if priority is not None and not 0 <= priority <= 100:
            raise RestRequestError("filter.priority 越界（0~100）")
        rows = task.list_tasks(
            instance_id=instance_id,
            assignee=assignee,
            candidate=candidate,
            state=state,
            flow_code=str_or_none(flt.get("flow_code"), "filter.flow_code"),
            priority=priority,
            due_before=datetime_of(flt.get("due_before"), "filter.due_before"),
        )
        offset, limit = page_request(body.get("page"))
        return page_payload([dump(row) for row in rows], offset, limit)

    @app.post("/v2/tasks/history/search", response_model=CursorPage[TaskHistoryInfo])
    def tasks_history_search(body: dict[str, Any]) -> dict[str, Any]:
        """已办查询（wf_task_history 全量行：outcome/acted_by/actor_context）。

        待办表只放活任务（终态行即删入历史），「我办过的单」从这里查。
        """
        flt = dict_of(body.get("filter"), "filter")
        offset, limit = page_request(body.get("page"))
        # 取 offset+limit+1：内核默认 limit=200 会硬顶（全仓 review 2026-12-28 B13），
        # 且分页必须由本层切片（内核 task_history 无 offset）
        rows = engine.history.task_history(
            instance_id=str_or_none(flt.get("instance_id"), "filter.instance_id"),
            assignee=str_or_none(flt.get("assignee"), "filter.assignee"),
            limit=offset + limit + 1,
        )
        return page_payload([dump(row) for row in rows], offset, limit)

    @app.post("/v2/tasks/{task_id}/claim", response_model=TaskInfo)
    def claim(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        return dump(task.claim(task_id, _claimant(request, body)))

    @app.post("/v2/tasks/{task_id}/unclaim", response_model=TaskInfo)
    def unclaim(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        return dump(task.unclaim(task_id, _claimant(request, body)))

    @app.post("/v2/tasks/{task_id}/complete", response_model=TaskCompleteResult)
    def complete(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        variables = body.get("variables")
        if variables is not None and not isinstance(variables, dict):
            # 修前非 dict 静默丢弃——任务照常办结、变量无声丢失（MCP 已 422 同款）
            raise RestRequestError("body.variables 须为对象（{name: value}）")
        return dump(
            task.complete(
                task_id,
                actor_of(request, body),
                comment=text_of(body.get("comment"), "body.comment"),
                variables=variables,
                # 形状守卫（2026-12-28 修复后复查 S2/S3）：修前对象直推 SQL 裸 500、
                # 数字被静默收下当幂等键
                idempotency_key=str_or_none(body.get("idempotency_key"), "body.idempotency_key"),
            )
        )

    @app.post("/v2/tasks/{task_id}/reject", response_model=TaskCompleteResult)
    def reject(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        variables = body.get("variables")
        if variables is not None and not isinstance(variables, dict):
            raise RestRequestError("body.variables 须为对象（{name: value}）")
        return dump(
            task.reject(
                task_id,
                actor_of(request, body),
                comment=text_of(body.get("comment"), "body.comment"),
                target=str_or_none(body.get("target"), "body.target"),
                variables=variables,
            )
        )

    @app.post("/v2/tasks/{task_id}/transfer", response_model=TaskInfo)
    def transfer(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        # 修前 str() 强转：to_user 传对象会 200 并把办理人落库成 "{'dept': 'x'}"
        to_user = str_or_none(body.get("to_user"), "body.to_user") or ""
        if not to_user:
            # 缺 to_user 曾 200 成功并产出 assignee="" 且无候选关联的
            # 孤儿任务（claim/unclaim/complete 全路被拒、无故障单）——入口拦 422
            raise RestRequestError("body.to_user 必填（转办目标裸 id）")
        return dump(
            task.transfer(
                task_id,
                to_user,
                actor_of(request, body),
                comment=text_of(body.get("comment"), "body.comment"),
            )
        )

    @app.post("/v2/tasks/{task_id}/assist", response_model=list[TaskInfo])
    def assist(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        users = str_list(body.get("users"), "body.users")
        rows = task.assist(
            task_id,
            users,
            actor_of(request, body),
            comment=text_of(body.get("comment"), "body.comment"),
        )
        return [dump(row) for row in rows]

    @app.post("/v2/tasks/{task_id}/complete_assist", response_model=TaskAck)
    def complete_assist(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        task.complete_assist(
            task_id,
            actor_of(request, body),
            comment=text_of(body.get("comment"), "body.comment"),
        )
        return {"task_id": task_id, "completed": True}

    @app.post("/v2/tasks/{task_id}/anticipate", response_model=AnticipateResult)
    def anticipate(task_id: str, body: dict[str, Any]) -> Any:
        outcome = str_or_none(body.get("outcome"), "body.outcome") or "agree"
        if outcome not in ("agree", "reject"):
            raise RestRequestError("body.outcome 不合法：可选 agree/reject 或 null")
        return dump(task.anticipate(task_id, outcome=outcome))

    @app.post("/v2/tasks/{task_id}/consult", response_model=list[TaskInfo])
    def consult(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        users = str_list(body.get("users"), "body.users")
        rows = task.consult(
            task_id,
            users,
            actor_of(request, body),
            comment=text_of(body.get("comment"), "body.comment"),
        )
        return [dump(row) for row in rows]

    @app.post("/v2/tasks/{task_id}/complete_consult", response_model=TaskAck)
    def complete_consult(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        # opinion 词表在路由层收敛（修前 str() 强转：123 被包成 "123" 落 409）
        opinion = str_or_none(body.get("opinion"), "body.opinion") or "agree"
        if opinion not in ("agree", "reject"):
            raise RestRequestError("body.opinion 不合法：可选 agree/reject 或 null")
        task.complete_consult(
            task_id,
            actor_of(request, body),
            opinion=opinion,
            comment=text_of(body.get("comment"), "body.comment"),
        )
        return {"task_id": task_id, "completed": True}

    @app.post("/v2/tasks/{task_id}/add_countersigner", response_model=list[TaskInfo])
    def add_countersigner(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        users = str_list(body.get("users"), "body.users")
        rows = task.add_countersigner(
            task_id,
            users,
            actor_of(request, body),
            comment=text_of(body.get("comment"), "body.comment"),
        )
        return [dump(row) for row in rows]

    @app.post("/v2/tasks/{task_id}/withdraw", response_model=TaskInfo)
    def withdraw(request: Request, task_id: str, body: dict[str, Any]) -> Any:
        return dump(
            task.withdraw(
                task_id,
                actor_of(request, body),
                comment=text_of(body.get("comment"), "body.comment"),
            )
        )
