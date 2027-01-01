"""REST /v2 传输面参考实现（示例侧，随 sdist 不进 wheel，拷入宿主按需改路由/鉴权/框架）。"""

from .app import create_app, create_engine, register_rest_routes

__all__ = ["create_app", "create_engine", "register_rest_routes"]

REQUIRES_PROCEDO_API = "3.0"
