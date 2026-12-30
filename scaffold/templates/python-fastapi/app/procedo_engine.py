"""引擎装配（E＝engine-owned）：org、CEL 词汇与 flows/*.json 部署。"""

from __future__ import annotations

import os
from pathlib import Path

from procedo.api import (
    EngineConfig,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition_file,
)
from procedo.contrib import cel_vocabulary

ROOT = Path(__file__).resolve().parents[1]


def project_root() -> Path:
    return ROOT


def default_db_file() -> str:
    raw = os.environ.get("APP_DB", "data/app.db")
    path = Path(raw)
    return str(path if path.is_absolute() else (ROOT / path).resolve())


def create_engine(db_file: str | Path | None = None) -> ProcessEngine:
    """创建并返回引擎；调用方负责 ``engine.close()``。"""
    db_str = str(db_file or default_db_file())
    if db_str and db_str != ":memory:":
        Path(db_str).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    org = StaticOrgDirectory.from_yaml(ROOT / "conformance" / "org.yaml")
    engine = ProcessEngine(
        EngineConfig(
            db_file=db_str,
            org=org,
            expression_functions=cel_vocabulary(org),
        )
    )
    registry = create_registry()
    for flow_file in sorted((ROOT / "flows").glob("*.json")):
        engine.repository.deploy(load_definition_file(flow_file, registry))
    return engine
