"""todo_center 可挂载化回归测试（拍板 A）。

设计文档：docs/product/todo-center-mountable-design.md
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from procedo.api import (
    EngineConfig,
    ProcedoError,
    ProcessEngine,
    StaticOrgDirectory,
    create_registry,
    load_definition,
)
from procedo.contrib import cel_vocabulary
from procedo.contrib.scaffold import create_project

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "scaffold" / "templates" / "python-fastapi"
EXAMPLE_DIR = REPO / "examples" / "todo_center"
STATIC_NAMES = ("index.html", "app.js", "todo-center.css", "mobile.html", "mobile.js", "mobile.css")


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _example_module() -> ModuleType:
    return _load(EXAMPLE_DIR / "todo_center.py", "todo_center_mountable_example")


def _make_engine(db_file: str | Path = ":memory:") -> ProcessEngine:
    module = _example_module()
    org = StaticOrgDirectory.from_dict(module.ORG)
    engine = ProcessEngine(
        EngineConfig(
            db_file=str(db_file),
            org=org,
            expression_functions=cel_vocabulary(org),
        )
    )
    engine.repository.deploy(load_definition(json.dumps(module.FLOW), create_registry()))
    return engine


def test_e_router_and_static_shell_single_authority_and_owners() -> None:
    """E 路由与页面壳唯一权威源在模板，参考实现持逐字节副本；E/H 归属明确。"""
    assert (EXAMPLE_DIR / "procedo_host.py").read_bytes() == (
        TEMPLATE / "app" / "procedo_host.py"
    ).read_bytes()
    assert (EXAMPLE_DIR / "procedo_designer.py").read_bytes() == (
        TEMPLATE / "app" / "procedo_designer.py"
    ).read_bytes()
    assert (EXAMPLE_DIR / "static" / "designer" / "view.html").read_bytes() == (
        TEMPLATE / "static" / "designer" / "view.html"
    ).read_bytes()
    for name in STATIC_NAMES:
        assert (EXAMPLE_DIR / "static" / "todo-center" / name).read_bytes() == (
            TEMPLATE / "static" / "todo-center" / name
        ).read_bytes(), f"static/todo-center/{name} 与模板权威源不一致"

    manifest = json.loads((TEMPLATE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["owners"]["app/procedo_host.py"] == "engine"
    assert manifest["owners"]["app/procedo_designer.py"] == "engine"
    assert manifest["owners"]["static/todo-center"] == "host"
    assert manifest["owners"]["static/designer"] == "host"

    # 页面壳四视图 + 证据检索；业务端点全部从 BOOT.routes 注入（不写死 /api 前缀）
    html = (TEMPLATE / "static" / "todo-center" / "index.html").read_text(encoding="utf-8")
    for nav in ("todo", "done", "mine", "cc", "evidence"):
        assert f'data-nav="{nav}"' in html
    mobile_html = (TEMPLATE / "static" / "todo-center" / "mobile.html").read_text(encoding="utf-8")
    for tab in ("todo", "done", "mine", "me"):
        assert f'data-tab="{tab}"' in mobile_html
    for hardcoded in ("'/api/todos'", '"/api/todos"', "/api/cc", "/api/my-instances"):
        for name in ("app.js", "mobile.js"):
            text = (TEMPLATE / "static" / "todo-center" / name).read_text(encoding="utf-8")
            assert hardcoded not in text, f"{name} 写死了端点路径：{hardcoded}"

    # 只读设计器：页面壳占位符由宿主替换；链接 URL 只从 BOOT.designer 取，不写死页面路径
    view = (TEMPLATE / "static" / "designer" / "view.html").read_text(encoding="utf-8")
    assert "__DESIGNER_LIB_PREFIX__" in view and "__DESIGNER_API_BASE__" in view
    assert "mode: 'readonly'" in view and "definitionCode: code || null" in view
    for name in ("app.js", "mobile.js"):
        text = (TEMPLATE / "static" / "todo-center" / name).read_text(encoding="utf-8")
        assert "BOOT.designer" in text and "designerLinkHtml" in text
        assert "/designer-view" not in text, f"{name} 写死了设计器页面路径"

    import shutil

    node = shutil.which("node")
    if node is not None:
        for name in ("app.js", "mobile.js"):
            proc = subprocess.run(
                [node, "--check", str(TEMPLATE / "static" / "todo-center" / name)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert proc.returncode == 0, (name, proc.stderr)


def test_build_router_pure_json_with_prefix_never_mutates_host_app() -> None:
    """E build_router 只产 router：不写 state、不装异常处理器、不占 / 与旧 /api 路径。"""
    host = FastAPI()
    host.state.engine = "HOST_SENTINEL"

    @host.exception_handler(ProcedoError)
    async def _host_error(_request: object, exc: ProcedoError) -> object:
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=409,
            content={"error": {"code": "host.mapped", "message": str(exc)}},
        )

    @host.get("/api/boom")
    def _boom() -> None:
        raise ProcedoError("host boom")

    module = _load(TEMPLATE / "app" / "procedo_host.py", "template_procedo_host")
    engine = _make_engine()
    try:
        router = module.build_router(engine, lambda request: "u_bob", api_prefix="/work")
        host.include_router(router)
        assert host.state.engine == "HOST_SENTINEL"
        with TestClient(host, raise_server_exceptions=False) as client:
            ok = client.get("/work/todos")
            assert ok.status_code == 200 and ok.json()["user"] == "u_bob"
            assert client.get("/work/cc").status_code == 200
            assert client.get("/api/todos").status_code == 404
            assert client.get("/").status_code == 404
            assert client.get("/api/boom").json() == {
                "error": {"code": "host.mapped", "message": "host boom"}
            }
            # E 抛的 HTTPException(404) 不被私装成宿主错误体；引擎 ProcedoError 则交给宿主处理器
            missing = client.post("/work/todos/no_such_task/complete", json={})
            assert missing.status_code == 404 and "detail" in missing.json()
            domain_err = client.post("/work/done/no_such_task/withdraw", json={})
            assert domain_err.status_code == 409 and "error" in domain_err.json()
    finally:
        engine.close()


def test_example_coexists_with_designer_subapp_and_custom_prefix(tmp_path: Path) -> None:
    """同一宿主进程：todo_center 自定义前缀 + designer 子应用，错误映射与 state 互不串台。"""
    from examples.web.app import register_designer_routes

    module = _example_module()
    engine = _make_engine(tmp_path / "shared.db")
    # 本用例手工挂设计师子应用，关掉参考实现的缺省挂载（避免同一路径两个 mount）
    app = module.create_app(str(tmp_path / "tc"), engine=engine, api_prefix="/work", designer=False)

    designer_app = FastAPI()
    register_designer_routes(designer_app, engine, definitions_dir=str(tmp_path / "drafts"))
    app.mount("/designer", designer_app)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            iid = client.post(
                "/api/claims?as=u_zhang", json={"amount": 800, "reason": "出差"}
            ).json()["instance_id"]
            items = client.get("/work/todos?as=u_bob").json()["items"]
            task = next(i for i in items if i["instance_id"] == iid)
            forbidden = client.post(
                f"/work/todos/{task['task_id']}/complete?as=u_zhang",
                json={"actor": "u_bob"},
            )
            assert forbidden.status_code == 403
            assert forbidden.json()["error"]["code"] == "host.403"

            # 页面 HTML 引用同一前缀下的 todos JSON 端点（C14 同源）
            html = client.get("/").text
            assert "/work/todos" in html and "/static/todo-center/app.js" in html
            assert '"/api/todos"' not in html

            # 移动端入口用同一 BOOT / 同一前缀端点
            mobile = client.get("/m").text
            assert "/work/todos" in mobile and "/static/todo-center/mobile.js" in mobile
            assert '"/api/todos"' not in mobile

            # 设计器子应用端点与异常处理器在 /designer 子树内工作，不影响宿主
            assert client.get("/designer/api/node-kinds").status_code == 200
            d404 = client.get("/designer/api/definitions/no_such_code")
            assert d404.status_code == 404 and "detail" in d404.json()

            missing_task = client.post("/work/todos/no_such/complete?as=u_bob", json={})
            assert missing_task.status_code == 404 and "error" in missing_task.json()
            assert getattr(app.state, "engine", None) is None
    finally:
        engine.close()


def test_example_accepts_external_login_resolver(tmp_path: Path) -> None:
    """current_user 注入后查询参数、body.actor 都不采信，actor 只取宿主登录解析结果。"""
    module = _example_module()
    engine = _make_engine(tmp_path / "external.db")
    who = {"user": "u_zhang"}
    app = module.create_app(
        str(tmp_path / "external"), engine=engine, current_user=lambda request: who["user"]
    )
    try:
        with TestClient(app) as client:
            iid = client.post("/api/claims", json={"amount": 800, "reason": "外部身份"}).json()[
                "instance_id"
            ]
            who["user"] = "u_bob"
            task = next(
                i for i in client.get("/api/todos").json()["items"] if i["instance_id"] == iid
            )
            resp = client.post(
                f"/api/todos/{task['task_id']}/complete?as=u_zhang",
                json={"actor": "u_zhang", "comment": "同意"},
            )
            assert resp.status_code == 200, resp.text
            history = engine.history.task_history(iid)
            assert any(row.acted_by == "u_bob" for row in history), history
    finally:
        engine.close()


def test_example_static_assets_and_custom_prefix_endpoints(tmp_path: Path) -> None:
    module = _example_module()
    with TestClient(module.create_app(str(tmp_path), api_prefix="/work")) as client:
        assert client.get("/static/todo-center/app.js").status_code == 200
        assert client.get("/static/todo-center/todo-center.css").status_code == 200
        assert client.get("/static/todo-center/mobile.js").status_code == 200
        assert client.get("/static/todo-center/mobile.css").status_code == 200
        assert client.get("/static/pui/form.js").status_code == 200
        iid = client.post(
            "/api/claims?as=u_zhang", json={"amount": 800, "reason": "静态资源验证"}
        ).json()["instance_id"]
        assert client.get("/work/todos?as=u_bob").status_code == 200
        assert client.get(f"/work/evidence/{iid}").status_code == 200
        assert client.get("/m").status_code == 200


def test_scaffold_default_app_has_rich_ui_and_submittable_form(tmp_path: Path) -> None:
    """默认模板（不带 --with）即有富待办页，且 form-model 字段能真正发起报销。"""
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO)
    manifest = json.loads((TEMPLATE / "manifest.json").read_text(encoding="utf-8"))
    lock = json.loads((proj / ".procedo" / "scaffold.lock.json").read_text(encoding="utf-8"))
    assert lock["template"]["version"] == str(manifest["version"])
    assert lock["files"]["static/todo-center/app.js"]["owner"] == "host"
    assert lock["files"]["app/procedo_host.py"]["owner"] == "engine"
    assert lock["files"]["app/procedo_designer.py"]["owner"] == "engine"
    assert lock["files"]["static/designer/view.html"]["owner"] == "host"

    script = r"""
import sys
from fastapi.testclient import TestClient
from app.main import create_app

app = create_app(sys.argv[1])
with TestClient(app) as client:
    html = client.get("/").text
    assert "/static/todo-center/app.js" in html and "/api/todos" in html, html[:200]
    assert client.get("/static/todo-center/app.js").status_code == 200
    assert client.get("/static/todo-center/todo-center.css").status_code == 200
    mobile_page = client.get("/m")
    assert mobile_page.status_code == 200
    assert "/static/todo-center/mobile.js" in mobile_page.text
    assert client.get("/static/todo-center/mobile.js").status_code == 200
    assert client.get("/static/todo-center/mobile.css").status_code == 200

    model = client.get("/api/form-model").json()
    props = set(model["input"]["properties"])
    assert {"amount", "reason"} <= props, model["input"]
    assert model["form_layout"] is None

    # 模拟真实页面：按 form-model 渲染出的必填字段填值后发起（修前此处因缺 reason 报 422）
    payload = {k: (800 if k == "amount" else "测试表单发起") for k in model["input"]["required"]}
    r = client.post("/api/claims?as=u_zhang", json=payload)
    assert r.status_code == 200, r.text
    iid = r.json()["instance_id"]
    detail = client.get(f"/api/instance-detail/{iid}?as=u_zhang")
    assert detail.status_code == 200, detail.text
    assert detail.json()["value"]["amount"] == 800
    assert detail.json()["value"]["reason"] == "测试表单发起"
    assert detail.json()["tokens"], "实例详情须带令牌面"
    assert {p["activity_code"] for p in detail.json()["pending"]} == {"manager"}
    mine = client.get("/api/my-instances?as=u_zhang").json()
    assert any(item["instance_id"] == iid for item in mine["items"])
    assert client.get("/api/cc?as=u_zhang").status_code == 200
    assert any(t["instance_id"] == iid for t in client.get("/api/todos?as=u_bob").json()["items"])
print("SCAFFOLD_TODO_OK")
"""
    env = dict(os.environ, PYTHONPATH=str(proj))
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "gen.db")],
        cwd=proj,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0 and "SCAFFOLD_TODO_OK" in proc.stdout, proc.stdout + proc.stderr


def test_example_mounts_designer_subapp_and_readonly_view(tmp_path: Path) -> None:
    """详情 → 只读设计器：子应用 /designer、页面 /designer-view、BOOT 同源注入。"""
    module = _example_module()
    engine = _make_engine(tmp_path / "designer.db")
    lib = tmp_path / "dist-lib"
    lib.mkdir()
    (lib / "procedo-designer.es.js").write_text("// lib\n", encoding="utf-8")
    (lib / "procedo-designer.css").write_text("/* lib */\n", encoding="utf-8")
    (lib / "vendor").mkdir(exist_ok=True)
    (lib / "vendor" / "react.js").write_text("export default {}\n", encoding="utf-8")
    app = module.create_app(
        str(tmp_path / "tc"), engine=engine, api_prefix="/work", designer_lib_dir=str(lib)
    )
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            # 设计器 API 在 /designer 子树内，读到宿主同源引擎的已发布定义
            assert client.get("/designer/api/node-kinds").status_code == 200
            definition = client.get("/designer/api/definitions/expense_claim")
            assert definition.status_code == 200
            assert definition.json()["published_version"] == 1

            # 桌面 / 移动 BOOT 注入同一个只读入口；页面壳显式挂载产物目录
            boot_designer = '"designer": {"view": "/designer-view", "api_base": "/designer"}'
            assert boot_designer in client.get("/").text
            assert boot_designer in client.get("/m").text
            view = client.get("/designer-view?code=expense_claim")
            assert view.status_code == 200
            assert "apiBase: '/designer'" in view.text
            assert "mode: 'readonly'" in view.text
            assert "/designer-lib/procedo-designer.es.js" in view.text
            assert client.get("/designer-lib/procedo-designer.es.js").status_code == 200
            # output.paths 相对引用 ./vendor/*.js：/designer-lib 静态目录挂载须能服务 vendor 子路径
            assert client.get("/designer-lib/vendor/react.js").status_code == 200

            # 详情返回实例绑定的定义 code——页面「查看流程图」链接的数据来源
            iid = client.post(
                "/api/claims?as=u_zhang", json={"amount": 800, "reason": "设计器"}
            ).json()["instance_id"]
            detail = client.get(f"/api/instance-detail/{iid}?as=u_zhang")
            assert detail.json()["instance"]["definition_code"] == "expense_claim"

            # 设计器 404 用子应用错误体；宿主错误映射 / state 不被覆盖
            d404 = client.get("/designer/api/definitions/no_such_code")
            assert d404.status_code == 404 and "detail" in d404.json()
            host404 = client.post("/work/todos/no_such/complete?as=u_bob", json={})
            assert host404.status_code == 404 and "error" in host404.json()
            assert getattr(app.state, "engine", None) is None
    finally:
        engine.close()


def test_example_designer_link_hidden_without_frontend_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """只挂后端没有前端产物：API 可用但不出链接、不注册页面（避免死入口）。"""
    monkeypatch.delenv("PROCEDO_DESIGNER_LIB", raising=False)
    module = _example_module()
    engine = _make_engine(tmp_path / "designer_api.db")
    app = module.create_app(str(tmp_path / "tc"), engine=engine, api_prefix="/work")
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            assert client.get("/designer/api/node-kinds").status_code == 200
            assert client.get("/designer-view").status_code == 404
            for path in ("/", "/m"):
                assert '"designer": null' in client.get(path).text
    finally:
        engine.close()


def test_example_designer_can_be_disabled(tmp_path: Path) -> None:
    module = _example_module()
    engine = _make_engine(tmp_path / "no_designer.db")
    app = module.create_app(str(tmp_path / "tc"), engine=engine, api_prefix="/work", designer=False)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            assert client.get("/designer/api/node-kinds").status_code == 404
            assert '"designer": null' in client.get("/").text
    finally:
        engine.close()


def test_scaffold_generated_app_wires_designer_when_host_provides_backend(
    tmp_path: Path,
) -> None:
    """生成项目：宿主传注册函数 + dist-lib 即得子应用/只读页/详情入口；缺省不启用。"""
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO)
    lib = tmp_path / "dist-lib"
    lib.mkdir()
    (lib / "procedo-designer.es.js").write_text("// lib\n", encoding="utf-8")
    script = r"""
import sys
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.main import create_app

def register(sub: FastAPI, engine) -> None:
    @sub.get('/api/ping')
    def ping():
        return {'ok': True, 'engine': engine is not None}

app = create_app(sys.argv[1], designer_register=register, designer_lib_dir=sys.argv[2])
with TestClient(app) as client:
    assert client.get('/designer/api/ping').json() == {'ok': True, 'engine': True}
    view = client.get('/designer-view?code=expense_claim')
    assert view.status_code == 200, view.text
    assert "apiBase: '/designer'" in view.text and "mode: 'readonly'" in view.text
    assert client.get('/designer-lib/procedo-designer.es.js').text == '// lib\n'
    boot = client.get('/').text
    assert '"designer": {"view": "/designer-view", "api_base": "/designer"}' in boot, boot[:300]

# 缺省不启用：没有链接、没有子应用、没有页面
plain = create_app(sys.argv[1] + '.plain')
with TestClient(plain) as client:
    assert client.get('/designer-view').status_code == 404
    assert '"designer": null' in client.get('/').text
print('SCAFFOLD_DESIGNER_OK')
"""
    env = {k: v for k, v in os.environ.items() if k != "PROCEDO_DESIGNER_LIB"}
    env["PYTHONPATH"] = str(proj)
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "gen.db"), str(lib)],
        cwd=proj,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0 and "SCAFFOLD_DESIGNER_OK" in proc.stdout, proc.stdout + proc.stderr
