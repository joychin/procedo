"""``apply`` 执行器：git 干净守卫 + 仅快进 E 归属的修改/新增/删除；有未处理项不推进模板版本。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from procedo.contrib.scaffold.core import _upstream_map, check_project
from procedo.contrib.scaffold.lock import render_content, sha256_bytes, write_lock


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return None
    return proc


def _assert_clean_worktree(project_dir: Path) -> None:
    inside = _run_git(project_dir, ["rev-parse", "--is-inside-work-tree"])
    if inside is None or inside.stdout.strip() != "true":
        raise RuntimeError(
            "项目目录不在 git 版本控制下：apply 拒绝直接改盘（无回滚手段）。"
            "请先 git init && git add -A && git commit 后再 apply，或用 --dry-run 看 diff。"
        )
    status = _run_git(project_dir, ["status", "--porcelain", "--", "."])
    if status is None or status.stdout.strip():
        raise RuntimeError(
            "工作区不干净（存在未提交或未跟踪文件）：拒绝 apply。"
            "请先 git 提交改动，或用 --dry-run 查看将要应用的 diff。"
        )


def apply_project(
    project_dir: str | Path,
    *,
    from_dir: str | Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """快进 E 归属变更（含上游新增/删除）；H 文件与冲突只报告不碰。结束提示跑契约套件。"""
    proj = Path(project_dir).resolve()
    if not dry_run:
        _assert_clean_worktree(proj)

    rows = check_project(proj, from_dir=from_dir)
    up_files, manifest = _upstream_map(proj, from_dir)
    lock = json.loads((proj / ".procedo" / "scaffold.lock.json").read_text(encoding="utf-8"))
    pname = str(lock.get("project") or proj.name)

    fast_forwarded: list[str] = []
    would_fast_forward: list[str] = []
    unhandled: list[dict[str, str]] = []

    for row in rows:
        rel = row["path"]
        state = row["state"]
        owner = row["owner"]
        if owner == "engine" and state in (
            "upstream_changed",
            "upstream_added",
            "upstream_removed",
        ):
            if dry_run:
                would_fast_forward.append(rel)
            else:
                if state == "upstream_removed":
                    local_p = proj / rel
                    if local_p.is_file():
                        local_p.unlink()
                    lock["files"].pop(rel, None)
                else:
                    up_bytes = render_content(up_files[rel].read_bytes(), pname)
                    target = proj / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(up_bytes)
                    lock["files"][rel] = {"owner": owner, "sha256": sha256_bytes(up_bytes)}
                fast_forwarded.append(rel)
        elif state == "unchanged" and rel not in lock["files"]:
            # 本地已存在且内容与上游一致的未入锁文件：补入锁以便后续追踪
            if not dry_run and row["sha256_local"] is not None:
                lock["files"][rel] = {"owner": owner, "sha256": str(row["sha256_local"])}
        elif state in ("conflict", "upstream_changed", "upstream_added", "upstream_removed"):
            # H 归属的新增/删除/修改与一切冲突一律不碰，交宿主手工处理
            unhandled.append({"path": rel, "state": state, "owner": owner, "diff": row["diff"]})

    version_advanced = not unhandled
    if not dry_run:
        if version_advanced:
            lock["template"]["version"] = str(manifest.get("version", lock["template"]["version"]))
        write_lock(proj, lock)

    return {
        "dry_run": dry_run,
        "fast_forwarded": fast_forwarded,
        "would_fast_forward": would_fast_forward,
        "local_modified_untouched": [r["path"] for r in rows if r["state"] == "local_modified"],
        "unhandled_conflicts": unhandled,
        "template_version": str(lock["template"]["version"]),
        "template_version_advanced": version_advanced,
        "next_step": "procedo conformance run -c procedo-conformance.json",
    }
