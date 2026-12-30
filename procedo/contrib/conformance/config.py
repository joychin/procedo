"""conformance 端口配置模型（docs/product/surrounding-delivery-design.md §4.2）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from procedo.api import KNOWN_TASK_ACTIONS, ProcedoError

__all__ = [
    "AppConfig",
    "AuthConfig",
    "CardConfig",
    "ConformanceConfig",
    "FieldMap",
    "HostStartConfig",
    "OracleConfig",
    "Route",
    "WorldConfig",
    "load_config",
]


class Route(BaseModel):
    """一条宿主端点声明：接受 ``["GET", "/path"]`` 或 ``{"method": ..., "path": ...}``。"""

    model_config = ConfigDict(extra="forbid")

    method: str
    path: str

    @model_validator(mode="before")
    @classmethod
    def _from_pair(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)) and len(value) == 2:
            return {"method": str(value[0]), "path": str(value[1])}
        return value

    @field_validator("method")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.upper()


class AuthConfig(BaseModel):
    """「怎么以某用户身份访问」四型：query / header / bearer / login。"""

    model_config = ConfigDict(extra="forbid")

    type: Literal["query", "header", "bearer", "login"] = "query"
    name: str = "as"  # query 参数名或 header 名（header 默认请显式给，如 X-Actor）
    # bearer：tokens 为 用户→token 映射，或 template（如 "token-{user}"）
    tokens: dict[str, str] = {}
    template: str = ""
    # login：登录端点 + body 模板（"{user}" 占位）+ token 取值字段路径（点分）
    login_route: Route | None = None
    body: dict[str, Any] = {}
    token_field: str = "token"

    @field_validator("name", mode="after")
    @classmethod
    def _default_header_name(cls, value: str, info: Any) -> str:
        if info.data.get("type") == "header" and value == "as":
            return "X-Actor"
        return value


class FieldMap(BaseModel):
    """响应形状映射（最小子集只强制 task_id；actions / claimable 可选）。"""

    model_config = ConfigDict(extra="forbid")

    items: str = "items"
    task_id: str = "task_id"
    actions: str = "available_actions"
    claimable: str = "claimable"
    instance_id: str = "instance_id"


def _default_routes() -> dict[str, Route]:
    pairs = {
        "todos": ["GET", "/api/todos"],
        "act": ["POST", "/api/todos/{task_id}/{action}"],
        "evidence": ["GET", "/api/evidence/{instance_id}"],
    }
    return {key: Route(method=val[0], path=val[1]) for key, val in pairs.items()}


class CardConfig(BaseModel):
    """C13 卡片回调模拟参数（飞书卡片 webhook 形态）。

    ``app.routes.card`` 未配置时 C13 标 unavailable（未豁免即算未通过）。
    """

    model_config = ConfigDict(extra="forbid")

    # action.value 中 task_id 与动作名的键名（按适配器实际约定可改）
    value_task_id_key: str = "task_id"
    value_action_key: str = "action"
    action: str = "complete"  # C13 模拟点击的轻动作
    # 引擎主体 id → IM open_id 映射；缺省恒等映射（open_id 即引擎 id）
    id_map: dict[str, str] = {}
    attach_auth: bool = False  # 卡片回调是否同时附带宿主登录态（默认否：webhook 靠验签+身份映射）
    value_extra: dict[str, Any] = {}  # 按钮 value 里额外的固定字段


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = "http://127.0.0.1:8021"
    auth: AuthConfig = AuthConfig()
    routes: dict[str, Route] = Field(default_factory=_default_routes)
    fields: FieldMap = FieldMap()
    card: CardConfig = CardConfig()


class OracleConfig(BaseModel):
    """oracle 真值来源：db（自开引擎连同一库）/ python（工厂函数）/ rest（/v2 面）。"""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["db", "python", "rest"] = "db"
    db_file: str = "procedo.db"
    factory: str = ""  # "package.module:function_name"，返回 ProcessEngine


class HostStartConfig(BaseModel):
    """``world.start = "host"`` 时调用的宿主业务发起端点（走真实发起路径）。"""

    model_config = ConfigDict(extra="forbid")

    route: Route = Route(method="POST", path="/api/claims")
    body: dict[str, Any] = {"amount": 8000, "reason": "conformance"}
    actor: str = "u_zhang"


class WorldConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dir: str = ""  # 空＝包内自带 world（world/）
    start: Literal["engine", "host"] = "engine"
    host_start: HostStartConfig = HostStartConfig()


class ConformanceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: AppConfig = AppConfig()
    oracle: OracleConfig = Field(
        default_factory=OracleConfig, validation_alias=AliasChoices("engine", "oracle")
    )
    world: WorldConfig = WorldConfig()
    hidden_actions: list[str] = []
    allow_withdraw: bool = True
    waivers: dict[str, str] = {}

    @field_validator("hidden_actions")
    @classmethod
    def _check_hidden(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(KNOWN_TASK_ACTIONS))
        if unknown:
            raise ProcedoError(
                f"hidden_actions 含未知动作：{unknown}（可选 {sorted(KNOWN_TASK_ACTIONS)}）"
            )
        return value

    @field_validator("waivers")
    @classmethod
    def _check_waivers(cls, value: dict[str, str]) -> dict[str, str]:
        blank = [key for key, reason in value.items() if not str(reason).strip()]
        if blank:
            raise ProcedoError(f"waivers 必须写理由，以下键理由为空：{blank}")
        return value


def load_config(path: str | Path) -> ConformanceConfig:
    """读 JSON 配置；把 ``world.dir`` / ``engine.db_file`` 相对路径按配置文件所在目录解析。"""
    config_path = Path(path).resolve()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    config = ConformanceConfig.model_validate(raw)
    base = config_path.parent
    if config.world.dir:
        world_dir = Path(config.world.dir)
        config.world.dir = str(
            world_dir if world_dir.is_absolute() else (base / world_dir).resolve()
        )
    if config.oracle.mode == "db" and not config.oracle.db_file.startswith(
        ("sqlite:", "postgresql")
    ):
        db_path = Path(config.oracle.db_file)
        config.oracle.db_file = str(
            db_path if db_path.is_absolute() else (base / db_path).resolve()
        )
    return config
