"""共享 fixtures 与测试环境守卫。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from procedo.runtime.registry import NodeRegistry, create_registry

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"

# 仓库根目录的本地库残留（设计器/示例运行产物）：带 WAL 的旧库会让并发/竞态类
# 测试随机红，曾误导排查（2026-12-28 全仓 review 挂账）。不代删（可能被别的
# 进程占用），启动即 fail-fast 指路；确要带着它们跑设 PROCEDO_TEST_ALLOW_ROOT_DB=1。
_ROOT_DB_GLOBS = ("designer.db*", "procedo.db*")


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get("PROCEDO_TEST_ALLOW_ROOT_DB") == "1":
        return
    root = Path(__file__).parent.parent
    residue = sorted(path.name for pattern in _ROOT_DB_GLOBS for path in root.glob(pattern))
    if residue:
        raise pytest.UsageError(
            "仓库根目录有本地库残留，会让并发/竞态类测试随机红："
            f"{', '.join(residue)}。\n"
            "请移走它们（或改用 PROCEDO_DESIGNER_DB / --db 指到临时路径）；"
            "确要带着它们跑测试：PROCEDO_TEST_ALLOW_ROOT_DB=1 uv run pytest"
        )


@pytest.fixture
def registry() -> NodeRegistry:
    """内置类型已注册的全新注册表。"""
    return create_registry()


@pytest.fixture
def examples_dir() -> Path:
    return EXAMPLES_DIR
