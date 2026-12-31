"""脚手架源版本读取：``pyproject.toml``（引擎/源包）与 ``designer/package.json``（前端）。"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

__all__ = ["source_designer_version", "source_procedo_version"]


def _candidate_roots(template_dir: Path, from_dir: str | Path | None) -> list[Path]:
    out: list[Path] = []
    if from_dir is not None:
        base = Path(from_dir).resolve()
        out.append(base)
        if len(base.parents) >= 3:
            out.append(base.parents[2])
    tdir = template_dir.resolve()
    out.append(tdir)
    if len(tdir.parents) >= 3:
        out.append(tdir.parents[2])
    seen: set[Path] = set()
    uniq: list[Path] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def source_procedo_version(template_dir: Path, from_dir: str | Path | None, fallback: str) -> str:
    """从源 ``pyproject.toml`` 读 ``[project].version``；找不到时回退已装引擎版本。"""
    for root in _candidate_roots(template_dir, from_dir):
        p = root / "pyproject.toml"
        if not p.is_file():
            continue
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        proj = data.get("project")
        ver = proj.get("version") if isinstance(proj, dict) else None
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    return fallback


def source_designer_version(template_dir: Path, from_dir: str | Path | None) -> str:
    """从源 ``designer/package.json`` 读 ``version``；缺失时如实返回 ``"unknown"``。"""
    for root in _candidate_roots(template_dir, from_dir):
        p = root / "designer" / "package.json"
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if (
            isinstance(data, dict)
            and isinstance(data.get("version"), str)
            and data["version"].strip()
        ):
            return str(data["version"]).strip()
    return "unknown"
