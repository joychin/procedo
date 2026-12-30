"""脚手架锁文件与哈希工具（.procedo/scaffold.lock.json）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

LOCK_REL = ".procedo/scaffold.lock.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return sha256_bytes(path.read_bytes())


def render_content(raw: bytes, project_name: str) -> bytes:
    """模板占位 ``{{project_name}}`` 渲染（new 与上游哈希比对共用同一函数）。"""
    return raw.replace(b"{{project_name}}", project_name.encode("utf-8"))


def load_manifest(template_dir: Path) -> dict[str, Any]:
    path = template_dir / "manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"模板目录缺 manifest.json：{template_dir}")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def owner_of(rel: str, manifest: dict[str, Any]) -> str:
    owners = manifest.get("owners") or {}
    if rel in owners:
        return str(owners[rel])
    for key, owner in sorted(owners.items(), key=lambda kv: -len(kv[0])):
        if rel.startswith(str(key) + "/"):
            return str(owner)
    return str(manifest.get("default_owner", "host"))


def read_lock(project_dir: Path) -> dict[str, Any]:
    path = project_dir / LOCK_REL
    if not path.is_file():
        raise FileNotFoundError(f"找不到脚手架锁文件：{path}（先用 procedo scaffold new 生成）")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("files"), dict):
        raise ValueError(f"锁文件格式不完整（缺 files）：{path}")
    return data


def write_lock(project_dir: Path, data: dict[str, Any]) -> Path:
    path = project_dir / LOCK_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path
