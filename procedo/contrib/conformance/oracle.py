"""Oracle 构造入口（db / python / rest 三档）。"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from procedo.api import ProcessEngine
from procedo.contrib.conformance.config import ConformanceConfig
from procedo.contrib.conformance.oracle_base import Oracle, OracleCapabilityError
from procedo.contrib.conformance.oracle_db import EngineOracle
from procedo.contrib.conformance.oracle_rest import RestOracle
from procedo.contrib.conformance.transport import Reply, Transport, UrllibTransport

__all__ = [
    "EngineOracle",
    "Oracle",
    "OracleCapabilityError",
    "RestOracle",
    "build_oracle",
]


def build_oracle(
    config: ConformanceConfig,
    world_dir: Path,
    transport: Transport | None = None,
) -> Oracle:
    """按 ``engine.mode`` 构造 oracle。``rest`` 模式直接打 base_url + /v2。"""
    oc = config.oracle
    if oc.mode == "db":
        return EngineOracle.for_db(oc.db_file, world_dir)
    if oc.mode == "python":
        if not oc.factory:
            raise ValueError("engine.mode=python 必须给 engine.factory（module:function）")
        module_name, sep, attr = oc.factory.partition(":")
        if not sep:
            module_name, _, attr = oc.factory.rpartition(".")
        factory: Callable[[], ProcessEngine] = getattr(importlib.import_module(module_name), attr)
        return EngineOracle(factory(), owns_engine=False)
    if oc.mode == "rest":
        base_url = config.app.base_url.rstrip("/")
        tr = transport or UrllibTransport()

        def send(
            method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str]
        ) -> Reply:
            return tr(method, base_url + path, {}, headers, body)

        return RestOracle(send)
    raise ValueError(f"未知 engine.mode: {oc.mode}")
