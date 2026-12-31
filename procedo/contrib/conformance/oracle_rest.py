"""RestOracle：经 /v2 取真值；未暴露的面抛 OracleCapabilityError，不伪造。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from procedo.contrib.conformance.oracle_base import Oracle, OracleCapabilityError

__all__ = ["RestOracle"]


class RestOracle(Oracle):
    """``/v2`` 真值面（宿主挂 REST 示例（``examples/rest``）时用；未暴露面显式 unavailable）。"""

    def __init__(self, send: Any, *, base_path: str = "/v2") -> None:
        self._send = send  # Callable[[method, path, body, headers], Reply]
        self._base = base_path.rstrip("/")

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        reply = self._send("POST", self._base + path, body, {"Content-Type": "application/json"})
        if reply.status >= 400 or not isinstance(reply.body, dict):
            raise OracleCapabilityError(f"REST {path} 返回 {reply.status}：{reply.text[:160]}")
        return reply.body

    def deploy_world(self, world_dir: Path) -> list[str]:
        raise OracleCapabilityError(
            "engine.mode=rest 下请在宿主预部署 world/flows 后再运行（套件不自动部署定义）"
        )

    def list_tasks(self, **filters: Any) -> list[dict[str, Any]]:
        flt = {
            k: v
            for k, v in filters.items()
            if k in ("instance_id", "assignee", "candidate") and v is not None
        }
        out: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(20):
            page: dict[str, Any] = {"limit": 200}
            if cursor:
                page["cursor"] = cursor
            data = self._post("/tasks/search", {"filter": flt, "page": page})
            out.extend(item for item in data.get("items", []) if isinstance(item, dict))
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return out

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        for row in self.list_tasks():
            if row.get("id") == task_id or row.get("task_id") == task_id:
                return row
        return None

    def start(
        self,
        code: str,
        *,
        start_user: str,
        variables: dict[str, Any] | None = None,
        simulated: bool = False,
    ) -> str:
        if simulated:
            raise OracleCapabilityError("/v2 发起端点不支持 simulated=True")
        data = self._post(
            "/instances",
            {"code": code, "start_user": start_user, "variables": variables or {}},
        )
        return str(data["instance_id"])

    def history(
        self,
        *,
        instance_id: str | None = None,
        assignee: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        flt: dict[str, Any] = {}
        if instance_id is not None:
            flt["instance_id"] = instance_id
        if assignee is not None:
            flt["assignee"] = assignee
        data = self._post("/tasks/history/search", {"filter": flt, "page": {"limit": limit or 500}})
        return list(data.get("items", []))

    def routes(self, instance_id: str) -> list[dict[str, Any]]:
        raise OracleCapabilityError("/v2 未暴露 route_decisions 查询端点")

    def events(self, instance_id: str) -> list[dict[str, Any]]:
        data = self._post(
            "/events/search", {"filter": {"instance_id": instance_id}, "page": {"limit": 500}}
        )
        return list(data.get("items", []))

    def variables(self, instance_id: str) -> dict[str, Any]:
        reply = self._send("GET", f"{self._base}/instances/{instance_id}/variables", None, {})
        if reply.status >= 400 or not isinstance(reply.body, dict):
            raise OracleCapabilityError(f"GET variables 返回 {reply.status}")
        return reply.body

    def tokens(self, instance_id: str) -> list[dict[str, Any]]:
        raise OracleCapabilityError("/v2 未暴露 tokens 查询端点")

    def instance_state(self, instance_id: str) -> str:
        reply = self._send("GET", f"{self._base}/instances/{instance_id}", None, {})
        if reply.status >= 400 or not isinstance(reply.body, dict):
            raise OracleCapabilityError(f"GET instance 返回 {reply.status}")
        return str(reply.body.get("state"))

    def pause(self, instance_id: str) -> None:
        self._post(f"/instances/{instance_id}/pause", {})

    def resume(self, instance_id: str) -> None:
        self._post(f"/instances/{instance_id}/resume", {})

    def complete_task(self, task_id: str, actor: str, comment: str = "") -> None:
        self._post(f"/tasks/{task_id}/complete", {"actor": actor, "comment": comment})

    def cleanup_instance(self, instance_id: str) -> None:
        raise OracleCapabilityError("rest 模式不做 remove_instance 删除（防误删宿主数据）")

    def purge_world(self, codes: list[str]) -> None:
        return

    def close(self) -> None:
        return
