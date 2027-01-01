"""scaffold：脚手架命令（不含模板本身；模板随 sdist 分发）与 sdist 资产取用。"""

from __future__ import annotations

from procedo.contrib.scaffold.apply import apply_project
from procedo.contrib.scaffold.assets import FetchResult, fetch_sdist
from procedo.contrib.scaffold.core import check_project, create_project

REQUIRES_PROCEDO_API = "3.0"

__all__ = [
    "REQUIRES_PROCEDO_API",
    "FetchResult",
    "apply_project",
    "check_project",
    "create_project",
    "fetch_sdist",
]
