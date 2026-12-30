"""hostkit：无头宿主助手（零路由、零会话、零状态）。

回收「引擎面知识」——待办 / 已办查询组合、动作标签与入参、越权判据、证据三面
聚合、错误 → HTTP 映射、IM 回执语义。宿主面（登录、单据表、页面、通知）**不在
此列**：那些必须迁就宿主，给源码而不是给包
（设计稿 docs/product/surrounding-delivery-design.md §1 两刀判据）。

停止条件：一旦需要「记住用户」或「决定下一步跳哪」就停——那是框架。

全部内核访问经 ``procedo.api``（tests/test_projection_surface.py 静态纪律）。
"""

from __future__ import annotations

from procedo.contrib.hostkit.actions import ACTION_SPECS, describe_actions, validate_hidden
from procedo.contrib.hostkit.cards import card_receipt
from procedo.contrib.hostkit.errors import http_status_for, problem_body
from procedo.contrib.hostkit.evidence import evidence
from procedo.contrib.hostkit.guard import may_act, same_person
from procedo.contrib.hostkit.models import (
    ActionSpec,
    CardReceipt,
    Decision,
    DoneItem,
    EventItem,
    EvidenceView,
    HistoryItem,
    RouteItem,
    TodoItem,
)
from procedo.contrib.hostkit.todos import done_list, todo_list

__all__ = [
    "ACTION_SPECS",
    "ActionSpec",
    "CardReceipt",
    "Decision",
    "DoneItem",
    "EventItem",
    "EvidenceView",
    "HistoryItem",
    "RouteItem",
    "TodoItem",
    "card_receipt",
    "describe_actions",
    "done_list",
    "evidence",
    "http_status_for",
    "may_act",
    "problem_body",
    "same_person",
    "todo_list",
    "validate_hidden",
]

REQUIRES_PROCEDO_API = "1"
