"""conformance 可执行契约套件（进 wheel；``procedo[conformance]`` 提供 pytest 入口）。"""

from __future__ import annotations

from procedo.contrib.conformance.config import ConformanceConfig, load_config
from procedo.contrib.conformance.coverage import verify_world_coverage
from procedo.contrib.conformance.runner import CASES, ConformanceReport, run_conformance

REQUIRES_PROCEDO_API = "3.0"

__all__ = [
    "CASES",
    "REQUIRES_PROCEDO_API",
    "ConformanceConfig",
    "ConformanceReport",
    "load_config",
    "run_conformance",
    "verify_world_coverage",
]
