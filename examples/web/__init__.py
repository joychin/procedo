"""Web 设计器后端参考实现（示例侧，随 sdist 不进 wheel，FastAPI 路由与草稿文件存储均可改）。"""

from .app import create_app, register_designer_routes

__all__ = ["create_app", "register_designer_routes"]

REQUIRES_PROCEDO_API = "3.0"
