"""示例目录纪律守卫：示例实现只经 procedo.api（与官方词汇插件）用内核（拍板 ①A）。"""

from __future__ import annotations

import ast
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parents[1]


def test_org_directory_package_imports_only_public_facade() -> None:
    for path in sorted(PKG_DIR.rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                assert node.module == "procedo.api" or not node.module.startswith("procedo"), (
                    f"{path.relative_to(PKG_DIR)} 深导了内核模块：{node.module}"
                )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name == "procedo.api" or not alias.name.startswith("procedo"), (
                        f"{path.relative_to(PKG_DIR)} 深导了内核模块：{alias.name}"
                    )
