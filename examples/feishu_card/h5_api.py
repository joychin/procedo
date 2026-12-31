# procedo-reference: feishu_card@0.4.0
"""H5 JSON 视图逻辑（详情实例状态精确查询、动作参数透传办理），与 FastAPI 路由解耦。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from procedo.api import (
    KNOWN_TASK_ACTIONS,
    ProcedoError,
    ProcessEngine,
    dispatch_task_action,
)
from procedo.contrib import hostkit
from procedo.persistence.orm import TaskHistoryRow


def _instance_id_from_history(engine: ProcessEngine, task_id: str) -> str | None:
    """办结任务行已删除时，从只追加的 TaskHistory 反查该任务的实例 id。"""

    def _command(ctx: Any) -> str | None:
        return ctx.session.scalar(
            select(TaskHistoryRow.instance_id).where(TaskHistoryRow.task_id == task_id).limit(1)
        )

    result: str | None = engine.execute(_command)
    return result


def _instance_state_of(engine: ProcessEngine, instance_id: str | None) -> str:
    """按实例 id 精确查询实例状态；查不到返回 ``"unknown"``（绝不臆断 ``"finished"``）。"""
    if not instance_id:
        return "unknown"
    try:
        return str(engine.runtime.get_instance(instance_id).state)
    except ProcedoError:
        return "unknown"


def build_task_detail(engine: ProcessEngine, task_id: str) -> dict[str, Any]:
    task = engine.task.get_task(task_id)
    instance_id = (
        task.instance_id if task is not None else _instance_id_from_history(engine, task_id)
    )
    specs = hostkit.describe_actions(task.available_actions) if task is not None else []
    task_dict = (
        {
            "id": task.id,
            "instance_id": task.instance_id,
            "name": task.name,
            "activity_code": task.activity_code,
            "assignee": task.assignee,
            "available_actions": list(task.available_actions),
        }
        if task is not None
        else None
    )
    return {
        "task": task_dict,
        "actions": [s.model_dump(mode="json") for s in specs],
        "instance_state": _instance_state_of(engine, instance_id),
    }


def perform_task_action(
    engine: ProcessEngine,
    *,
    task_id: str,
    action: str,
    body: dict[str, Any],
    user: str,
) -> dict[str, Any]:
    if action not in KNOWN_TASK_ACTIONS:
        raise HTTPException(422, f"未知动作：{action}")
    task = engine.task.get_task(task_id)
    if task is None:
        raise HTTPException(404, "任务不存在或已办结")
    decision = hostkit.may_act(task, user, action)
    if not decision.allowed:
        raise HTTPException(decision.status or 403, decision.reason)
    comment = str(body.get("comment") or "").strip()
    if action == "reject" and not comment:
        raise HTTPException(422, "驳回必须填写理由")
    step = {
        "comment": comment,
        "variables": body.get("variables"),
        "target": body.get("target"),
        "to": body.get("to"),
        "users": body.get("users"),
        "opinion": body.get("opinion"),
    }
    dispatch_task_action(engine, task_id, action, actor=user, step=step)
    return {"ok": True}
