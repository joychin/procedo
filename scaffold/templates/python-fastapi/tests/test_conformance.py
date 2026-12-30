"""跑宿主契约套件（E＝engine-owned）：临时库起 app → 调 run_conformance。"""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.main import create_app
from procedo.contrib.conformance import load_config, run_conformance
from procedo.contrib.conformance.transport import Reply


def test_host_contract(tmp_path: Path) -> None:
    app = create_app(tmp_path / "test.db")
    tc = TestClient(app)

    def transport(method: str, url: str, params: dict[str, str], headers: dict[str, str], json_body: Any) -> Reply:
        r = tc.request(method, url, params=params, headers=headers, json=json_body)
        try:
            body = r.json()
        except ValueError:
            body = None
        return Reply(status=r.status_code, body=body, text=r.text)

    cfg = load_config(Path(__file__).resolve().parents[1] / "procedo-conformance.json")
    cfg.oracle.db_file = str(tmp_path / "test.db")
    report = run_conformance(cfg, transport=transport)
    assert report.ok, report.render_text()
