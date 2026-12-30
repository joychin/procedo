"""conformance 真服务器 + CLI + pytest --pyargs 冒烟（批 2 §4.2 双入口）。

默认排除（needs_http），显式开门：``uv run pytest -m needs_http tests/test_conformance_cli.py``。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from examples.todo_center.todo_center import create_app
from procedo.contrib.conformance.badhost import create_badhost

pytestmark = pytest.mark.needs_http


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_uvicorn(app, port: int):
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    config.load()

    class _Server(uvicorn.Server):
        def override_signal(self, slot: int) -> None:
            pass

    server = _Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(60):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=2)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        pytest.fail("uvicorn 未在预期时间内就绪")
    return server, thread


def test_real_http_cli_and_pytest_pyargs(tmp_path: Path) -> None:
    port = _free_port()
    app = create_app(tmp_path)
    server, thread = _start_uvicorn(app, port)
    try:
        cfg_file = tmp_path / "procedo-conformance.json"
        cfg_file.write_text(
            json.dumps(
                {
                    "app": {
                        "base_url": f"http://127.0.0.1:{port}",
                        "auth": {"type": "query", "name": "as"},
                        "routes": {
                            "todos": ["GET", "/api/todos"],
                            "act": ["POST", "/api/todos/{task_id}/{action}"],
                            "evidence": ["GET", "/api/evidence/{instance_id}"],
                            "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
                            "page": ["GET", "/"],
                        },
                    },
                    "engine": {"mode": "db", "db_file": str(tmp_path / "procedo.db")},
                    "world": {"start": "engine"},
                    "allow_withdraw": True,
                    "waivers": {"card.callback_safety": "参考实现未挂卡片适配器"},
                }
            ),
            encoding="utf-8",
        )
        out_json = tmp_path / "report.json"
        cli_run = subprocess.run(
            [
                sys.executable,
                "-m",
                "procedo.cli.app",
                "conformance",
                "run",
                "-c",
                str(cfg_file),
                "--format",
                "json",
                "-o",
                str(out_json),
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert cli_run.returncode == 0, cli_run.stdout + cli_run.stderr
        payload = json.loads(out_json.read_text(encoding="utf-8"))
        assert payload["ok"] is True and payload["summary"]["pass"] == 13

        env = dict(os.environ, PROCEDO_CONFORMANCE_CONFIG=str(cfg_file))
        py_run = subprocess.run(
            [sys.executable, "-m", "pytest", "--pyargs", "procedo.contrib.conformance", "-m", ""],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert py_run.returncode == 0, py_run.stdout + py_run.stderr
        assert "14 passed" in py_run.stdout
    finally:
        server.should_exit = True
        thread.join(10)


def test_real_http_cli_nonzero_on_badhost(tmp_path: Path) -> None:
    port = _free_port()
    db_file = str(tmp_path / "bad.db")
    app = create_badhost(db_file, "no_403")
    server, thread = _start_uvicorn(app, port)
    try:
        cfg_file = tmp_path / "procedo-conformance.json"
        cfg_file.write_text(
            json.dumps(
                {
                    "app": {
                        "base_url": f"http://127.0.0.1:{port}",
                        "auth": {"type": "query", "name": "as"},
                        "routes": {
                            "todos": ["GET", "/api/todos"],
                            "act": ["POST", "/api/todos/{task_id}/{action}"],
                            "evidence": ["GET", "/api/evidence/{instance_id}"],
                            "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
                            "page": ["GET", "/"],
                        },
                    },
                    "engine": {"mode": "db", "db_file": db_file},
                    "allow_withdraw": True,
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "procedo.cli.app",
                "conformance",
                "run",
                "-c",
                str(cfg_file),
                "--format",
                "json",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert proc.returncode == 1, proc.stdout + proc.stderr
        start = proc.stdout.index("{")
        payload = json.loads(proc.stdout[start:])
        assert payload["ok"] is False
        failed = {c["id"] for c in payload["cases"] if c["status"] == "fail"}
        assert failed == {"authz.not_assignee_403"}
    finally:
        server.should_exit = True
        thread.join(10)
