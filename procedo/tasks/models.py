"""任务/实例/事件的对外 DTO（工具友好：全 typed，供四服务与未来 MCP 工具直接使用）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TaskInfo(BaseModel):
    """一条待办任务。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    instance_id: str
    token_id: str
    activity_code: str
    name: str
    assignee: str
    task_type: str = "approval"
    state: str = "ready"
    context_payload: dict[str, Any] = {}
    priority: int = 50  # 0–100，小→大＝低→高
    due_at: datetime | None = None  # 首条 deadline 到期时刻（无超时配置为 None）
    created_at: datetime | None = None
    # 服务端算完的可用动作清单（实例态×状态×类型×认领态；实例冻结态＝空集，
    # 与入口守卫同判据。谁能做归宿主权限）。
    # 主流引擎均不下发此面——AI/前端拿到任务即知能做什么。
    available_actions: list[str] = []


class TaskHistoryInfo(TaskInfo):
    """一条已办记录（append-only）。id 为历史行 ID，task_id 为原任务 ID。"""

    task_id: str = ""
    outcome: str = ""
    comment: str = ""
    acted_by: str = ""
    cause_token_id: str | None = None
    actor_context: dict[str, Any] = {}  # 身份快照


class TaskCompleteResult(BaseModel):
    """complete/reject 的返回：结果 + 下一步可办任务（行动提示式返回）。

    从 task_service 迁入 models（reject_flow 拆分需要，避免 engine↔tasks 循环导入）。
    """

    model_config = ConfigDict(extra="forbid")

    task_id: str
    outcome: str
    instance_state: str
    next_tasks: list[TaskInfo] = []


class InstanceInfo(BaseModel):
    """流程实例概要。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    definition_code: str
    definition_major: int
    definition_revision: int
    business_key: str | None = None
    state: str
    start_user: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    parent_id: str | None = None
    simulated: bool = False  # 模拟实例标记（查询面默认隔离）


class FlowResult(BaseModel):
    """流程响应结果信封（流程响应契约）：实例 result 列的形状。

    ``outcome`` 是业务成败（流程状态恒为 completed——与引擎级 failed 分开，
    业务被拒不触发运维告警）；``code``/``message`` 是给调用方/人看的响应码与
    描述（流程级默认 success→"0"/"success"、failure→"1"/"failure"，结束节点可
    覆盖）；``data`` 是响应契约 ``mappings`` 求值出的输出数据（按 ``schema`` 校验）。
    """

    model_config = ConfigDict(extra="forbid")

    outcome: str = "success"
    code: str = "0"
    message: str = "success"
    data: dict[str, Any] = {}


class InstanceResult(BaseModel):
    """发起/查询实例的同步调用视图：状态 + 结果信封（未完成时 result 为 None）。"""

    model_config = ConfigDict(extra="forbid")

    instance_id: str
    state: str
    result: FlowResult | None = None


class EventInfo(BaseModel):
    """一条领域事件（outbox）。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    event_name: str
    instance_id: str | None = None
    payload: dict[str, Any] = {}
    occurred_at: datetime | None = None


class TokenInfo(BaseModel):
    """一条令牌（流转轨迹的骨架）。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    token_no: int
    activity_code: str
    source_activity_code: str | None = None
    state: str
    item_count: int = 0
    approve_count: int = 0
    disapprove_count: int = 0
    reject_flag: bool = False
    approval_exit: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None


class RouteDecisionInfo(BaseModel):
    """一条路由决策审计：当时为什么走这条边。

    edges 逐条件边记录公式与结果（true/false/no_fact 查无跳过）；selected 为
    最终激活的连线；snapshot 钉住求值时刻关键取值（now/prev_task/node() 引用值）。
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    instance_id: str
    token_id: str | None = None
    source_activity: str = ""
    mode: str = "all_match"
    edges: list[dict[str, Any]] = []
    selected: list[str] = []
    snapshot: dict[str, Any] = {}
    created_at: datetime | None = None


class AnticipateResult(BaseModel):
    """anticipate 只读预判：照此提交后节点是否出、实例是否完。

    instance_complete 以**当前变量值**近似路由（提交 output 可能改写条件分支）；
    纯读：不落库、不改任何状态。
    """

    model_config = ConfigDict(extra="forbid")

    node_exit: bool
    instance_complete: bool
