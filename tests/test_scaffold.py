"""scaffold new/check/apply 与 assets fetch（JSON API + pip download 回退双路）测试。"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

from procedo.contrib.scaffold import apply_project, check_project, create_project, fetch_sdist
from procedo.contrib.scaffold.cli import app as scaffold_cli
from procedo.contrib.scaffold.cli import assets_app

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_fake_sdist_bytes(version: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        prefix = f"procedo-{version}"
        files = {
            f"{prefix}/pyproject.toml": (
                f'[project]\nname="procedo"\nversion="{version}"\n'.encode()
            ),
            f"{prefix}/examples/todo_center/todo_center.py": (
                b"# procedo-reference: todo_center@0.4.0\n"
            ),
            f"{prefix}/scaffold/templates/python-fastapi/manifest.json": (
                b'{"name":"python-fastapi","version":"1","owners":{},"default_owner":"host"}'
            ),
        }
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class _Server:
    def __init__(
        self,
        archive_bytes: bytes,
        version: str,
        serve_json: bool = True,
        simple_for_urllib: bool = True,
        simple_for_pip: bool = True,
    ) -> None:
        self.archive = archive_bytes
        self.version = version
        self.serve_json = serve_json
        self.simple_for_urllib = simple_for_urllib
        self.simple_for_pip = simple_for_pip
        self.urls: list[str] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                server.urls.append(self.path)
                base = f"http://{self.server.server_address[0]}:{self.server.server_address[1]}"
                if self.path.endswith("/json"):
                    if not server.serve_json:
                        self.send_response(404)
                        self.end_headers()
                        return
                    body = json.dumps(
                        {
                            "urls": [
                                {
                                    "packagetype": "sdist",
                                    "url": f"{base}/packages/procedo-{server.version}.tar.gz",
                                }
                            ]
                        }
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith("/packages/") and self.path.endswith(".tar.gz"):
                    body = server.archive
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.rstrip("/").endswith("/simple/procedo"):
                    ua = self.headers.get("User-Agent", "")
                    allowed = (
                        server.simple_for_pip if ua.startswith("pip") else server.simple_for_urllib
                    )
                    if not allowed:
                        self.send_response(404)
                        self.end_headers()
                        return
                    sha = hashlib.sha256(server.archive).hexdigest()
                    body = (
                        f'<html><body><a href="{base}/packages/procedo-{server.version}.tar.gz'
                        f'#sha256={sha}">procedo-{server.version}.tar.gz</a></body></html>'
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def index_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/simple"

    def __enter__(self) -> _Server:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def test_assets_fetch_json_api_success(tmp_path: Path) -> None:
    with _Server(_make_fake_sdist_bytes("9.9.9"), "9.9.9", serve_json=True) as srv:
        dest = tmp_path / "out"
        res = fetch_sdist(dest, version="9.9.9", index_url=srv.index_url)
        assert res.method == "json_api"
        assert res.version == "9.9.9"
        assert (dest / "pyproject.toml").is_file()
        assert (dest / "examples/todo_center/todo_center.py").is_file()
        assert (dest / "scaffold/templates/python-fastapi/manifest.json").is_file()
        # 单层根目录剥平：dest 直接是源码根
        assert not (dest / "procedo-9.9.9").exists()

        # 非空目录拒绝覆盖
        with pytest.raises(FileExistsError):
            fetch_sdist(dest, version="9.9.9", index_url=srv.index_url)


def test_assets_fetch_falls_back_to_simple_index(tmp_path: Path) -> None:
    """JSON API 404 → 自动回退 PEP 503 simple HTML 直链（真 HTTP、无需 pip）。"""
    with _Server(_make_fake_sdist_bytes("9.9.8"), "9.9.8", serve_json=False) as srv:
        dest = tmp_path / "fallback_html"
        res = fetch_sdist(dest, version="9.9.8", index_url=srv.index_url, timeout=15)
        assert res.method == "simple_index"
        assert len(res.notes) == 1 and "JSON API 不可用" in res.notes[0]
        assert (dest / "examples/todo_center/todo_center.py").is_file()


def test_assets_fetch_third_tier_pip_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """前两路都不可用时回退 pip download（校验命令参数 --no-deps --no-binary 与解包）。"""
    import subprocess as sp

    from procedo.contrib.scaffold import assets

    calls: list[list[str]] = []
    archive_bytes = _make_fake_sdist_bytes("9.9.7")

    def fake_run(cmd: list[str], **kwargs) -> sp.CompletedProcess[str]:
        calls.append(cmd)
        out_dir = Path(cmd[cmd.index("-d") + 1])
        (out_dir / "procedo-9.9.7.tar.gz").write_bytes(archive_bytes)
        return sp.CompletedProcess(cmd, 0, stdout="saved", stderr="")

    monkeypatch.setattr(
        assets, "_try_json_api", lambda *a, **k: (_ for _ in ()).throw(ValueError("no json"))
    )
    monkeypatch.setattr(
        assets, "_try_simple_index", lambda *a, **k: (_ for _ in ()).throw(ValueError("no html"))
    )
    monkeypatch.setattr(assets.subprocess, "run", fake_run)
    monkeypatch.setattr(assets.shutil, "which", lambda name: "/usr/bin/pip3")

    dest = tmp_path / "pip_out"
    res = fetch_sdist(dest, version="9.9.7", index_url="http://mirror.invalid/simple")
    assert res.method == "pip_download"
    assert len(calls) == 1
    cmd = calls[0]
    assert "--no-deps" in cmd and ":all:" in cmd and "procedo==9.9.7" in cmd
    assert "--index-url" in cmd and "http://mirror.invalid/simple" in cmd
    assert (dest / "examples/todo_center/todo_center.py").is_file()


def test_scaffold_new_lock_and_ownership(tmp_path: Path) -> None:
    target = tmp_path / "my-expense-app"
    lock = create_project(
        target,
        from_dir=REPO_ROOT,
        with_todo_center=True,
        with_designer=True,
    )
    assert lock["template"]["name"] == "python-fastapi"
    assert lock["project"] == "my-expense-app"
    assert ".procedo/scaffold.lock.json" not in lock["files"]
    assert "manifest.json" not in lock["files"]
    assert ".env.example" in lock["files"]
    assert lock["files"]["app/procedo_host.py"]["owner"] == "engine"
    assert lock["files"]["app/main.py"]["owner"] == "host"
    assert lock["files"]["app/business.py"]["owner"] == "host"
    assert lock["files"]["conformance/flows/__conformance_simple.json"]["owner"] == "engine"
    import procedo

    assert lock["reference"]["version"] == procedo.__version__
    import tomllib

    assert (
        lock["designer"]["version"]
        == json.loads((REPO_ROOT / "designer/package.json").read_text(encoding="utf-8"))["version"]
    )
    assert (
        lock["source"]["version"]
        == tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "version"
        ]
    )
    # designer 只记来源不拷文件
    assert not (target / "designer").exists()
    assert (target / "reference/todo_center/todo_center.py").is_file()
    assert "my-expense-app" in (target / "README.md").read_text(encoding="utf-8")
    assert "{{project_name}}" not in (target / "app/main.py").read_text(encoding="utf-8")

    on_disk = json.loads((target / ".procedo/scaffold.lock.json").read_text(encoding="utf-8"))
    assert on_disk["files"] == lock["files"]


def _make_upstream_copy(base: Path) -> Path:
    up = base / "up"
    up.mkdir(parents=True)
    shutil.copytree(
        REPO_ROOT / "scaffold",
        up / "scaffold",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return up


def test_check_four_states_and_apply_guards(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO_ROOT)
    up_root = _make_upstream_copy(tmp_path)
    up_tpl = up_root / "scaffold/templates/python-fastapi"

    # 改上游：一个 E 文件（可快进候选）、一个 H 文件（永不自动快进）
    up_e = up_tpl / "app/procedo_host.py"
    up_e.write_text(up_e.read_text(encoding="utf-8") + "\n# upstream E change\n", encoding="utf-8")
    up_h = up_tpl / "app/main.py"
    up_h.write_text(up_h.read_text(encoding="utf-8") + "\n# upstream H change\n", encoding="utf-8")

    # 再本地改另一个 E 文件制造冲突，改一个 H 文件制造本地已改
    e_conflict = proj / "app/procedo_engine.py"
    up_e2 = up_tpl / "app/procedo_engine.py"
    up_e2.write_text(
        up_e2.read_text(encoding="utf-8") + "\n# upstream engine change\n", encoding="utf-8"
    )
    e_conflict.write_text(
        e_conflict.read_text(encoding="utf-8") + "\n# local engine change\n", encoding="utf-8"
    )
    (proj / "app/business.py").write_text("# local only business\n", encoding="utf-8")

    rows = {r["path"]: r for r in check_project(proj, from_dir=up_root)}
    assert rows["app/procedo_host.py"]["state"] == "upstream_changed"
    assert rows["app/main.py"]["state"] == "upstream_changed"  # H 上游也变了
    assert rows["app/procedo_engine.py"]["state"] == "conflict"
    assert rows["app/business.py"]["state"] == "local_modified"
    assert rows["app/schema.sql"]["state"] == "unchanged"

    # 离线 check（无 --from）：区分本地改动，upstream_unknown=True
    offline = {r["path"]: r for r in check_project(proj)}
    assert offline["app/business.py"]["state"] == "local_modified"
    assert offline["app/procedo_host.py"]["state"] == "unchanged"
    assert all(r["upstream_unknown"] for r in offline.values())

    # dry-run 非 git 目录也可跑，且不改盘
    before = (proj / "app/procedo_host.py").read_bytes()
    dry = apply_project(proj, from_dir=up_root, dry_run=True)
    assert dry["would_fast_forward"] == ["app/procedo_host.py"]
    assert (proj / "app/procedo_host.py").read_bytes() == before

    # 非 git 目录真 apply 拒绝
    with pytest.raises(RuntimeError, match="git"):
        apply_project(proj, from_dir=up_root)

    # git 工作区不干净拒绝
    for cmd in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "t"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "init"],
    ):
        subprocess.run(cmd, cwd=proj, check=True, capture_output=True)
    # 提交后新造未提交改动 → 脏工作区拒绝
    (proj / "README.md").write_text(
        (proj / "README.md").read_text() + "\nlocal edit\n", encoding="utf-8"
    )
    with pytest.raises(RuntimeError, match="不干净"):
        apply_project(proj, from_dir=up_root)

    # 提交后干净 → 真 apply 只快进 E 的 upstream_changed
    for cmd in (["git", "add", "-A"], ["git", "commit", "-q", "-m", "dirty work"]):
        subprocess.run(cmd, cwd=proj, check=True, capture_output=True)
    res = apply_project(proj, from_dir=up_root)
    assert res["fast_forwarded"] == ["app/procedo_host.py"]
    assert "# upstream E change" in (proj / "app/procedo_host.py").read_text(encoding="utf-8")
    # H 上游变了不动；E 本地已改/冲突不动；H 本地已改不动
    assert "# upstream H change" not in (proj / "app/main.py").read_text(encoding="utf-8")
    assert "# local engine change" in (proj / "app/procedo_engine.py").read_text(encoding="utf-8")
    assert "# upstream engine change" not in (proj / "app/procedo_engine.py").read_text(
        encoding="utf-8"
    )
    assert (proj / "app/business.py").read_text(encoding="utf-8") == "# local only business\n"
    assert "conformance run" in res["next_step"]
    assert res["unhandled_conflicts"]

    # 锁文件更新后，已快进文件再查应为 unchanged，其余状态保持
    rows2 = {r["path"]: r for r in check_project(proj, from_dir=up_root)}
    assert rows2["app/procedo_host.py"]["state"] == "unchanged"
    assert rows2["app/procedo_engine.py"]["state"] == "conflict"


def test_cli_scaffold_and_assets_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    target = tmp_path / "cliapp"
    r = runner.invoke(
        scaffold_cli, ["new", str(target), "--from", str(REPO_ROOT), "--with", "designer"]
    )
    assert r.exit_code == 0, r.stdout
    assert "锁文件" in r.stdout

    r2 = runner.invoke(scaffold_cli, ["check", str(target), "--from", str(REPO_ROOT)])
    assert r2.exit_code == 0 and "未变" in r2.stdout

    r3 = runner.invoke(scaffold_cli, ["apply", str(target), "--from", str(REPO_ROOT), "--dry-run"])
    assert r3.exit_code == 0 and "conformance" in r3.stdout

    with _Server(_make_fake_sdist_bytes("8.8.8"), "8.8.8", serve_json=True) as srv:
        dest = tmp_path / "assets"
        r4 = runner.invoke(
            assets_app,
            ["fetch", "--dest", str(dest), "--version", "8.8.8", "--index-url", srv.index_url],
        )
        assert r4.exit_code == 0, r4.stdout
        assert (dest / "pyproject.toml").is_file()


def test_scaffold_cli_mounted_on_procedo_cli() -> None:
    from procedo.cli.app import app as main_app

    names = {g.name for g in main_app.registered_groups}
    assert {"scaffold", "assets", "conformance"} <= names
