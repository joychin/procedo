"""E 引擎接线面：只读设计器的宿主挂载助手（子应用 + 前端产物 + 页面壳）。

设计器的后端（``examples/web``）与前端产物（``designer/dist-lib``）都不进 wheel，随 sdist
分发；本模块只做**显式组合**，不猜路径、不 import 宿主业务：

- 后端：宿主传入注册函数（如 ``examples.web.app.register_designer_routes``），挂在独立
  子 FastAPI 上再 ``app.mount('/designer', sub)``——路由 / ``app.state`` / 异常处理器都在
  子树内，不覆盖宿主自己的错误映射与 state；
- 前端：产物目录由宿主显式给（参数 > ``PROCEDO_DESIGNER_LIB``），挂 ``/designer-lib``；
  只读页面 ``/designer-view?code=<定义 code>`` 由 ``static/designer/view.html`` 渲染；
- 返回值 = ``BOOT.designer``（待办页「查看流程图」链接的数据源）：后端与前端都就位才返回，
  避免给出指向不可用页面的入口。

本模块可整文件同步到参考实现目录使用（与 ``procedo_host.py`` 同款字节级单一权威源）。
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from procedo.api import ProcessEngine

DEFAULT_API_PREFIX = "/designer"
DEFAULT_LIB_PREFIX = "/designer-lib"
DEFAULT_VIEW_PATH = "/designer-view"
LIB_ENV = "PROCEDO_DESIGNER_LIB"

RegisterRoutes = Callable[[FastAPI, ProcessEngine], Any]


def resolve_lib_dir(explicit: str | Path | None = None) -> Path | None:
    """前端产物目录：显式参数 > ``PROCEDO_DESIGNER_LIB``；都没给返回 None。

    给了却不存在＝配置错误，直接报错——静默跳过会让人对着「详情页没有入口」猜。
    """
    raw = explicit if explicit is not None else os.environ.get(LIB_ENV)
    if not raw:
        return None
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(
            f"设计器前端产物目录不存在：{path}"
            "（指向 npm run build:lib 的 designer/dist-lib，或 sdist 内的预构建产物）"
        )
    return path


def _normalize(prefix: str) -> str:
    clean = "/" + prefix.strip("/")
    return "" if clean == "/" else clean


def mount_designer(
    app: FastAPI,
    engine: ProcessEngine,
    *,
    register_routes: RegisterRoutes | None,
    lib_dir: str | Path | None,
    static_dir: str | Path,
    api_prefix: str = DEFAULT_API_PREFIX,
    lib_prefix: str = DEFAULT_LIB_PREFIX,
    view_path: str = DEFAULT_VIEW_PATH,
) -> dict[str, str] | None:
    """挂载设计器子应用、前端产物与只读页面；返回 ``BOOT.designer`` 或 None。

    ``register_routes`` 由宿主绑定自己的设计器后端（可先 ``functools.partial`` 固定
    ``definitions_dir`` 等参数）；为 None 则不挂 API（前端可独立挂载或由宿主另行提供）。
    ``lib_dir`` 为 None/未配置时不挂前端。两者都就位才返回链接配置。
    """
    api_prefix = _normalize(api_prefix)
    lib_prefix = _normalize(lib_prefix)
    view_path = _normalize(view_path)
    if not api_prefix or not lib_prefix or not view_path:
        raise ValueError("设计器挂载前缀不能是根路径")

    resolved = resolve_lib_dir(lib_dir)
    if resolved is not None:
        app.mount(lib_prefix, StaticFiles(directory=str(resolved)), name="designer-lib")
        page = (Path(static_dir) / "designer" / "view.html").read_text(encoding="utf-8")
        html = page.replace("__DESIGNER_LIB_PREFIX__", lib_prefix).replace(
            "__DESIGNER_API_BASE__", api_prefix
        )

        @app.get(view_path, response_class=HTMLResponse)
        def designer_view() -> str:
            return html

    if register_routes is None:
        return None
    sub = FastAPI(title="procedo designer API")
    register_routes(sub, engine)
    app.mount(api_prefix, sub)
    if resolved is None:
        return None
    return {"view": view_path, "api_base": api_prefix}
