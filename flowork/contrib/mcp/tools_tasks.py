"""MCP 任务组工具：list_my_tasks / claim / complete / reject / anticipate（5 个）。"""

from __future__ import annotations

from typing import Any

from flowork.api import ProcessEngine
from flowork.contrib.mcp._args import (
    datetime_or_none,
    dict_or_none,
    int_or_none,
    text,
    text_or_none,
)
from flowork.contrib.mcp.catalog import McpToolError, ToolSpec, page_window, require_actor

__all__ = ["task_tools"]


def task_tools(engine: ProcessEngine) -> list[ToolSpec]:
    task = engine.task

    task_states = ("ready", "")

    def list_my_tasks(args: dict[str, Any]) -> Any:
        assignee = args.get("assignee")
        if not isinstance(assignee, str):
            # 空串是合法语义（未认领池过滤），非字符串才拒（review T2）
            raise McpToolError("assignee 必填（字符串；空串=未认领池）")
        instance_id = args.get("instance_id")
        if instance_id is not None and not isinstance(instance_id, str):
            raise McpToolError("instance_id 须为字符串或 null")
        candidate = args.get("candidate")
        if candidate is not None and not isinstance(candidate, str):
            raise McpToolError("candidate 须为字符串或 null")
        state = text_or_none(args, "state")
        state = "ready" if state is None else state
        if state not in task_states:
            # completed/cancelled 是恒空死档（终态行即删入历史表）——收窄并指路
            raise McpToolError(
                f"state 不合法：{state!r}（可选 ready；空串=全部）。"
                "已办查询走 REST /v2/tasks/history/search"
            )
        # 三过滤维（spec §12，2026-12-28 扩参）：流程编码/优先级精确值/到期上限
        priority = int_or_none(args, "priority")
        if priority is not None and not 0 <= priority <= 100:
            raise McpToolError(f"priority 越界（0~100）：{priority}")
        rows = task.list_tasks(
            instance_id=instance_id,
            assignee=assignee,
            candidate=candidate,
            state=state,
            flow_code=text_or_none(args, "flow_code"),
            priority=priority,
            due_before=datetime_or_none(args, "due_before"),
        )
        return page_window(args, [row.model_dump(mode="json") for row in rows])

    def claim_task(args: dict[str, Any]) -> Any:
        return task.claim(
            text(args, "task_id", required=True), text(args, "user", required=True)
        ).model_dump(mode="json")

    def complete_task(args: dict[str, Any]) -> Any:
        variables = dict_or_none(args, "variables")
        result = task.complete(
            text(args, "task_id", required=True),
            require_actor(args),
            comment=text(args, "comment"),
            variables=variables,
            idempotency_key=text_or_none(args, "idempotency_key"),
        )
        return result.model_dump(mode="json")

    def reject_task(args: dict[str, Any]) -> Any:
        result = task.reject(
            text(args, "task_id", required=True),
            require_actor(args),
            comment=text(args, "comment"),
            target=text_or_none(args, "target"),
            variables=dict_or_none(args, "variables"),
        )
        return result.model_dump(mode="json")

    def anticipate_task(args: dict[str, Any]) -> Any:
        outcome = text_or_none(args, "outcome") or "agree"
        if outcome not in ("agree", "reject"):
            raise McpToolError(f"outcome 不合法：{outcome!r}（可选 agree/reject）")
        return task.anticipate(text(args, "task_id", required=True), outcome=outcome).model_dump(
            mode="json"
        )

    return [
        ToolSpec(
            name="list_my_tasks",
            description="我的待办（assignee 必填；candidate=我可认领的候选池）",
            input_schema={
                "type": "object",
                "properties": {
                    "assignee": {"type": "string"},
                    "state": {
                        "type": "string",
                        "enum": ["ready", ""],
                        "description": "省略=ready；空串=全部（已办走 REST history）",
                    },
                    "candidate": {"type": "string"},
                    "instance_id": {"type": "string"},
                    "flow_code": {"type": "string", "description": "按流程定义编码过滤"},
                    "priority": {"type": "integer", "description": "优先级精确值 0~100"},
                    "due_before": {
                        "type": "string",
                        "description": "ISO 8601；只看首条时限不晚于该时刻的待办",
                    },
                    "limit": {"type": "integer", "description": "1~500，缺省 50"},
                    "offset": {"type": "integer", "description": "非负，缺省 0"},
                },
                "required": ["assignee"],
            },
            handler=list_my_tasks,
        ),
        ToolSpec(
            name="claim_task",
            description="候选人认领任务（assignee 置为本人）",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "user": {"type": "string"},
                },
                "required": ["task_id", "user"],
            },
            handler=claim_task,
        ),
        ToolSpec(
            name="complete_task",
            description="同意提交（幂等；返回行动提示 next_tasks）",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "actor": {"type": "string"},
                    "comment": {"type": "string"},
                    "variables": {"type": "object"},
                    "idempotency_key": {"type": "string"},
                },
                "required": ["task_id", "actor"],
            },
            handler=complete_task,
        ),
        ToolSpec(
            name="reject_task",
            description="驳回回退（显式目标 > reject_target > 来源节点）",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "actor": {"type": "string"},
                    "comment": {"type": "string"},
                    "target": {"type": "string"},
                    "variables": {"type": "object"},
                },
                "required": ["task_id", "actor"],
            },
            handler=reject_task,
        ),
        ToolSpec(
            name="anticipate_task",
            description="只读预判「照此提交后节点是否出、实例是否完」（不落库）",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "outcome": {"type": "string", "enum": ["agree", "reject"]},
                },
                "required": ["task_id"],
            },
            handler=anticipate_task,
        ),
    ]
