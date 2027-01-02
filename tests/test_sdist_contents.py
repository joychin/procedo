"""sdist 瘦身与周边资产完整性守卫（§3.1、开放项 3 收口）。

``slow`` 标记：现构 sdist 约 3 秒，不污染纯单元测试节奏但仍纳入默认全量门禁。
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_JS_SUFFIX = "/designer/dist-lib/procedo-designer.es.js"
LIB_CSS_SUFFIX = "/designer/dist-lib/procedo-designer.css"


def build_sdist(out_dir: Path) -> Path:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("构建 sdist 需要 uv")
    proc = subprocess.run(
        [uv, "build", "--sdist", "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    archives = list(out_dir.glob("procedo-*.tar.gz"))
    assert len(archives) == 1, archives
    return archives[0]


def test_sdist_contents_and_size(tmp_path: Path) -> None:
    archive = build_sdist(tmp_path / "dist")
    size_mb = archive.stat().st_size / (1024 * 1024)
    with tarfile.open(archive, "r:gz") as tf:
        names = tf.getnames()

    # 瘦身红线：node_modules / 前端 build 目录 / .vite / tsbuildinfo / __pycache__ 一律不进
    assert size_mb < 10, f"sdist 体积异常膨胀：{size_mb:.1f} MB"
    for bad in names:
        assert "node_modules" not in bad, bad
        assert "designer/dist/" not in bad, bad
        assert "/.vite/" not in bad, bad
        assert not bad.endswith(".tsbuildinfo"), bad
        assert "__pycache__" not in bad, bad
        assert not bad.endswith(".pyc"), bad

    # 周边资产必须完整随 sdist 分发
    assert any("/designer/src/" in n for n in names), "sdist 缺少 designer/src 源码"
    prefixes = [
        "examples/todo_center/todo_center.py",
        # 0.5.0 外移到 examples 的四个参考工程：scaffold --with 从 sdist 取它们，缺了必红
        "examples/org_directory/store.py",
        "examples/rest/app.py",
        "examples/web/app.py",
        "examples/mcp/server.py",
        "docs/manual/13-surrounding-assets.md",
        "CHANGELOG.md",
        "scaffold/templates/python-fastapi/manifest.json",
        "scaffold/templates/python-fastapi/app/main.py",
        "scaffold/templates/python-fastapi/static/pui/tokens.css",
        "scaffold/templates/python-fastapi/static/pui/components.css",
        "scaffold/templates/python-fastapi/static/pui/flow.css",
        "scaffold/templates/python-fastapi/static/pui/form.js",
        "designer/package.json",
        "designer/dist-lib/procedo-designer.es.js",  # 开放项 3：有意保留预构建产物
        "designer/dist-lib/procedo-designer.pkg.es.js",  # 批 4a 复核：bundler 包入口（bare react）
        "designer/dist-lib/procedo-designer.es.d.ts",  # 批 3：单一自包含声明文件
        "designer/dist-lib/vendor/react.js",  # 批 3：React 运行时 vendor（只读嵌入零 import map）
        "designer/dist-lib/vendor/react-dom.js",
        "designer/dist-lib/vendor/react-dom-client.js",
        "designer/dist-lib/vendor/jsx-runtime.js",
        "conformance/org.yaml",
        "skills/approval-workflow/SKILL.md",
        "procedo/cli/app.py",
        "pyproject.toml",
    ]
    for suffix in prefixes:
        assert any(n.endswith(suffix) for n in names), f"sdist 缺少 {suffix}"

    # 来源：batch-review-2026-12-31 F-P1-07——预构建产物必须是现构真文件而非空占位，
    # 且自定义构建钩子文件自身也进 sdist，保证解包 sdist 后仍能二次构建。
    assert any(n.endswith("/hatch_sdist_hook.py") for n in names)
    with tarfile.open(archive, "r:gz") as tf:
        es_member = next(m for m in tf.getmembers() if m.name.endswith(LIB_JS_SUFFIX))
        css_member = next(m for m in tf.getmembers() if m.name.endswith(LIB_CSS_SUFFIX))
    assert es_member.size > 100_000, f"dist-lib ES 包异常小：{es_member.size}"
    assert css_member.size > 5_000, f"dist-lib CSS 异常小：{css_member.size}"

    # 批 3：d.ts 单一自包含（react 之外零外部 import）、vendor chunk 相对引用可解析
    with tarfile.open(archive, "r:gz") as tf:
        dts_member = next(
            m
            for m in tf.getmembers()
            if m.name.endswith("/designer/dist-lib/procedo-designer.es.d.ts")
        )
        dts_text = tf.extractfile(dts_member).read().decode("utf-8")
        external_imports = {
            m.group(1)
            for m in re.finditer(
                r"""(?:import|from)\s+(?:type\s+)?[^'"]*?from\s*['"]([^'"]+)['"]""", dts_text
            )
        }
        external_imports.update(
            m.group(1) for m in re.finditer(r"""import\s*\(?\s*['"]([^'"]+)['"]""", dts_text)
        )
        assert external_imports <= {"react"}, (
            f"d.ts 暴露了 react 之外的依赖类型：{external_imports - {'react'}}"
        )
        # 批 4a 复核 P0 防回归：免构建入口只走 ./vendor，npm 包入口保留裸 react 且不碰 ./vendor
        standalone_text = tf.extractfile(es_member).read().decode("utf-8")
        pkg_member = next(
            m
            for m in tf.getmembers()
            if m.name.endswith("/designer/dist-lib/procedo-designer.pkg.es.js")
        )
        pkg_text = tf.extractfile(pkg_member).read().decode("utf-8")
        assert "./vendor/" in standalone_text
        assert not re.search(r"""(?:from|import)\s*['"]react(?:/|['"])""", standalone_text), (
            "免构建入口残留裸 react 引用"
        )
        assert re.search(r"""(?:from|import)\s*['"]react['"]""", pkg_text), (
            "npm 包入口未保留裸 react 外部引用"
        )
        assert "./vendor/" not in pkg_text, "npm 包入口引用了 ./vendor/（bundler 会打进双 React）"
        vendor_prefix = "/designer/dist-lib/vendor/"
        vendor_names = [n for n in names if vendor_prefix in n]
        assert len(vendor_names) >= 6, (
            f"vendor 产物不齐（应含 4 入口 + 共享 chunk）：{vendor_names}"
        )
        chunk_refs: set[str] = set()
        for member in tf.getmembers():
            if vendor_prefix not in member.name or not member.name.endswith(".js"):
                continue
            text = tf.extractfile(member).read().decode("utf-8")
            chunk_refs.update(m.group(1) for m in re.finditer(r'from\s*"\./([^"]+)"', text))
    available = {n.rsplit("/", 1)[-1] for n in vendor_names}
    missing = {r for r in chunk_refs if r not in available}
    assert not missing, f"vendor chunk 相对引用解析失败：{missing}"


def test_wheel_stays_clean_of_surrounding_assets(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("需要 uv")
    out = tmp_path / "wheel"
    proc = subprocess.run(
        [uv, "build", "--wheel", "--out-dir", str(out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    import zipfile

    whl = next(out.glob("*.whl"))
    with zipfile.ZipFile(whl) as zf:
        names = zf.namelist()
    assert not [
        n
        for n in names
        if n.startswith("examples/") or n.startswith("designer/") or n.startswith("scaffold/")
    ]
    # hostkit、conformance、scaffold 命令代码、契约 world 夹具进 wheel
    assert "procedo/contrib/hostkit/__init__.py" in names
    assert "procedo/contrib/conformance/runner.py" in names
    assert "procedo/contrib/scaffold/core.py" in names
    assert any(n.startswith("procedo/contrib/conformance/world/") for n in names)
