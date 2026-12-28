"""包版本多源守卫：flowork.__version__ / pyproject / designer 包与锁不得漂移。

三处各硬编码一份——改其一不改其二，发布物与运行时口径分叉。
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import flowork

_ROOT = Path(__file__).resolve().parent.parent
_PYPROJECT = _ROOT / "pyproject.toml"
_DESIGNER = _ROOT / "designer"


def test_package_version_matches_pyproject():
    project_version = tomllib.loads(_PYPROJECT.read_text())["project"]["version"]
    assert flowork.__version__ == project_version, (
        f"flowork/__init__.py 的 __version__（{flowork.__version__}）与 "
        f"pyproject.toml 的 project.version（{project_version}）漂移"
    )


def test_designer_versions_match_package():
    """designer/package.json 与 package-lock 三处版本一致且跟随引擎（review X8）。"""
    package = json.loads((_DESIGNER / "package.json").read_text())
    lock = json.loads((_DESIGNER / "package-lock.json").read_text())
    assert package["version"] == flowork.__version__
    assert lock["version"] == package["version"], "package-lock 顶层版本漂移"
    assert lock["packages"][""]["version"] == package["version"], "package-lock 包条目版本漂移"
