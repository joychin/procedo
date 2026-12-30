"""pytest 入口 fixture（``pytest --pyargs procedo.contrib.conformance``）。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from procedo.contrib.conformance.config import load_config
from procedo.contrib.conformance.runner import ConformanceReport, run_conformance


@pytest.fixture(scope="session")
def conformance_report() -> ConformanceReport:
    cfg_path = os.environ.get("PROCEDO_CONFORMANCE_CONFIG")
    path = Path(cfg_path) if cfg_path else Path.cwd() / "procedo-conformance.json"
    if not path.is_file():
        pytest.fail(
            f"找不到 conformance 配置文件：{path}。"
            "设环境变量 PROCEDO_CONFORMANCE_CONFIG 或在当前目录放 procedo-conformance.json。"
        )
    return run_conformance(load_config(path))
