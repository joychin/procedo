"""EngineOracle：直接经 ProcessEngine 取真值（db / python 两档）。"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from procedo.api import (
    EngineConfig,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition_file,
)
from procedo.contrib import cel_vocabulary
from procedo.contrib.conformance.oracle_base import Oracle


def _dump(value: Any) -> dict[str, Any]:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return dict(value)
    return dict(vars(value))


class EngineOracle(Oracle):
    """直接经 ``ProcessEngine`` 取真值（db / python 两档共用）。"""

    def __init__(self, engine: ProcessEngine, *, owns_engine: bool = True) -> None:
        self.engine = engine
        self._owns = owns_engine

    @classmethod
    def for_db(cls, db_file: str, world_dir: Path) -> EngineOracle:
        org = StaticOrgDirectory.from_yaml(world_dir / "org.yaml")
        engine = ProcessEngine(
            EngineConfig(db_file=db_file, org=org, expression_functions=cel_vocabulary(org))
        )
        return cls(engine, owns_engine=True)

    def deploy_world(self, world_dir: Path) -> list[str]:
        codes: list[str] = []
        for path in sorted((world_dir / "flows").glob("*.json")):
            spec = load_definition_file(path, create_registry())
            self.engine.repository.deploy(spec, published_by="conformance")
            codes.append(spec.code)
        return codes

    def list_tasks(self, **filters: Any) -> list[dict[str, Any]]:
        allowed = {
            k: v
            for k, v in filters.items()
            if k in ("instance_id", "assignee", "candidate", "state", "limit", "include_simulated")
            and v is not None
        }
        rows = self.engine.task.list_tasks(**allowed)
        return [_dump(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        row = self.engine.task.get_task(task_id)
        return _dump(row) if row is not None else None

    def start(
        self,
        code: str,
        *,
        start_user: str,
        variables: dict[str, Any] | None = None,
        simulated: bool = False,
    ) -> str:
        return self.engine.runtime.start_process(
            code, start_user=start_user, variables=variables, simulated=simulated
        )

    def history(
        self,
        *,
        instance_id: str | None = None,
        assignee: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.engine.history.task_history(
            instance_id=instance_id, assignee=assignee, limit=limit
        )
        return [_dump(row) for row in rows]

    def routes(self, instance_id: str) -> list[dict[str, Any]]:
        return [_dump(row) for row in self.engine.history.route_decisions(instance_id)]

    def events(self, instance_id: str) -> list[dict[str, Any]]:
        return [
            _dump(row) for row in self.engine.history.events(instance_id=instance_id, limit=None)
        ]

    def variables(self, instance_id: str) -> dict[str, Any]:
        return self.engine.runtime.variables_of(instance_id)

    def tokens(self, instance_id: str) -> list[dict[str, Any]]:
        return [_dump(row) for row in self.engine.history.tokens(instance_id)]

    def instance_state(self, instance_id: str) -> str:
        return str(self.engine.runtime.get_instance(instance_id).state)

    def pause(self, instance_id: str) -> None:
        self.engine.runtime.pause_process(instance_id, actor="conformance")

    def resume(self, instance_id: str) -> None:
        self.engine.runtime.resume_process(instance_id, actor="conformance")

    def complete_task(self, task_id: str, actor: str, comment: str = "") -> None:
        self.engine.task.complete(task_id, actor, comment=comment)

    def cleanup_instance(self, instance_id: str) -> None:
        """先终止未结算实例，再删除运行时数据（best-effort 由调用方兜底）。"""
        try:
            if self.instance_state(instance_id) not in (
                "completed",
                "terminated",
                "cancelled",
                "failed",
            ):
                self.engine.runtime.terminate_process(
                    instance_id, actor="conformance", reason="conformance 收尾"
                )
        except ProcedoError:
            pass
        self.engine.task.remove_instance(instance_id, actor="conformance")

    def purge_world(self, codes: list[str]) -> None:
        for code in codes:
            with contextlib.suppress(ProcedoError):
                self.engine.repository.purge(code, actor="conformance", force=True)

    def close(self) -> None:
        if self._owns:
            self.engine.close()
