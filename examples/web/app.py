# procedo-reference: web@0.6.0
"""FastAPI 应用工厂：组装各面路由 + 运行形态选择（会话内临时库 / 文件事实源）。

设计器**不碰用户的运行时数据库**——它自己的引擎是一份进程内临时库（内存 SQLite），
只承载本次会话的模拟/场景执行痕迹，进程退出即消失。定义的事实源是 JSON 文件
（``PROCEDO_DEFINITIONS_DIR``）或浏览器里打开的本地文件。

两种部署形态::

    # 独立进程（开发者本机）：
    uv run uvicorn examples.web.app:app --port 8901
    PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
        uv run uvicorn examples.web.app:app

    # 宿主挂载（自己装配好引擎——扩展点全跟引擎走；子应用隔离宿主 state/错误映射）：
    from examples.web.app import create_designer_app
    app.mount("/designer", create_designer_app(engine, definitions_dir=None))
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

import procedo
from procedo.api import ExpressionFunctions, ProcedoError, ProcessEngine
from procedo.contrib.vocabulary import vocabulary_functions

from .audit_routes import register_audit_routes
from .definition_routes import FORM_EXCLUDE as FORM_EXCLUDE
from .definition_routes import register_definition_routes
from .drafts import DraftStore, resolve_drafts_dir
from .file_routes import register_file_routes, register_runtime_routes
from .form_routes import register_form_routes, resolve_forms_dir
from .meta_routes import register_meta_routes
from .model_routes import register_model_routes, resolve_models_dir
from .preview_routes import register_preview_routes
from .scenario_routes import register_scenario_routes

# "app" 为惰性属性(模块 __getattr__ 按需创建,import 无副作用),不在 __all__
__all__ = ["create_app", "create_designer_app", "register_designer_routes"]

DEFAULT_DB = ":memory:"

_MEMORY_DB = (":memory:", "sqlite:///:memory:")


def register_designer_routes(
    app: FastAPI,
    engine: ProcessEngine,
    *,
    definitions_dir: str | Path | None = None,
    vocabulary_source: str | None = None,
    drafts_dir: str | Path | None = None,
    forms_dir: str | Path | None = None,
    models_dir: str | Path | None = None,
    simulation_engine: ProcessEngine | None = None,
) -> None:
    """把设计器 /api 面挂进宿主 FastAPI（与 REST 的 register_rest_routes 对称）。

    宿主把自己装配好的引擎递进来——自定义函数、handler、节点类型全跟引擎来，
    不需要在本函数再配任何东西（「扩展跟着引擎走，不跟着面走」）。

    边界，宿主须知：

    - **模拟默认隔离（framework 化拍板 2，2027-01-02）**：``simulate`` /
      ``scenarios/run`` 默认走**独立模拟会话引擎**（独立内存库，共享宿主的
      节点注册表 / 词汇端口 / 组织目录 / handler 名录）——模拟的
      ``simulated=True`` 实例行/任务行**不落宿主生产库**。旧行为（模拟行落
      传入引擎的库）可显式传 ``simulation_engine=engine`` 复现；也可传自建
      引擎（如指向专用临时文件的会话引擎）。``validate`` / ``publish`` /
      部署期校验恒走主 ``engine``（部署期校验需要宿主真实 handler 与目录）。
    - **CORS / 鉴权 / 生命周期不归这里**：宿主应用自己加中间件、自己管理
      ``engine`` 的关闭与 Job 调度。
    - ``definitions_dir`` 给了才挂文件面（读写该目录里的 *.json）；不给则
      定义面走引擎库（宿主库里有定义就能打开）。
    """

    from .simulation_engine import create_simulation_engine

    @app.exception_handler(ProcedoError)
    async def _procedo_error(_request: Any, exc: ProcedoError) -> JSONResponse:
        # NotFoundError 族 404：修前一律 422，与 REST /v2 面同错误
        # 不同状态码——同库同引擎两面消费方要维护两套语义
        from procedo.api import NotFoundError

        status = 404 if isinstance(exc, NotFoundError) else 422
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    app.state.engine = engine
    app.state.simulation_engine = (
        simulation_engine if simulation_engine is not None else create_simulation_engine(engine)
    )
    root = str(Path(definitions_dir).expanduser().resolve()) if definitions_dir else None
    app.state.definitions_dir = root
    # 词汇可见性：装配了什么就报什么（宿主引擎自带 vs 各环境来源）
    port = engine.config.expression_functions
    app.state.vocabulary_source = vocabulary_source or (
        "宿主引擎自带" if port is not None else "未装配（自定义函数不可用）"
    )
    app.state.vocabulary_functions = vocabulary_functions(port)
    session_db = str(engine.config.db_file or engine.config.db_url or "")
    app.state.db_url = session_db
    if drafts_dir is not None or not hasattr(app.state, "drafts"):
        dir_arg = str(definitions_dir) if definitions_dir else None
        app.state.drafts = DraftStore(resolve_drafts_dir(dir_arg, drafts_dir, session_db))
    # 表单文档（/api/forms）与草稿同构解析：<definitions_dir>/forms 或库旁 .forms；
    # 表单不是引擎语义（ui-system-design §6 展示编排层），无目录时落临时目录
    register_form_routes(app, resolve_forms_dir(dir_arg, forms_dir, session_db))
    # 业务模型（/api/models）：字段定义层，表单与流程的共同底座；解析同构
    register_model_routes(app, resolve_models_dir(dir_arg, models_dir, session_db))

    register_definition_routes(app, engine)
    register_preview_routes(app, engine)
    register_audit_routes(app, engine, app.state.simulation_engine)
    # 场景脚本随定义文件同住定义目录（<code>.scenario.json）；无目录＝无写面
    register_scenario_routes(app, engine, root, app.state.simulation_engine)
    register_meta_routes(app, engine)
    register_runtime_routes(
        app,
        root,
        session_db,
        vocabulary_source=app.state.vocabulary_source,
        vocabulary_functions=app.state.vocabulary_functions,
    )
    if root:
        register_file_routes(app, engine, root)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}


def create_designer_app(
    engine: ProcessEngine,
    *,
    definitions_dir: str | Path | None = None,
    vocabulary_source: str | None = None,
    drafts_dir: str | Path | None = None,
    forms_dir: str | Path | None = None,
    models_dir: str | Path | None = None,
    simulation_engine: ProcessEngine | None = None,
) -> FastAPI:
    """创建可挂载的设计器子应用：``app.mount("/designer", create_designer_app(engine, ...))``。

    与直接 ``register_designer_routes(宿主 app, ...)`` 的区别是**隔离**：路由、``app.state``
    （engine / drafts / db_url）与 ``ProcedoError`` 异常处理器都落在子应用里，宿主的
    错误映射（如 409 ``{"error": ...}``）与 ``app.state.engine`` 不被覆盖。

    前端把 ``apiBase`` 配成挂载前缀（如 ``'/designer'``，实际请求 ``/designer/api/...``）。
    若干边界与 :func:`register_designer_routes` 相同：模拟默认走独立会话引擎（传
    ``simulation_engine=engine`` 恢复直连）；CORS / 鉴权 / 生命周期归宿主；
    ``readonly`` 是 UI 模式不是鉴权，写端点须由宿主网关拦截。
    """
    sub = FastAPI(title="procedo designer API", version=procedo.__version__)
    register_designer_routes(
        sub,
        engine,
        definitions_dir=definitions_dir,
        vocabulary_source=vocabulary_source,
        drafts_dir=drafts_dir,
        forms_dir=forms_dir,
        models_dir=models_dir,
        simulation_engine=simulation_engine,
    )
    return sub


def create_app(
    db_file: str | Path | None = None,
    *,
    definitions_dir: str | Path | None = None,
    vocabulary: ExpressionFunctions | None = None,
    drafts_dir: str | Path | None = None,
    forms_dir: str | Path | None = None,
    models_dir: str | Path | None = None,
    designer_lib_dir: str | Path | None = None,
) -> FastAPI:
    """创建独立进程应用。

    **库隔离（本设计器的硬约束）**：引擎缺省用进程内内存库，进程退出即丢；
    ``PROCEDO_DB``（用户运行时库）在这里被**有意忽略**——设计器从不读写它。
    需要持久化本次会话的模拟痕迹时，显式给 ``db_file`` 或 ``PROCEDO_DESIGNER_DB``
    指向一个专用的临时库（与生产库物理分开）。

    超时 Job 调度缺省关闭：临时库里没有需要推进的 Job，开着一个 worker 线程
    只会空转。``PROCEDO_JOBS=on`` 可显式开启；``PROCEDO_JOB_INTERVAL`` 为轮询秒数。

    ``definitions_dir``（或环境变量 ``PROCEDO_DEFINITIONS_DIR``）：文件事实源——
    给了就以该目录为定义列表与保存目标（git 工作区里的 *.json）。

    ``vocabulary``（或 ``PROCEDO_SETUP`` / ``PROCEDO_VOCABULARY``）：宿主的自定义
    表达式函数、handler、节点类型经 :mod:`procedo.contrib.assembly` 统一带进本进程。
    **不装配，任何用了自定义取人函数的流程在设计器里都跑不起来**（求值报未声明
    函数）。配了组织目录时缺省装 ``contrib.cel_vocabulary``——与 contrib 文档里
    给宿主的写法一致；其余情况要求显式给，不偷偷补一套。

    ``designer_lib_dir``（或 ``PROCEDO_DESIGNER_LIB``）：``npm run build:lib`` 产出的
    前端产物目录。显式给了才挂 ``/designer-lib`` 与只读嵌入示例页 ``/designer-demo``——
    **不按文件位置猜仓库根**（拷到宿主项目后猜路径必错）。
    """
    # PROCEDO_DB 是宿主运行时的库；设计器有意不读它。设了就是误用——
    # 明说一句，别让人以为自己的运行库被设计器碰了。
    if os.environ.get("PROCEDO_DB"):
        print(
            "procedo designer: 忽略 PROCEDO_DB（设计器不读写宿主运行时数据库）——"
            "会话痕迹用 PROCEDO_DESIGNER_DB 指定专用临时库，缺省为内存",
            file=sys.stderr,
        )
    db_path = str(db_file or os.environ.get("PROCEDO_DESIGNER_DB") or DEFAULT_DB)
    # 装配单源：org / PROCEDO_SETUP（nodes+vocabulary+handlers）/ 词汇四级优先
    from procedo.contrib.assembly import assemble_engine

    engine, vocabulary_source = assemble_engine(db_path, vocabulary=vocabulary)

    # 版本单源包根（OpenAPI info.version 随包走——硬编码曾在 0.2.0 升版时漏网）
    app = FastAPI(title="procedo designer API", version=procedo.__version__)
    files_dir = definitions_dir or os.environ.get("PROCEDO_DEFINITIONS_DIR") or None
    register_designer_routes(
        app,
        engine,
        definitions_dir=files_dir,
        vocabulary_source=vocabulary_source,
        drafts_dir=drafts_dir,
        forms_dir=forms_dir,
        models_dir=models_dir,
    )

    # CORS 显式开：缺省不挂——开发流走 vite
    # 代理（5173→8901 同源）、lib 嵌入同源，都不需要跨域；通配 * 挂在能写
    # git 工作区的文件面上＝任意网页可 PUT 覆盖定义。PROCEDO_CORS_ORIGINS
    # 逗号清单（显式给 '*' 可恢复旧行为）。
    origins = [
        origin.strip()
        for origin in os.environ.get("PROCEDO_CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # 插件库托管（单进程 demo 模式）：前端产物目录**显式**给（参数 > 环境变量），
    # 不按 __file__ 猜仓库根——修前靠 parents[2] 定位，拷到宿主项目必错。
    raw_lib = designer_lib_dir or os.environ.get("PROCEDO_DESIGNER_LIB")
    if raw_lib:
        lib_dir = Path(raw_lib).expanduser().resolve()
        if not lib_dir.is_dir():
            raise ProcedoError(
                f"设计器前端产物目录不存在：{lib_dir}（先 `cd designer && npm run build:lib`，"
                "或指向 sdist 里的 designer/dist-lib）"
            )
        from fastapi.staticfiles import StaticFiles

        app.mount("/designer-lib", StaticFiles(directory=str(lib_dir)), name="designer-lib")

        @app.get("/designer-demo", response_class=HTMLResponse)
        def designer_demo(code: str | None = None) -> str:
            """三行代码嵌入的只读审计示例（?code=xxx 深链到指定定义）。"""
            return _demo_page(code)

        @app.get("/designer-manager", response_class=HTMLResponse)
        def designer_manager() -> str:
            """批 4b 定位 1 管理样例页（?mode=readonly 看默认只读兜底，缺省 edit）。"""
            return _manager_demo_page()

        @app.get("/designer-agent", response_class=HTMLResponse)
        def designer_agent() -> str:
            """批 4b 定位 2 Agent 对话协同示例页（内置初始流程稿）。"""
            return _agent_collab_page()

    jobs_enabled = os.environ.get("PROCEDO_JOBS", "off").lower() not in ("off", "0", "false")
    try:
        job_interval = int(os.environ.get("PROCEDO_JOB_INTERVAL", "30"))
    except ValueError as exc:
        raise ProcedoError(
            f"PROCEDO_JOB_INTERVAL 须为整数秒数，收到：{os.environ['PROCEDO_JOB_INTERVAL']!r}"
        ) from exc

    @asynccontextmanager
    async def _lifespan(application: FastAPI) -> AsyncIterator[None]:
        if jobs_enabled:
            engine.jobs.start(interval_seconds=job_interval)
        yield
        engine.jobs.stop()
        engine.close()

    app.router.lifespan_context = _lifespan
    return app


def _demo_page(code: str | None) -> str:
    """示例页 HTML。code 经 JSON 转义后注入为 JS 字符串字面量。

    JSON 编码不足以放进 <script>：`</script>` 会提前结束脚本块（反射 XSS）。
    额外转义 < > & 为 \\u003c 等。
    """
    import json as _json

    literal = (
        _json.dumps(code).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )
    deep = f", definitionCode: {literal}" if code else ""
    return (
        '<!doctype html><html lang="zh"><head><meta charset="utf-8">'
        "<title>procedo 设计器插件嵌入示例</title>"
        '<link rel="stylesheet" href="/designer-lib/procedo-designer.css">'
        "<style>body{margin:0}#audit{height:100vh}</style></head><body>"
        '<div id="audit"></div>'
        '<script type="module">'
        "import { mountProcedoDesigner } from '/designer-lib/procedo-designer.es.js';"
        f"mountProcedoDesigner('#audit', {{ apiBase: '', mode: 'readonly'{deep} }});"
        "</script></body></html>"
    )


def _manager_demo_page() -> str:
    """定义管理样例壳免构建演示（非 /api 便利页，不参与 /api 路由契约冻结）。"""
    return (
        '<!doctype html><html lang="zh"><head><meta charset="utf-8">'
        "<title>procedo 流程定义管理样例</title>"
        '<link rel="stylesheet" href="/designer-lib/procedo-designer.css">'
        "<style>body{margin:0}#manager{height:100vh;padding:8px;box-sizing:border-box}</style></head><body>"
        '<div id="manager"></div>'
        '<script type="module">'
        "import { mountDefinitionManager } from '/designer-lib/procedo-designer.es.js';"
        "const mode = location.search.includes('readonly') ? 'readonly' : 'edit';"
        "mountDefinitionManager('#manager', { apiBase: '', mode });"
        "</script></body></html>"
    )


def _agent_collab_page() -> str:
    """Agent 对话协同免构建演示（候选 diff + seq 防覆盖 + 隔离模拟 + 显式确认发布）。"""
    import json as _json

    starter: dict[str, Any] = {
        "code": "agent_leave_demo",
        "name": "请假流程对话预览",
        "nodes": [
            {"code": "start", "name": "发起", "kind": "start"},
            {
                "code": "approve",
                "name": "主管审批",
                "kind": "user_task",
                "assignee": "'u_boss'",
            },
            {"code": "end", "name": "结束", "kind": "end"},
        ],
        "flows": [
            {"source": "start", "target": "approve"},
            {"source": "approve", "target": "end"},
        ],
        "layout": {},
    }
    spec_literal = (
        _json.dumps(starter, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return (
        '<!doctype html><html lang="zh"><head><meta charset="utf-8">'
        "<title>procedo Agent 对话协同示例</title>"
        '<link rel="stylesheet" href="/designer-lib/procedo-designer.css">'
        "<style>body{margin:0}#agent{height:100vh}</style></head><body>"
        '<div id="agent"></div>'
        '<script type="module">'
        "import { mountAgentCollabPanel } from '/designer-lib/procedo-designer.es.js';"
        f"mountAgentCollabPanel('#agent', {{ initialSpec: {spec_literal}, apiBase: '', "
        "publishedBy: 'u_admin' });"
        "</script></body></html>"
    )


def __getattr__(name: str) -> Any:
    """``uvicorn examples.web.app:app`` 的惰性默认应用。

    import 本模块无建引擎/触库副作用；首次取 ``app`` 属性才创建——
    缺省是进程内临时库（不读写 ``PROCEDO_DB``）。
    """
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
