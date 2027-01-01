"""设计器子应用可挂载化 + 前端产物显式目录（todo_center/designer 拍板 A 第二批）。

回归来源：docs/product/todo-center-mountable-design.md §5——设计器必须以独立子应用
挂进宿主（state/异常处理器不污染宿主），dist-lib 由宿主显式给，不再按文件位置猜路径。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from examples.web.app import create_app, create_designer_app
from procedo.api import EngineConfig, ProcedoError, ProcessEngine


def _engine() -> ProcessEngine:
    return ProcessEngine(EngineConfig(db_file=":memory:"))


def _lib(tmp_path: Path) -> Path:
    lib = tmp_path / "dist-lib"
    lib.mkdir()
    (lib / "procedo-designer.es.js").write_text("// prebuilt lib\n", encoding="utf-8")
    return lib


def test_designer_subapp_isolates_state_and_error_mapping() -> None:
    """挂到 /designer 的子应用：路由/state/错误处理器都在子树内，宿主 409 映射不被覆盖。"""
    engine = _engine()
    sub = create_designer_app(engine)
    host = FastAPI()
    host.state.engine = "HOST_SENTINEL"

    @host.exception_handler(ProcedoError)
    async def _host_error(_request: object, exc: ProcedoError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"error": {"code": "host.mapped", "message": str(exc)}},
        )

    @host.get("/api/boom")
    def _boom() -> None:
        raise ProcedoError("host boom")

    host.mount("/designer", sub)
    try:
        with TestClient(host, raise_server_exceptions=False) as client:
            assert client.get("/designer/api/node-kinds").status_code == 200
            assert client.get("/designer/api/health").json() == {"status": "ok"}
            missing = client.get("/designer/api/definitions/no_such_code")
            assert missing.status_code == 404 and "detail" in missing.json()
            # 子应用的 /api 不会漏到宿主根路径
            assert client.get("/api/node-kinds").status_code == 404
            # 宿主自己的状态与错误映射原样保留
            assert host.state.engine == "HOST_SENTINEL"
            assert sub.state.engine is engine
            assert client.get("/api/boom").json() == {
                "error": {"code": "host.mapped", "message": "host boom"}
            }
    finally:
        engine.close()


def test_create_app_mounts_lib_only_when_explicit(tmp_path: Path) -> None:
    """dist-lib 显式给才挂 /designer-lib 与 /designer-demo；不给时两者都 404（不猜仓库路径）。"""
    lib = _lib(tmp_path)
    with TestClient(create_app(db_file=":memory:", designer_lib_dir=lib)) as client:
        assert client.get("/designer-lib/procedo-designer.es.js").text == "// prebuilt lib\n"
        demo = client.get("/designer-demo")
        assert demo.status_code == 200
        assert "mountProcedoDesigner" in demo.text and "apiBase: ''" in demo.text
        assert client.get("/designer-demo?code=leave").status_code == 200

    with TestClient(create_app(db_file=":memory:")) as client:
        assert client.get("/designer-demo").status_code == 404
        assert client.get("/designer-lib/procedo-designer.es.js").status_code == 404


def test_create_app_reads_lib_dir_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lib = _lib(tmp_path)
    monkeypatch.setenv("PROCEDO_DESIGNER_LIB", str(lib))
    with TestClient(create_app(db_file=":memory:")) as client:
        assert client.get("/designer-lib/procedo-designer.es.js").status_code == 200


def test_create_app_rejects_missing_lib_dir(tmp_path: Path) -> None:
    """显式给了不存在的目录＝配置错误，直接报错（静默跳过会让人对着空页面猜）。"""
    with pytest.raises(ProcedoError, match="设计器前端产物目录不存在"):
        create_app(db_file=":memory:", designer_lib_dir=tmp_path / "no_such_lib")
