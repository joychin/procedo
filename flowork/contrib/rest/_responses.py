"""REST 响应模型（第三十二轮）：此前端点只有 ``dict[str, Any]`` 注解，
OpenAPI 里全是松散对象。这里集中声明复用形状——分页信封与简单回执；
业务对象（TaskInfo / InstanceInfo / TaskHistoryInfo / EventInfo /
TaskCompleteResult / AnticipateResult）直接复用 ``flowork.api`` 的 DTO。

自由形状响应（变量全集、流程定义 JSON、部署 verdict 的扩展字段、Job 领活
载荷）保持 dict：内容由宿主数据/定义驱动，硬建模会把 schema 变成谎。
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")

__all__ = [
    "CursorPage",
    "DeployAck",
    "IncidentAck",
    "InstanceAck",
    "InstanceCreated",
    "IssuesResponse",
    "JobStateAck",
    "JobsAck",
    "PublishAck",
    "RetireAck",
    "SignalReceipt",
    "TaskAck",
    "TotalPage",
]


class CursorPage(BaseModel, Generic[T]):
    """offset 游标分页（next_cursor 为 base64 的 "o:{offset}"）。"""

    items: list[T]
    next_cursor: str | None = None


class TotalPage(BaseModel, Generic[T]):
    """总数式分页（total/offset/limit）。"""

    items: list[T]
    total: int
    offset: int
    limit: int


class InstanceCreated(BaseModel):
    instance_id: str


class InstanceAck(BaseModel):
    instance_id: str
    action: str


class TaskAck(BaseModel):
    task_id: str
    completed: bool


class IncidentAck(BaseModel):
    incident_id: str
    action: str
    resolved: bool


class JobsAck(BaseModel):
    jobs: list[dict[str, Any]]


class JobStateAck(BaseModel):
    job_id: str
    state: str


class PublishAck(BaseModel):
    name: str
    matched: bool | None = None


class RetireAck(BaseModel):
    code: str
    retired: bool


class IssuesResponse(BaseModel):
    ok: bool
    issues: list[dict[str, Any]]


class DeployAck(BaseModel):
    """部署结果：code + 版本判定（字段随 verdict 演进，透传）+ WARNING 明细。"""

    model_config = ConfigDict(extra="allow")

    code: str
    warnings: list[dict[str, Any]]


class SignalReceipt(BaseModel):
    """实例级 signal 的签收凭证（与内核 receipt 同形）。"""

    model_config = ConfigDict(extra="allow")

    matched: bool
    instance_id: str
    node_id: str
    message_name: str
    duplicate: bool | None = None
    business_key: str | None = None
    definition_code: str | None = None
