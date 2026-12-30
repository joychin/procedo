"""Oracle 协议与共用类型（拆出以避免 oracle.py 超 300 行红线）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

__all__ = ["Oracle", "OracleCapabilityError"]


class OracleCapabilityError(RuntimeError):
    """当前 oracle 模式不提供某项真值面（判例据此标 unavailable）。"""


class Oracle(Protocol):
    def deploy_world(self, world_dir: Path) -> list[str]: ...

    def list_tasks(self, **filters: Any) -> list[dict[str, Any]]: ...

    def get_task(self, task_id: str) -> dict[str, Any] | None: ...

    def start(
        self,
        code: str,
        *,
        start_user: str,
        variables: dict[str, Any] | None = None,
        simulated: bool = False,
    ) -> str: ...

    def history(
        self,
        *,
        instance_id: str | None = None,
        assignee: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]: ...

    def routes(self, instance_id: str) -> list[dict[str, Any]]: ...

    def events(self, instance_id: str) -> list[dict[str, Any]]: ...

    def variables(self, instance_id: str) -> dict[str, Any]: ...

    def tokens(self, instance_id: str) -> list[dict[str, Any]]: ...

    def instance_state(self, instance_id: str) -> str: ...

    def pause(self, instance_id: str) -> None: ...

    def resume(self, instance_id: str) -> None: ...

    def complete_task(self, task_id: str, actor: str, comment: str = "") -> None: ...

    def cleanup_instance(self, instance_id: str) -> None: ...

    def purge_world(self, codes: list[str]) -> None: ...

    def close(self) -> None: ...
