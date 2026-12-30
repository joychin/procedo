"""批 3 DoD 端到端实测：真实 sdist → assets fetch → scaffold new → 真服务 conformance。

以及 E 文件本地修改 → check 报「本地已改」且 apply 不动它。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.slow
@pytest.mark.needs_http
def test_full_sdist_assets_new_server_conformance_loop(tmp_path: Path) -> None:
    # 1) 构建真实 sdist 并起一个模拟 PyPI JSON + simple 下载服务
    build_out = tmp_path / "dist"
    uv = shutil.which("uv")
    assert uv is not None
    proc = subprocess.run(
        [uv, "build", "--sdist", "--out-dir", str(build_out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    tgz = next(build_out.glob("procedo-*.tar.gz"))
    ver = tgz.name[len("procedo-") : -len(".tar.gz")]
    tgz_bytes = tgz.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            host, port = self.server.server_address[:2]
            base = f"http://{host}:{port}"
            if self.path.endswith("/json"):
                body = json.dumps(
                    {"urls": [{"packagetype": "sdist", "url": f"{base}/dl/{tgz.name}"}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/dl/"):
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(len(tgz_bytes)))
                self.end_headers()
                self.wfile.write(tgz_bytes)
                return
            self.send_response(404)
            self.end_headers()

    pypi = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    pypi_thread = Thread(target=pypi.serve_forever, daemon=True)
    pypi_thread.start()
    pypi_index = f"http://127.0.0.1:{pypi.server_address[1]}/simple"

    assets_dir = tmp_path / "procedo-src"
    proj_dir = tmp_path / "myapp"
    port = _free_port()
    db_file = proj_dir / "data" / "app.db"

    try:
        # 2) CLI assets fetch（走真实子命令层级 `procedo assets fetch`）
        r_fetch = subprocess.run(
            [
                sys.executable,
                "-m",
                "procedo.cli.app",
                "assets",
                "fetch",
                "--dest",
                str(assets_dir),
                "--version",
                ver,
                "--index-url",
                pypi_index,
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r_fetch.returncode == 0, r_fetch.stdout + r_fetch.stderr
        assert (assets_dir / "scaffold/templates/python-fastapi").is_dir()
        assert (assets_dir / "examples/todo_center/todo_center.py").is_file()

        # 3) CLI scaffold new（不带 --from 于 CWD 无仓库时？显式给 --from 验证解包目录）
        r_new = subprocess.run(
            [
                sys.executable,
                "-m",
                "procedo.cli.app",
                "scaffold",
                "new",
                str(proj_dir),
                "--from",
                str(assets_dir),
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r_new.returncode == 0, r_new.stdout + r_new.stderr

        # 4) 起真实服务 uvicorn（app.main:app 惰性默认应用，db 落 APP_DB）
        env = dict(
            os.environ,
            PYTHONPATH=str(proj_dir),
            APP_DB=str(db_file),
        )
        srv = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=proj_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            ready = False
            for _ in range(60):
                try:
                    resp = httpx.get(f"http://127.0.0.1:{port}/", timeout=2)
                    if resp.status_code == 200:
                        ready = True
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            assert ready, "生成项目 uvicorn 服务未就绪"

            # 5) 对运行中的服务跑 conformance CLI（把 base_url 指到本次随机端口）
            run_cfg = json.loads(
                (proj_dir / "procedo-conformance.json").read_text(encoding="utf-8")
            )
            run_cfg["app"]["base_url"] = f"http://127.0.0.1:{port}"
            run_cfg["engine"]["db_file"] = str(db_file)
            run_cfg_file = tmp_path / "run-conformance.json"
            run_cfg_file.write_text(
                json.dumps(run_cfg, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            r_conf = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "procedo.cli.app",
                    "conformance",
                    "run",
                    "-c",
                    str(run_cfg_file),
                    "--format",
                    "json",
                    "-o",
                    str(tmp_path / "conf_report.json"),
                ],
                cwd=proj_dir,
                capture_output=True,
                text=True,
                timeout=180,
            )
            report = json.loads((tmp_path / "conf_report.json").read_text(encoding="utf-8"))
            assert r_conf.returncode == 0 and report["ok"] is True, (
                r_conf.stdout + r_conf.stderr + json.dumps(report, ensure_ascii=False)[-1500:]
            )
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=10)
            except subprocess.TimeoutExpired:
                srv.kill()
    finally:
        pypi.shutdown()
        pypi.server_close()


@pytest.mark.needs_http
def test_dod_local_modified_e_file_not_overwritten(tmp_path: Path) -> None:
    from procedo.contrib.scaffold import apply_project, check_project, create_project

    proj = tmp_path / "modapp"
    create_project(proj, from_dir=REPO_ROOT)

    # 构造上游：E 文件上游改了；本地对同一文件另有修改 → 冲突不动
    up = tmp_path / "up"
    shutil.copytree(
        REPO_ROOT / "scaffold", up / "scaffold", ignore=shutil.ignore_patterns("__pycache__")
    )
    e_rel = "app/procedo_host.py"
    up_e = up / "scaffold/templates/python-fastapi" / e_rel
    up_e.write_text(up_e.read_text(encoding="utf-8") + "\n# upstream change\n", encoding="utf-8")

    local_e = proj / e_rel
    local_e.write_text(
        local_e.read_text(encoding="utf-8") + "\n# my custom code\n", encoding="utf-8"
    )

    rows = {r["path"]: r for r in check_project(proj, from_dir=up)}
    assert rows[e_rel]["state"] == "conflict"
    assert rows[e_rel]["owner"] == "engine"

    # 干净 git 下真 apply：冲突文件绝不被覆盖
    for cmd in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "t"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "init"],
    ):
        subprocess.run(cmd, cwd=proj, check=True, capture_output=True)

    res = apply_project(proj, from_dir=up)
    assert e_rel not in res["fast_forwarded"]
    assert "# my custom code" in local_e.read_text(encoding="utf-8")
    assert "# upstream change" not in local_e.read_text(encoding="utf-8")


def test_unpack_sdist_has_expected_layout(tmp_path: Path) -> None:
    """防回归：确认 lock 不把 `.procedo/scaffold.lock.json` 自身列入哈希（避免自含哈希死循环）。"""
    from procedo.contrib.scaffold import create_project

    target = tmp_path / "lockself"
    create_project(target, from_dir=REPO_ROOT)
    import json as _j

    lock = _j.loads((target / ".procedo/scaffold.lock.json").read_text(encoding="utf-8"))
    assert all(not k.startswith(".procedo/") for k in lock["files"])
