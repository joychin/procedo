"""sdist 安全解压、内部版本核验与原子就位辅助（供 ``assets fetch`` 逐级回退调用）。"""

from __future__ import annotations

import shutil
import tarfile
import tempfile
import tomllib
import zipfile
from collections.abc import Callable
from pathlib import Path

__all__ = ["fetch_verify_place", "safe_extract", "verify_sdist_version"]


def safe_extract(archive: Path, tmp_dir: Path) -> Path:
    """安全解包到 tmp_dir，返回 sdist 顶层源码目录（单层 wrapper 目录）。"""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(archive, "r:*") as tf:
            tf.extractall(tmp_dir, filter="data")
    elif archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                p = Path(name)
                if p.is_absolute() or ".." in p.parts:
                    raise ValueError(f"压缩包含非法路径：{name}")
            zf.extractall(tmp_dir)
    else:
        raise ValueError(f"无法识别的 sdist 压缩格式：{archive.name}")

    children = [p for p in tmp_dir.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if len(children) == 1 and (children[0] / "pyproject.toml").is_file():
        return children[0]
    if (tmp_dir / "pyproject.toml").is_file():
        return tmp_dir
    raise ValueError(f"解包结果不含预期 sdist 根目录（pyproject.toml 未找到）：{archive}")


def verify_sdist_version(src_root: Path, expected_version: str) -> None:
    """核验解包后源码内声明的版本等于请求版本（pyproject.toml project.version 或 PKG-INFO）。"""
    py = src_root / "pyproject.toml"
    if py.is_file():
        data = tomllib.loads(py.read_text(encoding="utf-8"))
        proj = data.get("project")
        inner = proj.get("version") if isinstance(proj, dict) else None
        if isinstance(inner, str) and inner.strip():
            if inner.strip() != expected_version:
                raise ValueError(
                    "sdist 内 pyproject.toml 版本为 "
                    f"{inner.strip()}，与请求版本 {expected_version} 不符"
                )
            return
    pkg_info = src_root / "PKG-INFO"
    if not pkg_info.is_file():
        pkg_info = next(iter(src_root.glob("*.egg-info/PKG-INFO")), pkg_info)
    if pkg_info.is_file():
        for line in pkg_info.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Version:"):
                inner = line.split(":", 1)[1].strip()
                if inner != expected_version:
                    raise ValueError(
                        f"sdist 内 PKG-INFO Version 为 {inner}，与请求版本 {expected_version} 不符"
                    )
                return
    raise ValueError(
        "sdist 未声明可核验的版本（pyproject.toml 缺 project.version 且无 "
        f"PKG-INFO Version）：{src_root}"
    )


def fetch_verify_place(
    fetcher: Callable[[], tuple[Path, str]],
    *,
    ver: str,
    dest_path: Path,
) -> str:
    """单级尝试：下载 → 安全解压 → 版本核验 → 同目录 staging 就位；任何异常交给外层回退。"""
    archive: Path | None = None
    try:
        archive, filename = fetcher()
        with tempfile.TemporaryDirectory(prefix="procedo_extract_") as tmp:
            src_root = safe_extract(archive, Path(tmp) / "unpacked")
            verify_sdist_version(src_root, ver)
            staging = Path(
                tempfile.mkdtemp(
                    prefix=f".procedo-sdist-{dest_path.name}-", dir=str(dest_path.parent)
                )
            )
            try:
                shutil.copytree(src_root, staging / "payload")
                if dest_path.exists():
                    dest_path.rmdir()  # 仅允许空目录占位；非空已在入口拒绝
                shutil.move(str(staging / "payload"), str(dest_path))
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        return filename
    finally:
        if archive is not None:
            archive.unlink(missing_ok=True)
