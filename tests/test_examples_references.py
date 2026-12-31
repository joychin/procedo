"""批 2 外移示例的交付守卫：版本戳、只走公开面 import、scaffold --with 拷贝。"""

from __future__ import annotations

import ast
from pathlib import Path

from typer.testing import CliRunner

import procedo
from procedo.contrib.scaffold.cli import app as scaffold_app
from procedo.contrib.scaffold.core import create_project

REPO_ROOT = Path(__file__).resolve().parents[1]

EXAMPLES = {
    "org_directory": "__init__.py",
    "rest": "app.py",
    "web": "app.py",
    "mcp": "server.py",
}

ALLOWED_KERNEL_IMPORTS = {
    "procedo",
    "procedo.api",
    "procedo.contrib.assembly",
    "procedo.contrib.vocabulary",
    "procedo.contrib._http_errors",
    "procedo.contrib._registry",
    "procedo.contrib.cel_vocabulary",
}
ALLOWED_KERNEL_PREFIXES = ("procedo.contrib.mcp.catalog",)


def test_reference_stamps_match_package_version() -> None:
    for name, main_file in EXAMPLES.items():
        first = (
            (REPO_ROOT / "examples" / name / main_file).read_text(encoding="utf-8").splitlines()[0]
        )
        assert first == f"# procedo-reference: {name}@{procedo.__version__}"


def test_example_code_imports_only_public_or_wheel_plugin_surface() -> None:
    for name in EXAMPLES:
        for path in (REPO_ROOT / "examples" / name).rglob("*.py"):
            if "tests" in path.relative_to(REPO_ROOT).parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        modules.append(node.module)
                elif isinstance(node, ast.Import):
                    modules.extend(alias.name for alias in node.names)
                for mod in modules:
                    if not mod.startswith("procedo"):
                        continue
                    assert mod in ALLOWED_KERNEL_IMPORTS or any(
                        mod.startswith(p) for p in ALLOWED_KERNEL_PREFIXES
                    ), f"{path.relative_to(REPO_ROOT)} 引入了非公开/非白名单内核路径 {mod}"


def test_scaffold_with_copies_all_four_new_examples(tmp_path: Path) -> None:
    target = tmp_path / "hostproj"
    lock = create_project(
        target,
        with_examples=("org-directory", "rest", "web", "mcp"),
    )
    refs = {r["name"]: r for r in lock["references"]}
    assert set(refs) == set(EXAMPLES)
    for name in EXAMPLES:
        assert refs[name]["version"] == procedo.__version__
        assert (target / "reference" / name).is_dir()
        assert not (target / "reference" / name / "tests").exists()
    assert "reference" not in lock  # 未选 todo-center 时保持旧键缺省


def test_scaffold_cli_combines_todo_center_and_new_refs(tmp_path: Path) -> None:
    runner = CliRunner()
    target = tmp_path / "combo"
    result = runner.invoke(
        scaffold_app,
        ["new", str(target), "--with", "todo-center", "--with", "org-directory,rest"],
    )
    assert result.exit_code == 0, result.output
    assert (target / "reference" / "todo_center" / "todo_center.py").is_file()
    assert (target / "reference" / "org_directory").is_dir()
    assert (target / "reference" / "rest" / "app.py").is_file()


def test_scaffold_cli_rejects_unknown_with_item(tmp_path: Path) -> None:
    result = CliRunner().invoke(scaffold_app, ["new", str(tmp_path / "bad"), "--with", "bogus"])
    assert result.exit_code == 2
