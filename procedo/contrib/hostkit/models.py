"""hostkit 出参模型（pydantic：宿主 ``model_dump(mode="json")`` 直接出 JSON）。

字段名与参考实现既有 JSON 形状对齐（``node`` / ``at`` / ``edges`` / ``selected``
等），改薄参考实现时不必改前端与契约测试。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

__all__ = [
    "ActionSpec",
    "CcItem",
    "Decision",
    "DoneItem",
    "EventItem",
    "EvidenceView",
    "HistoryItem",
    "RouteItem",
    "TodoItem",
]


class TodoItem(BaseModel):
    """一条待办（assigned 或 claimable）。"""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    instance_id: str
    activity_code: str
    name: str
    task_type: str
    assignee: str
    available_actions: list[str] = []
    claimable: bool = False  # True＝仍在候选池、需先认领
    priority: int = 50
    due_at: datetime | None = None
    created_at: datetime | None = None  # 任务到达时刻（列表展示时长/排序）
    # 实例侧事实（宿主列表直接展示，不必逐条再查实例）
    instance_state: str = ""  # running/completed/paused/suspended/terminated/cancelled/failed
    business_key: str = ""
    start_user: str = ""


class DoneItem(BaseModel):
    """一条已办（append-only 历史行）。"""

    model_config = ConfigDict(extra="forbid")

    history_id: str
    task_id: str
    instance_id: str
    activity_code: str
    name: str
    assignee: str
    task_type: str
    outcome: str
    comment: str = ""
    acted_by: str = ""
    at: datetime | None = None
    # 行级事实：审批类 + agree + 本人经办 + 该票未撤过。实例级（暂停/挂起/终态）
    # 仍由引擎 withdraw 拒绝——hostkit 不替引擎预判。
    withdrawable: bool = False
    # 实例侧事实（列表展示单号/发起人，不必逐条再查实例）
    business_key: str = ""
    start_user: str = ""


class CcItem(BaseModel):
    """一条传阅件（``cc_task`` 进入即生成的通知行；已读由宿主标记）。"""

    model_config = ConfigDict(extra="forbid")

    cc_id: str
    instance_id: str
    activity_code: str
    title: str
    recipient: str
    is_read: bool = False
    read_at: datetime | None = None
    created_at: datetime | None = None
    # 实例侧事实（列表展示单号/发起人）
    business_key: str = ""
    start_user: str = ""


class Decision(BaseModel):
    """越权判据结果（拒绝时带建议状态码，宿主直接用）。"""

    model_config = ConfigDict(extra="forbid")

    allowed: bool
    status: int | None = None
    reason: str = ""


class ActionSpec(BaseModel):
    """一个动作的标签与入参规格。

    ``requires``＝引擎必填的 step 键（缺了引擎会拒）；``policy``＝宿主策略必填
    （如驳回理由——SKILL 契约 4，引擎本身不要求）。两者分字段表达，别混。
    """

    model_config = ConfigDict(extra="forbid")

    action: str
    label: str
    group: Literal["work", "dispatch"]  # work＝出结果；dispatch＝转移办理权
    requires: list[str] = []
    policy: list[str] = []


class HistoryItem(BaseModel):
    """证据面·已办。"""

    model_config = ConfigDict(extra="forbid")

    node: str
    assignee: str
    outcome: str
    comment: str = ""
    at: str = ""
    task_id: str = ""
    acted_by: str = ""
    task_type: str = ""  # approval/assist/consult/…（表决行判定：approval + agree/reject）


class RouteItem(BaseModel):
    """证据面·路由决策（逐条件边 formula/result + 激活连线）。"""

    model_config = ConfigDict(extra="forbid")

    edges: list[dict[str, Any]] = []
    selected: list[str] = []
    at: str = ""  # 决策发生时刻（审计表「时刻」列）
    source: str = ""  # 来源节点编码（分支出边/接错路由的所在节点）
    mode: str = ""  # 路由模式（first_match / all_match / …）


class EventItem(BaseModel):
    """证据面·事件。"""

    model_config = ConfigDict(extra="forbid")

    name: str
    at: str = ""


class EvidenceView(BaseModel):
    """证据三面（已办 / 路由决策 / 事件）+ 实例状态。"""

    model_config = ConfigDict(extra="forbid")

    state: str
    task_history: list[HistoryItem] = []
    route_decisions: list[RouteItem] = []
    events: list[EventItem] = []
