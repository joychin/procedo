"""投影/插件公开面纪律：cli 与 contrib.* 对内核的直接 import 只准经 flowork.api。

import-linter 的 forbidden 契约按传递闭包判定——flowork.api 作为 re-export
聚合器必然链到内部包，「只准直接 import api」无法用 forbidden 表达，故本纪律
以 AST 静态扫描落地（docstring 里的示例 import 不误伤；与 test_file_size_contract
同为仓库结构性守卫）。rest/mcp/web 插件自动受辖；宿主代码（仓库外）遵循同一纪律。

2026-12-28 全仓 review X12：旧扫描把 `from flowork import <子模块>` 整体放行
（`from flowork import engine` 即绕过门面）。现只允许 `from flowork import api`
与包根裸 import（元数据用途，官方两处 REST/web 取 `__version__`）。
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARDED_DIRS = ("flowork/cli", "flowork/contrib")


def _imports(source: str) -> Iterator[tuple[int, str, list[str]]]:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("flowork"):
            yield node.lineno, node.module, [alias.name for alias in node.names]
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("flowork"):
                    yield node.lineno, alias.name, []


def _offenders(source: str, self_prefix: str, rel: str) -> list[str]:
    found: list[str] = []
    for line, module, names in _imports(source):
        if module.startswith("flowork.api") or module.startswith(self_prefix):
            continue
        if module == "flowork":
            # 包根裸 import＝元数据（__version__）；from flowork import api OK；
            # contrib 内部文件可 from flowork import contrib（同层自引用）
            allowed = {"api"} | (
                {"contrib"} if self_prefix.startswith("flowork.contrib") else set()
            )
            if not names or set(names) <= allowed:
                continue
        detail = f"{module} .{','.join(names)}" if names else module
        found.append(f"{rel}:{line} → {detail}")
    return found


def test_projections_import_kernel_only_via_public_api() -> None:
    offenders: list[str] = []
    for guarded in GUARDED_DIRS:
        self_prefix = guarded.replace("/", ".")
        for path in sorted((REPO_ROOT / guarded).rglob("*.py")):
            rel = str(path.relative_to(REPO_ROOT))
            offenders.extend(_offenders(path.read_text(encoding="utf-8"), self_prefix, rel))
    assert not offenders, (
        "投影/插件对内核的 import 只准经 flowork.api 公开门面（包内自引用除外）：\n"
        + "\n".join(offenders)
    )


def test_guard_rejects_package_root_submodule_import() -> None:
    """守卫自检：`from flowork import engine` 必须被点名（旧扫描曾放行）。"""
    assert _offenders("from flowork import engine\n", "flowork.contrib", "x.py")
    assert (
        _offenders("import flowork\nflowork.engine  # 裸导后取子模块仍是绕过\n", "p", "x.py") == []
    )
    assert not _offenders("from flowork import api\n", "flowork.contrib", "x.py")
