"""REST 示例缺 APScheduler 时的优雅降级（拍板 2026-12-31 B）与非依赖异常不吞测试。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from examples.rest.app import create_app


def test_rest_degrades_with_warning_when_scheduler_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("PROCEDO_JOBS", raising=False)
    app = create_app(db_file=tmp_path / "rest_degrade.db")

    def _no_apscheduler(*args: object, **kwargs: object) -> None:
        raise ImportError(
            "后台轮询调度依赖 APScheduler（需安装 jobs extra）：pip install 'procedo[jobs]'"
        )

    monkeypatch.setattr(app.state.engine.jobs, "start", _no_apscheduler)
    with (
        caplog.at_level(logging.WARNING, logger="examples.rest.app"),
        TestClient(app) as client,
    ):
        assert client.get("/v2/health").status_code == 200
        assert client.get("/openapi.json").status_code == 200
    assert any(
        rec.levelno == logging.WARNING
        and "procedo[jobs]" in rec.message
        and "procedo tick" in rec.message
        for rec in caplog.records
    )


def test_rest_propagates_non_dependency_start_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("PROCEDO_JOBS", raising=False)
    app = create_app(db_file=tmp_path / "rest_strict.db")

    def _boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("scheduler internal boom")

    monkeypatch.setattr(app.state.engine.jobs, "start", _boom)
    with pytest.raises(RuntimeError, match="scheduler internal boom"), TestClient(app):
        pass
