"""批 3 核心依赖瘦身守卫：传输面/可选调度/迁移依赖不进核心安装面。"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_core_dependencies_and_extras_shape() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    proj = data["project"]
    names = [dep.split(">")[0].split("=")[0].strip().lower() for dep in proj["dependencies"]]
    assert set(names) == {
        "pyyaml",
        "pydantic",
        "sqlalchemy",
        "typer",
        "rich",
        "cel-python",
        "jsonschema",
    }
    extras = proj["optional-dependencies"]
    assert any(d.startswith("apscheduler") for d in extras["jobs"])
    assert any(d.startswith("alembic") for d in extras["migrations"])
    assert any(d.startswith("fastapi") for d in extras["conformance"])
    assert any(d.startswith("httpx") for d in extras["callers"])  # contrib 调用器的 HTTP 客户端
    dev_names = " ".join(data["dependency-groups"]["dev"])
    for pkg in ("fastapi", "uvicorn", "mcp", "apscheduler", "alembic"):
        assert pkg in dev_names  # 仓库内开发与示例测试默认全量可跑


def test_engine_runs_without_optional_and_transport_packages() -> None:
    code = r"""
import sys

BLOCKED = ("fastapi", "uvicorn", "mcp", "apscheduler", "alembic")


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == b or fullname.startswith(b + ".") for b in BLOCKED):
            raise ModuleNotFoundError(f"blocked for test: {fullname}", name=fullname)
        return None


sys.meta_path.insert(0, Blocker())
import procedo.api as api

e = api.ProcessEngine()
spec = {
    "code": "core_only",
    "name": "core_only",
    "nodes": [
        {"code": "s", "kind": "start"},
        {"code": "t", "kind": "user_task", "assignee": "'u1'"},
        {"code": "e", "kind": "end"},
    ],
    "flows": [{"source": "s", "target": "t"}, {"source": "t", "target": "e"}],
}
e.repository.deploy(api.load_definition(spec, api.create_registry()))
e.jobs.tick()
try:
    e.jobs.start()
except ImportError as exc:
    assert "procedo[jobs]" in str(exc)
else:
    raise AssertionError("jobs.start should raise ImportError without apscheduler")
loaded = {m.split(".")[0] for m in sys.modules}
assert not (loaded & set(BLOCKED)), loaded & set(BLOCKED)
e.close()
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)
