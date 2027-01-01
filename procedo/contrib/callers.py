"""预置 service 调用器：``sql_execute`` / ``http_request``——**实现例子，不是引擎契约**。

定位（2026-12-31 拍板，同步异步收口批 2）：降低接入成本的参考实现，宿主按需拷改或
自己写；经 ``engine.register_handler(name, fn)`` 注册后在 ``service_task.action`` 按名
引用，签名沿用 ``(ctx, params)``。**不做留痕**——引擎与 contrib 都不发事件、不建审计表、
不写日志；外部调用的审计由宿主在自己的 handler 里做。

抄之前请想清楚的三件事（写法提醒，非引擎强制）：

- **凭据只从宿主配置来**：数据库 ``Engine`` / HTTP ``Client`` 由宿主在引擎侧构造并传入
  工厂，流程定义里只有业务参数——流程图里看不到、也改不到密码或 Token。
- ``sql_execute`` 允许任意 SQL（含增删改）：「能改流程图的人」效果上等于「有数据库写
  权限的人」——生产用独立账号 + 最小权限，把部署流程定义的权限按数据库写权限管。
  参数一律走驱动绑定（``:name`` 占位），不拼接。
- ``http_request`` 不限制出网：SSRF 风险由宿主承担——建议在网络层限制引擎进程出网、
  屏蔽云元数据服务地址。宿主在 ``Client`` 上配的默认请求头**优先于**流程参数里的同名头
  （凭据不能被流程图覆盖）。

取变量的唯一约定（两种调用器相同）：参数 JSON 里以 ``$`` 开头的字符串按变量名从实例
变量取值（``{"id": "$order_id"}``），递归生效；缺键得 ``None``。结果经 ``write_to``
（可选）写回实例变量。

依赖：``sql_execute`` 只要 SQLAlchemy（核心依赖）；``http_request`` 需要 httpx
（``procedo[callers]``，或自行安装），缺失时给出安装提示。

宿主用法::

    engine.register_handler("sql_execute", sql_execute(target_engine))
    engine.register_handler("http_request", http_request(httpx.Client(headers=AUTH)))

流程里（``write_to`` 与业务参数同在 ``params``）::

    {"kind": "service_task", "action": "sql_execute",
     "params": {"sql": "update orders set status = :status where id = :id",
                "params": {"status": "approved", "id": "$order_id"},
                "write_to": "db"}}

``sql_execute`` 的事务形态由传入物决定：传 ``Engine``＝目标库上的独立事务（提交后才算
做成）；传 ``lambda ctx: ctx.session.connection()``＝与流程同一事务（流程后续失败时
这条 SQL 一并回滚——同库原子场景用它，也避免 SQLite 文件库上两个写连接互锁）。
独立事务的 SQL 提交后引擎回滚不了它：节点配了 ``retry`` 时失败的尝试可能已经提交，
非幂等的 UPDATE 会重复执行——这类语句要么写成幂等，要么走同一事务。查询结果的列值
归一成 JSON 能装的形态（时间 → ISO 字符串、NUMERIC → 整数 / 小数、UUID / 字节 → 字符串）。
"""

from __future__ import annotations

import importlib.util
import math
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as time_of_day
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from procedo.api import NodeContext, ProcedoError

__all__ = ["http_request", "sql_execute"]

Handler = Callable[[NodeContext, dict[str, Any]], None]
Source = Callable[[NodeContext], Any]


def sql_execute(engine: Engine | Connection | Source) -> Handler:
    """执行一条 SQL（任意语句）；结果 ``{"rows": [...], "rowcount": n}`` 写入 ``write_to``。"""

    def handler(ctx: NodeContext, params: dict[str, Any]) -> None:
        sql = params.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            raise ProcedoError("sql_execute 需要 params.sql（SQL 文本，绑定参数用 :name 占位）")
        bound = _substitute(params.get("params") or {}, ctx.variables)
        target = _resolve(engine, ctx)
        if isinstance(target, Connection):
            outcome = _run_sql(target, sql, bound)  # 外层事务管提交 / 回滚
        elif isinstance(target, Engine):
            with target.begin() as conn:
                outcome = _run_sql(conn, sql, bound)
        else:
            raise ProcedoError(
                "sql_execute 的目标须是 Engine / Connection / 返回其一的 callable，"
                f"收到 {type(target).__name__}"
            )
        _write(ctx, params.get("write_to"), outcome)

    return handler


def http_request(client: Any | Source) -> Handler:
    """发一个 HTTP 请求（任意 URL / 方法）；结果写 ``write_to``（见模块 docstring）。

    ``params``：``url``（必填）、``method``（缺省 GET）、``headers``、``json`` 或 ``body``、
    ``timeout_seconds``、``raise_for_status``（缺省 true：非 2xx 即失败，交给 on_error；
    不跟随跳转，3xx 也算失败）。
    """

    def handler(ctx: NodeContext, params: dict[str, Any]) -> None:
        if importlib.util.find_spec("httpx") is None:
            raise ProcedoError(
                "http_request 需要 httpx：pip install 'procedo[callers]'（或自行安装 httpx）"
            )
        url = params.get("url")
        if not isinstance(url, str) or not url:
            raise ProcedoError("http_request 需要 params.url（字符串）")
        method = str(params.get("method") or "GET").upper()
        variables = ctx.variables
        request: dict[str, Any] = {}
        if "json" in params:
            request["json"] = _substitute(params["json"], variables)
        if "body" in params:
            request["content"] = _substitute(params["body"], variables)
        if "timeout_seconds" in params:
            request["timeout"] = float(params["timeout_seconds"])
        target = _resolve(client, ctx)
        # 宿主在 Client 上配的默认头优先：流程参数不能覆盖凭据。键统一小写再合并——
        # HTTP 头名不分大小写，而 httpx.Headers 存小写；不归一会变成两个键、两份都发出去
        flow_headers = {
            str(key).lower(): str(value)
            for key, value in _substitute(params.get("headers") or {}, variables).items()
        }
        host_headers = {
            str(key).lower(): value
            for key, value in (getattr(target, "headers", None) or {}).items()
        }
        request["headers"] = {**flow_headers, **host_headers}
        response = target.request(method, url, **request)
        if params.get("raise_for_status", True) and not 200 <= response.status_code < 300:
            raise ProcedoError(f"http_request {method} {url} → HTTP {response.status_code}")
        try:
            body: Any = response.json()
        except ValueError:
            body = response.text
        _write(
            ctx,
            params.get("write_to"),
            {"status_code": response.status_code, "headers": dict(response.headers), "body": body},
        )

    return handler


# —— 内部 ——


def _resolve(source: Any, ctx: NodeContext) -> Any:
    """传入物是 callable 则按次解析（多租户 / 每次新连接），否则原样使用。"""
    return source(ctx) if callable(source) else source


def _substitute(value: Any, variables: dict[str, Any]) -> Any:
    """``$name`` → 实例变量取值（递归；缺键得 None）。"""
    if isinstance(value, str) and value.startswith("$"):
        return variables.get(value[1:])
    if isinstance(value, dict):
        return {key: _substitute(item, variables) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, variables) for item in value]
    return value


def _run_sql(conn: Connection, sql: str, bound: dict[str, Any]) -> dict[str, Any]:
    result = conn.execute(text(sql), bound)
    rows = (
        [{key: _jsonable(value) for key, value in row.items()} for row in result.mappings().all()]
        if result.returns_rows
        else []
    )
    return {"rows": rows, "rowcount": result.rowcount if not result.returns_rows else len(rows)}


def _jsonable(value: Any) -> Any:
    """列值归一成 JSON 能装的形态——实例变量是 JSON 列，驱动原样返回的 PostgreSQL 类型
    （``NUMERIC`` → Decimal、``TIMESTAMP`` → datetime、``UUID``、``BYTEA`` → bytes）写进去
    会在 flush 时炸 ``not JSON serializable``。整数位的 Decimal 归成 int、其余转 float——
    要精确金额就在 SQL 里 ``cast(... as text)``。认不出的驱动类型退成字符串。"""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)  # NaN / Infinity 不是合法 JSON 数字
    if isinstance(value, Decimal):
        if not value.is_finite():
            return str(value)
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date, time_of_day)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.hex()
    if isinstance(value, Enum):
        return _jsonable(value.value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)


def _write(ctx: NodeContext, target: Any, value: Any) -> None:
    if target is None:
        return
    if not isinstance(target, str) or not target:
        raise ProcedoError(f"write_to 须是非空变量名，收到 {target!r}")
    ctx.variables[target] = value
