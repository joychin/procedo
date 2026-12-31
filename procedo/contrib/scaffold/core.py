"""``procedo scaffold`` 脚手架内核：new / check / apply（E 归属快进、H 归属永不改）。"""

from __future__ import annotations

import fnmatch
import importlib.metadata
import re
import shutil
from pathlib import Path
from typing import Any

from procedo.contrib.scaffold.diff_states import build_check_rows
from procedo.contrib.scaffold.lock import (
    LOCK_REL,
    load_manifest,
    owner_of,
    read_lock,
    render_content,
    sha256_bytes,
    sha256_file,
    write_lock,
)
from procedo.contrib.scaffold.versions import (
    source_designer_version,
    source_procedo_version,
)

TEMPLATE_NAME_DEFAULT = "python-fastapi"


def _pkg_version() -> str:
    try:
        return importlib.metadata.version("procedo")
    except importlib.metadata.PackageNotFoundError:
        return "0.0.0"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def find_template_dir(
    from_dir: str | Path | None, template_name: str = TEMPLATE_NAME_DEFAULT
) -> Path:
    candidates: list[Path] = []
    if from_dir is not None:
        base = Path(from_dir)
        candidates += [
            base / "scaffold" / "templates" / template_name,
            base / "templates" / template_name,
            base,
        ]
    else:
        candidates += [
            Path.cwd() / "scaffold" / "templates" / template_name,
            _repo_root() / "scaffold" / "templates" / template_name,
        ]
    for cand in candidates:
        if (cand / "manifest.json").is_file():
            manifest = load_manifest(cand)
            if str(manifest.get("name")) == template_name:
                return cand.resolve()
    raise FileNotFoundError(
        f"找不到模板 {template_name}（查找过 {from_dir or '当前目录/仓库'}）。"
        "周边模板不进 wheel：请先运行 procedo assets fetch "
        "--dest ./procedo-src 后加 --from ./procedo-src"
    )


def _iter_template_files(template_dir: Path, manifest: dict[str, Any]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    excluded = set(manifest.get("exclude_from_lock") or []) | {"manifest.json", LOCK_REL}
    for p in sorted(template_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(template_dir).as_posix()
        parts = p.relative_to(template_dir).parts
        if "__pycache__" in parts or rel.endswith((".pyc", ".pyo")) or rel in excluded:
            continue
        out[rel] = p
    return out


def _find_ref_source(from_dir: str | Path | None) -> Path | None:
    bases = [Path(from_dir)] if from_dir is not None else [_repo_root(), Path.cwd()]
    for base in bases:
        cand = base / "examples" / "todo_center"
        if (cand / "todo_center.py").is_file():
            return cand.resolve()
        if base.name == "todo_center" and (base / "todo_center.py").is_file():
            return base.resolve()
    return None


def create_project(
    target: str | Path,
    *,
    project_name: str | None = None,
    template_name: str = TEMPLATE_NAME_DEFAULT,
    from_dir: str | Path | None = None,
    with_todo_center: bool = False,
    with_designer: bool = False,
    index_url: str = "https://pypi.org/simple",
) -> dict[str, Any]:
    """从模板生成宿主项目并写锁文件；返回写入的锁文件字典（含 ``_messages`` 提示）。"""
    target_path = Path(target).resolve()
    if target_path.exists() and (not target_path.is_dir() or any(target_path.iterdir())):
        raise FileExistsError(f"目标目录已存在且非空，拒绝覆盖：{target_path}")

    template_dir = find_template_dir(from_dir, template_name)
    manifest = load_manifest(template_dir)
    pname = project_name or target_path.name
    ver = _pkg_version()
    src_ver = source_procedo_version(template_dir, from_dir, ver)
    designer_ver = source_designer_version(template_dir, from_dir)

    files: dict[str, dict[str, Any]] = {}
    for rel, src in _iter_template_files(template_dir, manifest).items():
        dest = target_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        content = render_content(src.read_bytes(), pname)
        dest.write_bytes(content)
        files[rel] = {"owner": owner_of(rel, manifest), "sha256": sha256_bytes(content)}

    messages: list[str] = []
    reference_info: dict[str, Any] | None = None
    if with_todo_center:
        ref_src = _find_ref_source(from_dir)
        if ref_src is None:
            raise FileNotFoundError(
                "找不到 examples/todo_center（--from 请指向解包后的 sdist 根目录）"
            )
        ref_dest = target_path / "reference" / "todo_center"
        shutil.copytree(
            ref_src, ref_dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.db*")
        )
        for f in sorted(ref_dest.rglob("*")):
            if f.is_file():
                rel = f.relative_to(target_path).as_posix()
                files[rel] = {"owner": "host", "sha256": sha256_file(f)}
        stamp_text = (ref_dest / "todo_center.py").read_text(encoding="utf-8").splitlines()[0]
        m = re.search(r"procedo-reference:\s*\S+@([0-9][^\s]*)", stamp_text)
        ref_ver = m.group(1) if m else "unknown"
        reference_info = {
            "name": "todo_center",
            "version": ref_ver,
            "sha256": sha256_file(ref_dest / "todo_center.py"),
            "path": "reference/todo_center",
        }

    kind = "sdist" if from_dir is not None else "repo"
    lock: dict[str, Any] = {
        "procedo": ver,
        "project": pname,
        "template": {"name": manifest["name"], "version": str(manifest["version"])},
        "source": {"kind": kind, "version": src_ver, "index": index_url},
        "files": files,
    }
    if reference_info is not None:
        lock["reference"] = reference_info
    if with_designer:
        lock["designer"] = {"source": "sdist", "version": designer_ver}
        src_hint = (
            "；未在源目录读到 designer/package.json，版本记为 unknown"
            if designer_ver == "unknown"
            else ""
        )
        messages.append(
            f"designer 不主动拉取：版本已记入锁文件 designer.version={designer_ver}{src_hint}。"
            "取源码执行：procedo assets fetch --dest ./procedo-src "
            f"后拷 ./procedo-src/designer/，或 git clone --depth 1 --branch v{src_ver} "
            "https://github.com/joychin/procedo。"
            "版本读源 designer/package.json；只读嵌入需 npm install && npm run build:lib"
            "（或直接用 sdist 内预构建的 dist-lib）。"
        )

    write_lock(target_path, lock)
    return {**lock, "_messages": messages}


def _upstream_map(
    project_dir: Path, from_dir: str | Path | None
) -> tuple[dict[str, Path], dict[str, Any]]:
    lock = read_lock(project_dir)
    tname = str(lock["template"]["name"])
    if from_dir is None:
        return {}, lock
    tdir = find_template_dir(from_dir, tname)
    manifest = load_manifest(tdir)
    out = dict(_iter_template_files(tdir, manifest))
    # reference 全树扫描只对已引入 todo_center 的项目开放（锁里有 reference 项）：
    # 未引入的项目的锁内无 reference 项，全扫会把上游整套参考实现判成 host 归属的
    # upstream_added，apply 永远落在 unhandled，模板版本推进被永久卡死。
    if not any(rel.startswith("reference/") for rel in lock["files"]):
        return out, manifest
    ref_src = _find_ref_source(from_dir)
    if ref_src is not None:
        for p in sorted(ref_src.rglob("*")):
            if not p.is_file():
                continue
            if (
                "__pycache__" in p.parts
                or fnmatch.fnmatch(p.name, "*.pyc")
                or fnmatch.fnmatch(p.name, "*.db*")
            ):
                continue
            sub = p.relative_to(ref_src).as_posix()
            out[f"reference/todo_center/{sub}"] = p
    return out, manifest


def check_project(
    project_dir: str | Path, *, from_dir: str | Path | None = None
) -> list[dict[str, Any]]:
    """并集检查（锁 ∪ 上游）：支持 upstream_added/upstream_removed；离线标 upstream_unknown。"""
    proj = Path(project_dir).resolve()
    lock = read_lock(proj)
    pname = str(lock.get("project") or proj.name)
    up_files, manifest = _upstream_map(proj, from_dir)
    ref_src = _find_ref_source(from_dir) if from_dir is not None else None
    return build_check_rows(
        proj,
        lock,
        up_files,
        manifest,
        pname=pname,
        from_dir=Path(from_dir).resolve() if from_dir is not None else None,
        ref_src=ref_src,
    )
