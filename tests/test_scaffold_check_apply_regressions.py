"""F-P2-03 回归：check/apply 覆盖上游新增/删除、有未处理项不推进模板版本、锁版本读真实源。

含 2026-12-31 review 走查修复（P1）：reference 全树扫描按锁内既有 reference 项门控——
未引入 todo_center 的项目不再被上游参考实现卡住模板版本。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from procedo.contrib.scaffold import apply_project, check_project, create_project
from procedo.contrib.scaffold.cli import app as scaffold_cli

E_OWNERS = {
    "app/e_keep.py": "engine",
    "app/e_gone.py": "engine",
    "app/e_conflict.py": "engine",
    "app/new_e_added.py": "engine",
}


def _write_source(
    root: Path,
    *,
    version: str,
    designer_ver: str | None,
    manifest_ver: str,
    files: dict[str, str],
    owners: dict[str, str] | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname="procedo"\nversion="{version}"\n', encoding="utf-8"
    )
    if designer_ver is not None:
        (root / "designer").mkdir(parents=True, exist_ok=True)
        (root / "designer/package.json").write_text(
            json.dumps({"name": "procedo-designer", "version": designer_ver}), encoding="utf-8"
        )
    tpl = root / "scaffold" / "templates" / "python-fastapi"
    tpl.mkdir(parents=True, exist_ok=True)
    manifest = {
        "name": "python-fastapi",
        "version": manifest_ver,
        "owners": owners or E_OWNERS,
        "default_owner": "host",
    }
    (tpl / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, content in files.items():
        p = tpl / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def _git_clean_init(proj: Path) -> None:
    for cmd in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "t"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "init"],
    ):
        subprocess.run(cmd, cwd=proj, check=True, capture_output=True)


def _v1_files() -> dict[str, str]:
    return {
        "app/e_keep.py": "# engine v1 keep\n",
        "app/e_gone.py": "# engine v1 gone\n",
        "app/e_conflict.py": "# engine v1 conflict\n",
        "app/h_gone.py": "# host v1 gone\n",
        "app/h_rm_mod.py": "# host v1 remove-but-local-mod\n",
    }


def _up_v2_files(*, with_h_changes: bool = True) -> dict[str, str]:
    files = {
        "app/e_keep.py": "# engine v2 keep for {{project_name}}\n",
        "app/e_conflict.py": "# engine v2 conflict\n",
        "app/new_e_added.py": "# engine new E for {{project_name}}\n",
    }
    if with_h_changes:
        files["app/new_h_added.py"] = "# host new H\n"
    return files


def _mixed_env(tmp_path: Path) -> tuple[Path, Path]:
    src_v1 = _write_source(
        tmp_path / "src_v1",
        version="0.4.0",
        designer_ver="1.2.3",
        manifest_ver="1",
        files=_v1_files(),
    )
    proj = tmp_path / "proj"
    create_project(proj, from_dir=src_v1)
    up_v2 = _write_source(
        tmp_path / "up_v2",
        version="0.5.0",
        designer_ver="2.0.0",
        manifest_ver="2",
        files=_up_v2_files(with_h_changes=True),
    )
    (proj / "app/e_conflict.py").write_text(
        "# engine v1 conflict\n# local engine edit\n", encoding="utf-8"
    )
    (proj / "app/h_rm_mod.py").write_text(
        "# host v1 remove-but-local-mod\n# local h edit\n", encoding="utf-8"
    )
    return proj, up_v2


def test_f_p2_03_create_lock_reads_real_source_and_designer_versions(tmp_path: Path) -> None:
    src = _write_source(
        tmp_path / "src",
        version="0.4.7",
        designer_ver="5.6.7",
        manifest_ver="1",
        files={"app/e_keep.py": "# keep\n"},
    )
    lock = create_project(tmp_path / "p1", from_dir=src, with_designer=True)
    assert lock["source"]["version"] == "0.4.7"
    assert lock["designer"]["version"] == "5.6.7"
    assert "5.6.7" in lock["_messages"][0]

    # 源缺 designer/package.json 时记 unknown 并如实提示，绝不冒充引擎版本
    src_no_dsg = _write_source(
        tmp_path / "src_no_dsg",
        version="0.4.7",
        designer_ver=None,
        manifest_ver="1",
        files={"app/e_keep.py": "# keep\n"},
    )
    lock2 = create_project(tmp_path / "p2", from_dir=src_no_dsg, with_designer=True)
    assert lock2["designer"]["version"] == "unknown"
    assert "unknown" in lock2["_messages"][0]


def test_f_p2_03_check_reports_upstream_added_removed_and_offline_unknown(
    tmp_path: Path,
) -> None:
    proj, up_v2 = _mixed_env(tmp_path)
    rows = {r["path"]: r for r in check_project(proj, from_dir=up_v2)}
    expected_keys = {
        "path",
        "owner",
        "state",
        "local_missing",
        "upstream_unknown",
        "sha256_lock",
        "sha256_local",
        "sha256_upstream",
        "diff",
    }
    assert all(expected_keys <= set(r) for r in rows.values())

    assert rows["app/new_e_added.py"]["state"] == "upstream_added"
    assert rows["app/new_e_added.py"]["local_missing"] is True
    assert rows["app/new_e_added.py"]["sha256_lock"] is None
    assert rows["app/new_h_added.py"]["state"] == "upstream_added"
    assert rows["app/new_h_added.py"]["owner"] == "host"
    assert rows["app/e_gone.py"]["state"] == "upstream_removed"
    assert rows["app/e_gone.py"]["sha256_upstream"] is None
    assert rows["app/h_gone.py"]["state"] == "upstream_removed"
    assert rows["app/h_gone.py"]["owner"] == "host"
    assert rows["app/h_rm_mod.py"]["state"] == "conflict"  # 本地改过 + 上游删 → 冲突不删
    assert rows["app/e_conflict.py"]["state"] == "conflict"
    assert rows["app/e_keep.py"]["state"] == "upstream_changed"

    # 离线模式（不给 --from）绝不报 upstream_added/removed，一律 upstream_unknown=True
    offline = check_project(proj)
    assert all(r["upstream_unknown"] is True for r in offline)
    assert all(r["state"] not in ("upstream_added", "upstream_removed") for r in offline)
    assert all(r["path"] != "app/new_e_added.py" for r in offline)


def test_f_p2_03_apply_syncs_e_added_removed_but_blocks_version_on_unhandled(
    tmp_path: Path,
) -> None:
    proj, up_v2 = _mixed_env(tmp_path)
    lock_path = proj / ".procedo/scaffold.lock.json"
    before_lock = lock_path.read_bytes()

    dry = apply_project(proj, from_dir=up_v2, dry_run=True)
    assert set(dry["would_fast_forward"]) == {
        "app/e_keep.py",
        "app/e_gone.py",
        "app/new_e_added.py",
    }
    assert lock_path.read_bytes() == before_lock
    assert (proj / "app/e_gone.py").is_file() and not (proj / "app/new_e_added.py").exists()

    _git_clean_init(proj)
    res = apply_project(proj, from_dir=up_v2, dry_run=False)
    assert res["template_version_advanced"] is False
    on_disk_lock = json.loads(lock_path.read_text(encoding="utf-8"))
    assert on_disk_lock["template"]["version"] == "1"  # 有未解决项不虚报升级到 2

    # E 新增落盘并渲染占位 + 入锁；E 删除从磁盘和锁里移除
    added = proj / "app/new_e_added.py"
    assert added.is_file() and proj.name in added.read_text(encoding="utf-8")
    assert on_disk_lock["files"]["app/new_e_added.py"]["owner"] == "engine"
    assert not (proj / "app/e_gone.py").exists()
    assert "app/e_gone.py" not in on_disk_lock["files"]
    assert "v2 keep" in (proj / "app/e_keep.py").read_text(encoding="utf-8")

    # H 新增/删除、本地改过的上游删除、冲突一律不碰
    assert not (proj / "app/new_h_added.py").exists()
    assert (proj / "app/h_gone.py").is_file()
    assert "local h edit" in (proj / "app/h_rm_mod.py").read_text(encoding="utf-8")
    assert "local engine edit" in (proj / "app/e_conflict.py").read_text(encoding="utf-8")

    unhandled_by_path: dict[str, dict[str, Any]] = {
        i["path"]: i for i in res["unhandled_conflicts"]
    }
    assert unhandled_by_path["app/new_h_added.py"]["state"] == "upstream_added"
    assert unhandled_by_path["app/h_gone.py"]["state"] == "upstream_removed"


def test_f_p2_03_apply_advances_template_version_when_unhandled_empty(tmp_path: Path) -> None:
    src_v1 = _write_source(
        tmp_path / "s1",
        version="0.4.0",
        designer_ver="1.0.0",
        manifest_ver="1",
        files=_v1_files(),
    )
    proj = tmp_path / "clean_proj"
    create_project(proj, from_dir=src_v1)
    # 仅 E 变更：H 上游保持不变
    up_clean_files = dict(_v1_files())
    up_clean_files.update(
        {
            "app/e_keep.py": "# engine v2 keep for {{project_name}}\n",
            "app/new_e_added.py": "# new E\n",
        }
    )
    del up_clean_files["app/e_gone.py"]
    up = _write_source(
        tmp_path / "up_clean",
        version="0.5.0",
        designer_ver="2.0.0",
        manifest_ver="2",
        files=up_clean_files,
    )
    _git_clean_init(proj)
    res = apply_project(proj, from_dir=up, dry_run=False)
    assert res["unhandled_conflicts"] == []
    assert res["template_version_advanced"] is True
    on_disk_lock = json.loads((proj / ".procedo/scaffold.lock.json").read_text(encoding="utf-8"))
    assert on_disk_lock["template"]["version"] == "2"
    after = {r["path"]: r["state"] for r in check_project(proj, from_dir=up)}
    assert set(after.values()) == {"unchanged"}


def test_f_p2_03_cli_check_and_apply_handle_new_states(tmp_path: Path) -> None:
    proj, up_v2 = _mixed_env(tmp_path)
    _git_clean_init(proj)
    runner = CliRunner()

    r_text = runner.invoke(scaffold_cli, ["check", str(proj), "--from", str(up_v2)])
    assert r_text.exit_code == 0, r_text.stdout
    assert "上游新增" in r_text.stdout and "上游已删" in r_text.stdout
    assert "上游新增 2" in r_text.stdout and "上游已删 2" in r_text.stdout

    r_json = runner.invoke(
        scaffold_cli, ["check", str(proj), "--from", str(up_v2), "--format", "json"]
    )
    assert r_json.exit_code == 0
    data = json.loads(r_json.stdout)
    states = {d["path"]: d["state"] for d in data}
    assert states["app/new_e_added.py"] == "upstream_added"
    assert states["app/e_gone.py"] == "upstream_removed"

    r_dry = runner.invoke(scaffold_cli, ["apply", str(proj), "--from", str(up_v2), "--dry-run"])
    assert r_dry.exit_code == 0, r_dry.stdout
    assert "conformance" in r_dry.stdout

    r_apply = runner.invoke(scaffold_cli, ["apply", str(proj), "--from", str(up_v2)])
    assert r_apply.exit_code == 0, r_apply.stdout
    assert "模板版本保持 1" in r_apply.stdout


def test_review_reference_scan_gated_by_lock_entries(tmp_path: Path) -> None:
    """2026-12-31 review P1 回归：未引入 todo_center 的项目不被上游 reference 树卡死。

    修前 ``_upstream_map`` 无条件扫描上游 ``examples/todo_center``，锁内无 reference 项的
    项目把整套参考实现判成 host 归属 ``upstream_added`` → apply 恒 unhandled →
    ``template.version`` 永不推进。上游仅推版本号、模板文件零变更时也必须能干净快进。
    """
    src_v1 = _write_source(
        tmp_path / "s1",
        version="0.4.0",
        designer_ver=None,
        manifest_ver="1",
        files=_v1_files(),
    )
    proj = tmp_path / "plain_proj"
    create_project(proj, from_dir=src_v1)
    # 上游模板文件与 v1 全同（零变更、无增删），仅版本号推进，但带 reference 树
    up = _write_source(
        tmp_path / "up_ref",
        version="0.5.0",
        designer_ver="2.0.0",
        manifest_ver="2",
        files=_v1_files(),
    )
    ref_dir = up / "examples" / "todo_center"
    ref_dir.mkdir(parents=True)
    (ref_dir / "todo_center.py").write_text(
        "# procedo-reference: todo_center@0.5.0\n# upstream reference\n", encoding="utf-8"
    )

    rows = {r["path"]: r for r in check_project(proj, from_dir=up)}
    assert not any(p.startswith("reference/") for p in rows), sorted(rows)

    _git_clean_init(proj)
    res = apply_project(proj, from_dir=up, dry_run=False)
    assert res["unhandled_conflicts"] == []
    assert res["template_version_advanced"] is True
    on_disk_lock = json.loads((proj / ".procedo/scaffold.lock.json").read_text(encoding="utf-8"))
    assert on_disk_lock["template"]["version"] == "2"
    assert not (proj / "reference").exists()


def test_review_todo_center_project_keeps_reference_delta(tmp_path: Path) -> None:
    """2026-12-31 review P1 回归：门控不误伤——已引入 todo_center 的项目仍对拍 reference 树。"""
    src_v1 = _write_source(
        tmp_path / "s1",
        version="0.4.0",
        designer_ver=None,
        manifest_ver="1",
        files=_v1_files(),
    )
    ref_v1 = src_v1 / "examples" / "todo_center"
    ref_v1.mkdir(parents=True)
    (ref_v1 / "todo_center.py").write_text(
        "# procedo-reference: todo_center@0.4.0\n# ref v1\n", encoding="utf-8"
    )
    proj = tmp_path / "ref_proj"
    create_project(proj, from_dir=src_v1, with_todo_center=True)

    up_files = dict(_v1_files())
    up_files["app/e_keep.py"] = "# engine v2 keep for {{project_name}}\n"
    up = _write_source(
        tmp_path / "up2",
        version="0.5.0",
        designer_ver="2.0.0",
        manifest_ver="2",
        files=up_files,
    )
    (up / "examples" / "todo_center").mkdir(parents=True)
    (up / "examples" / "todo_center" / "todo_center.py").write_text(
        "# procedo-reference: todo_center@0.5.0\n# ref v2 changed\n", encoding="utf-8"
    )

    rows = {r["path"]: r for r in check_project(proj, from_dir=up)}
    assert rows["reference/todo_center/todo_center.py"]["state"] == "upstream_changed"

    _git_clean_init(proj)
    res = apply_project(proj, from_dir=up, dry_run=False)
    # reference 归 host：上游改了也不碰；有未处理项不推进模板版本
    assert "# ref v1" in (proj / "reference/todo_center/todo_center.py").read_text(encoding="utf-8")
    assert res["template_version_advanced"] is False
    assert any(
        i["path"] == "reference/todo_center/todo_center.py" for i in res["unhandled_conflicts"]
    )
