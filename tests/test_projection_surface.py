"""投影/插件公开面纪律：cli 与 contrib.* 对内核的直接 import 只准经 procedo.api。

import-linter 的 forbidden 契约按传递闭包判定——procedo.api 作为 re-export
聚合器必然链到内部包，「只准直接 import api」无法用 forbidden 表达，故本纪律
以 AST 静态扫描落地（docstring 里的示例 import 不误伤；与 test_file_size_contract
同为仓库结构性守卫）。rest/mcp/web 插件自动受辖；宿主代码（仓库外）遵循同一纪律。

2026-12-28 全仓 review X12：旧扫描把 `from procedo import <子模块>` 整体放行
（`from procedo import engine` 即绕过门面）。现只允许 `from procedo import api`
与包根裸 import（元数据用途，官方两处 REST/web 取 `__version__`）。

修复后复查 T1/T2 再补：相对 import 按文件路径解析成绝对模块名（此前
`from ...engine import kernel` 的 module="engine" 直接漏过），并扫
`importlib.import_module("procedo.…")` / `__import__("procedo.…")` 的字符串实参。
已知取舍：`import procedo` 后按属性取子模块不拦（包根裸 import 承载
`__version__`，静态扫描无法区分用途）。
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARDED_DIRS = ("procedo/cli", "procedo/contrib")


def _package_of(rel: str) -> str:
    """文件相对路径 → 所在包的点分名（procedo/contrib/web/x.py → procedo.contrib.web）。"""
    parts = rel.replace("\\", "/").removesuffix(".py").split("/")[:-1]
    return ".".join(parts)


def _absolute(module: str | None, level: int, package: str) -> str:
    """相对 import 归一成绝对模块名（level 1＝当前包，2＝上一级……）。"""
    if not level:
        return module or ""
    base = package.split(".")
    keep = max(len(base) - (level - 1), 0)
    parts = [*base[:keep], *(module.split(".") if module else [])]
    return ".".join(parts)


def _imports(source: str, rel: str) -> Iterator[tuple[int, str, list[str]]]:
    tree = ast.parse(source)
    package = _package_of(rel)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = _absolute(node.module, node.level, package)
            if module.startswith("procedo"):
                yield node.lineno, module, [alias.name for alias in node.names]
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("procedo"):
                    yield node.lineno, alias.name, []
        elif (
            isinstance(node, ast.Call)
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and node.args[0].value.startswith("procedo")
        ):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else node.func.id
                if isinstance(node.func, ast.Name)
                else ""
            )
            if name in ("import_module", "__import__"):
                yield node.lineno, node.args[0].value, []


def _offenders(source: str, self_prefix: str, rel: str) -> list[str]:
    found: list[str] = []
    for line, module, names in _imports(source, rel):
        if module.startswith("procedo.api") or module.startswith(self_prefix):
            continue
        if module == "procedo":
            # 包根裸 import＝元数据（__version__）；from procedo import api OK；
            # contrib 内部文件可 from procedo import contrib（同层自引用）
            allowed = {"api"} | (
                {"contrib"} if self_prefix.startswith("procedo.contrib") else set()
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
        "投影/插件对内核的 import 只准经 procedo.api 公开门面（包内自引用除外）：\n"
        + "\n".join(offenders)
    )


def test_guard_rejects_package_root_submodule_import() -> None:
    """守卫自检：`from procedo import engine` 必须被点名（旧扫描曾放行）。"""
    rel = "procedo/contrib/x.py"
    assert _offenders("from procedo import engine\n", "procedo.contrib", rel)
    assert not _offenders("from procedo import api\n", "procedo.contrib", rel)
    # 已知取舍：包根裸导后按属性取子模块不拦（__version__ 用途，无法静态区分）
    assert _offenders("import procedo\nprocedo.engine\n", "p", rel) == []


def test_guard_rejects_relative_and_dynamic_imports() -> None:
    """守卫自检（修复后复查 T1）：相对 import 与 importlib/__import__ 都要拦。"""
    rel = "procedo/contrib/web/x.py"
    assert _offenders("from ...engine import kernel\n", "procedo.contrib", rel)
    assert _offenders("from ... import engine\n", "procedo.contrib", rel)
    # 包内相对 import（自引用）与 contrib 兄弟包放行
    assert not _offenders("from .helper import thing\n", "procedo.contrib", rel)
    assert not _offenders("from ..rest import _common\n", "procedo.contrib", rel)
    assert _offenders(
        "import importlib\nimportlib.import_module('procedo.engine.pipeline.kernel')\n",
        "procedo.contrib",
        rel,
    )
    assert _offenders("k = __import__('procedo.engine.pipeline.kernel')\n", "procedo.contrib", rel)
    assert not _offenders(
        "import importlib\nimportlib.import_module('procedo.api')\n", "procedo.contrib", rel
    )
