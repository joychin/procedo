"""判例基础设施：CaseContext（场景供给 + 清理台账）与判例结果模型。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from procedo.contrib.conformance.config import ConformanceConfig
from procedo.contrib.conformance.oracle import Oracle
from procedo.contrib.conformance.transport import HostClient, Reply

__all__ = [
    "CaseContext",
    "CaseFail",
    "CaseResult",
    "CaseSpec",
    "CaseUnavailable",
    "same_person",
]


def same_person(left: str, right: str) -> bool:
    return left.removeprefix("user:") == right.removeprefix("user:")


class CaseFail(AssertionError):
    """判例失败（宿主不符合契约）。"""


class CaseUnavailable(RuntimeError):
    """判例无法判定（宿主未提供对应路由 / 形状 / oracle 面）——非宿主违约本身。"""


@dataclass
class CaseSpec:
    """一条判例定义：id 是 waiver 的键，family 用于报告分组。"""

    id: str
    title: str
    run: Callable[[CaseContext], str]


@dataclass
class CaseResult:
    id: str
    title: str
    status: str  # pass / fail / skip
    detail: str = ""
    skip_reason: str = ""  # waived / unavailable / ""
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "skip_reason": self.skip_reason,
            "duration_ms": round(self.duration_ms, 2),
        }


@dataclass
class Started:
    instance_id: str
    task_id: str
    user: str
    activity: str


@dataclass
class CaseContext:
    config: ConformanceConfig
    client: HostClient
    oracle: Oracle
    world_dir: Path
    cleanup_ids: list[str] = field(default_factory=list)

    def track(self, instance_id: str) -> str:
        self.cleanup_ids.append(instance_id)
        return instance_id

    def has_route(self, key: str) -> bool:
        return key in self.config.app.routes

    def require_route(self, key: str) -> None:
        if not self.has_route(key):
            raise CaseUnavailable(
                f"未配置 app.routes.{key}（缺省即未覆盖，须显式 waiver 才不计失败）"
            )

    def _field(self, item: dict[str, Any], key: str) -> Any:
        return item.get(getattr(self.config.app.fields, key))

    def task_id_of(self, item: dict[str, Any]) -> str:
        value = self._field(item, "task_id")
        if not value:
            raise CaseFail(f"待办项缺少 task_id 字段（{self.config.app.fields.task_id}）：{item}")
        return str(value)

    def todo_items(self, user: str) -> list[dict[str, Any]]:
        self.require_route("todos")
        reply = self.client.call("todos", user)
        items = self.client.todo_items(reply)
        if items is None:
            raise CaseFail(f"获取待办失败 user={user}：HTTP {reply.status} {reply.text[:160]}")
        return items

    def act(
        self,
        task_id: str,
        action: str,
        user: str,
        body: dict[str, Any] | None = None,
    ) -> Reply:
        self.require_route("act")
        payload: dict[str, Any] = {"actor": user, "comment": ""}
        if body:
            payload.update(body)
        return self.client.call("act", user, json_body=payload, task_id=task_id, action=action)

    def oracle_tasks(self, instance_id: str) -> list[dict[str, Any]]:
        return self.oracle.list_tasks(instance_id=instance_id)

    def _start_host(self) -> Started:
        hs = self.config.world.host_start
        reply = self.client.send(hs.route.method, hs.route.path, user=hs.actor, json_body=hs.body)
        iid = None
        if isinstance(reply.body, dict):
            iid = reply.body.get(self.config.app.fields.instance_id)
        if reply.status >= 400 or not iid:
            raise CaseFail(
                f"宿主发起端点失败（world.start=host）：HTTP {reply.status} {reply.text[:160]}"
            )
        self.track(str(iid))
        pending = self.oracle_tasks(str(iid))
        if not pending:
            raise CaseFail(f"宿主发起后引擎无待办：instance_id={iid}")
        task = pending[0]
        return Started(
            instance_id=str(iid),
            task_id=str(task["id"]),
            user=str(task.get("assignee") or ""),
            activity=str(task.get("activity_code") or ""),
        )

    def start_main(self, *, start_user: str = "u_zhang") -> Started:
        """主场景实例：world.start=host 走宿主发起端点，否则套件用引擎起 world 主流程。"""
        if self.config.world.start == "host":
            started = self._start_host()
            # 宿主发起首节点即使指派给发起人本人，也照样取首个待办
            return started
        iid = self.track(self.oracle.start("__conformance_simple", start_user=start_user))
        pending = self.oracle_tasks(iid)
        review = next((t for t in pending if t.get("activity_code") == "review"), None) or (
            pending[0] if pending else None
        )
        if review is None:
            raise CaseUnavailable("world 主流程未产生待办（请检查 world 是否已 deploy）")
        return Started(
            instance_id=iid,
            task_id=str(review["id"]),
            user=str(review.get("assignee") or ""),
            activity=str(review.get("activity_code") or ""),
        )

    def start_pool(self, *, start_user: str = "u_zhang") -> tuple[str, str]:
        """起 world 候选池流程，返回 (instance_id, pool_task_id)。"""
        iid = self.track(self.oracle.start("__conformance_pool", start_user=start_user))
        pending = self.oracle_tasks(iid)
        if not pending:
            raise CaseUnavailable("world 候选池流程未产生待办")
        return iid, str(pending[0]["id"])

    def pick_other_user(self, assignee: str) -> str:
        for candidate in ("u_zhang", "u_ceo", "u_fin1"):
            if not same_person(candidate, assignee):
                return candidate
        raise CaseFail("找不到非办理人的测试用户")
