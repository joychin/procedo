"""``scaffold check`` 状态计算（锁文件 ∪ 上游文件并集：含上游新增/删除态与离线兜底）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from procedo.contrib.scaffold.lock import owner_of, render_content, sha256_bytes, sha256_file


def _unified_diff(old_bytes: bytes, new_bytes: bytes, rel: str) -> str:
    import difflib

    a = old_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
    b = new_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, fromfile=f"local/{rel}", tofile=f"upstream/{rel}"))


def _row(
    rel: str,
    *,
    owner: str,
    state: str,
    lock_sha: str | None,
    local_sha: str | None,
    up_sha: str | None,
    up_unknown: bool,
    diff: str = "",
) -> dict[str, Any]:
    return {
        "path": rel,
        "owner": owner,
        "state": state,
        "local_missing": local_sha is None,
        "upstream_unknown": up_unknown,
        "sha256_lock": lock_sha,
        "sha256_local": local_sha,
        "sha256_upstream": up_sha,
        "diff": diff,
    }


def build_check_rows(
    proj: Path,
    lock: dict[str, Any],
    up_files: dict[str, Path],
    manifest: dict[str, Any],
    *,
    pname: str,
    from_dir: Path | None,
    ref_src: Path | None,
) -> list[dict[str, Any]]:
    """按锁文件与上游并集输出逐文件状态。

    - 上游新增（锁无、上游有）：本地不存在 → ``upstream_added``；本地已有且同内容 →
      ``unchanged``（apply 可补入锁）；本地已有但不同内容 → ``conflict``（绝不覆盖）。
    - 上游删除（锁有、上游清单已知无此文件）：本地未改（或本地也已删）→ ``upstream_removed``；
      本地改过 → ``conflict``。``reference/`` 目录在上游源缺 ``examples/`` 时不误判删除。
    - 离线（``from_dir=None``）或上游该子树不可读：一律 ``upstream_unknown=True``，不报增删态。
    """
    rows: list[dict[str, Any]] = []
    lock_files: dict[str, dict[str, Any]] = lock["files"]
    rels = sorted(set(lock_files) | set(up_files))
    for rel in rels:
        meta = lock_files.get(rel)
        in_lock = meta is not None
        is_ref = rel.startswith("reference/")
        ref_list_known = not is_ref or ref_src is not None
        up_known = from_dir is not None and ref_list_known
        in_up = up_known and rel in up_files
        up_unknown = not (from_dir is not None and ref_list_known)

        owner = str(meta.get("owner", "host")) if meta is not None else owner_of(rel, manifest)
        local_path = proj / rel
        local_sha = sha256_file(local_path)
        lock_sha = str(meta["sha256"]) if meta is not None else None

        up_bytes: bytes | None = None
        up_sha: str | None = None
        if in_up:
            up_bytes = render_content(up_files[rel].read_bytes(), pname)
            up_sha = sha256_bytes(up_bytes)

        if not in_lock:
            # 仅上游有（up_known 为 False 时 rel 必在 up_files，而离线 up_files 为空）
            if local_sha is None:
                diff = _unified_diff(b"", up_bytes or b"", rel)
                rows.append(
                    _row(
                        rel,
                        owner=owner,
                        state="upstream_added",
                        lock_sha=None,
                        local_sha=None,
                        up_sha=up_sha,
                        up_unknown=False,
                        diff=diff,
                    )
                )
            elif local_sha == up_sha:
                rows.append(
                    _row(
                        rel,
                        owner=owner,
                        state="unchanged",
                        lock_sha=None,
                        local_sha=local_sha,
                        up_sha=up_sha,
                        up_unknown=False,
                    )
                )
            else:
                diff = _unified_diff(local_path.read_bytes(), up_bytes or b"", rel)
                rows.append(
                    _row(
                        rel,
                        owner=owner,
                        state="conflict",
                        lock_sha=None,
                        local_sha=local_sha,
                        up_sha=up_sha,
                        up_unknown=False,
                        diff=diff,
                    )
                )
            continue

        assert lock_sha is not None
        local_same = local_sha == lock_sha
        if up_known and not in_up:
            # 上游清单已知且不含此文件：上游已删
            if local_sha is None or local_same:
                diff = (
                    _unified_diff(local_path.read_bytes(), b"", rel) if local_path.is_file() else ""
                )
                rows.append(
                    _row(
                        rel,
                        owner=owner,
                        state="upstream_removed",
                        lock_sha=lock_sha,
                        local_sha=local_sha,
                        up_sha=None,
                        up_unknown=False,
                        diff=diff,
                    )
                )
            else:
                diff = _unified_diff(local_path.read_bytes(), b"", rel)
                rows.append(
                    _row(
                        rel,
                        owner=owner,
                        state="conflict",
                        lock_sha=lock_sha,
                        local_sha=local_sha,
                        up_sha=None,
                        up_unknown=False,
                        diff=diff,
                    )
                )
            continue

        up_same = (not up_known) or (up_sha == lock_sha)
        if local_same and up_same:
            state = "unchanged"
        elif local_same and not up_same:
            state = "upstream_changed"
        elif (not local_same) and up_same:
            state = "local_modified"
        else:
            state = "conflict"

        diff = ""
        if (
            state in ("conflict", "local_modified", "upstream_changed")
            and local_path.is_file()
            and up_bytes is not None
        ):
            diff = _unified_diff(local_path.read_bytes(), up_bytes, rel)
        rows.append(
            _row(
                rel,
                owner=owner,
                state=state,
                lock_sha=lock_sha,
                local_sha=local_sha,
                up_sha=up_sha,
                up_unknown=up_unknown,
                diff=diff,
            )
        )
    return rows
