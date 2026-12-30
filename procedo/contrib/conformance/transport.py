"""宿主 HTTP 访问层（urllib 标准库实现 + 可注入 TestClient 适配器）与形状映射。"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from procedo.contrib.conformance.config import AppConfig, AuthConfig, Route

__all__ = ["HostClient", "Reply", "Transport", "UrllibTransport"]


@dataclass
class Reply:
    """一次 HTTP 调用的响应：``status``、解析后的 JSON（非 JSON 为 None）、原文。"""

    status: int
    body: Any = None
    text: str = ""

    def field(self, name: str) -> Any:
        return self.body.get(name) if isinstance(self.body, dict) else None


Transport = Callable[[str, str, dict[str, str], dict[str, str], Any], Reply]


class UrllibTransport:
    """基于 urllib 的真实 HTTP 传输（不依赖 httpx，超时默认 10s）。"""

    def __init__(self, *, timeout: float = 10.0) -> None:
        self._timeout = timeout

    def __call__(
        self,
        method: str,
        url: str,
        params: dict[str, str],
        headers: dict[str, str],
        json_body: Any,
    ) -> Reply:
        if params:
            url = f"{url}{'&' if '?' in url else '?'}" + urllib.parse.urlencode(params)
        data = (
            json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            if json_body is not None
            else None
        )
        req_headers = {"Accept": "application/json", **headers}
        if data is not None:
            req_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                status = int(resp.status)
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            status = int(exc.code)
        body: Any = None
        try:
            body = json.loads(text) if text else None
        except ValueError:
            body = None
        return Reply(status=status, body=body, text=text)


@dataclass
class HostClient:
    """按 ``AppConfig`` 调宿主端点：自动注入登录身份与字段映射。"""

    config: AppConfig
    transport: Transport = field(default_factory=UrllibTransport)
    _login_tokens: dict[str, str] = field(default_factory=dict)

    def render(self, route: Route, **path_params: str) -> str:
        path = route.path
        for key, value in path_params.items():
            path = path.replace("{" + key + "}", urllib.parse.quote(str(value), safe=""))
        return path

    def send(
        self,
        method: str,
        path: str,
        *,
        user: str | None,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> Reply:
        params, headers = self._auth(user)
        if extra_headers:
            headers.update(extra_headers)
        url = self._url(path)
        return self.transport(method, url, params, headers, json_body)

    def call(
        self, route_key: str, user: str, *, json_body: Any = None, **path_params: str
    ) -> Reply:
        route = self.config.routes[route_key]
        return self.send(
            route.method, self.render(route, **path_params), user=user, json_body=json_body
        )

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return self.config.base_url.rstrip("/") + "/" + path.lstrip("/")

    def _auth(self, user: str | None) -> tuple[dict[str, str], dict[str, str]]:
        if user is None:
            return {}, {}
        auth: AuthConfig = self.config.auth
        value = user
        if auth.type == "query":
            return {auth.name: value}, {}
        if auth.type == "header":
            return {}, {auth.name: value}
        if auth.type == "bearer":
            token = auth.tokens.get(user) or (
                auth.template.replace("{user}", user) if auth.template else user
            )
            return {}, {"Authorization": f"Bearer {token}"}
        # login 型：先调登录端点换 token（按用户缓存）
        if user not in self._login_tokens:
            self._login_tokens[user] = self._login(user)
        return {}, {"Authorization": f"Bearer {self._login_tokens[user]}"}

    def _login(self, user: str) -> str:
        route = self.config.auth.login_route
        if route is None:
            raise ValueError("auth.type=login 必须配置 auth.login_route")

        def _sub(value: Any) -> Any:
            if isinstance(value, str):
                return value.replace("{user}", user)
            if isinstance(value, dict):
                return {k: _sub(v) for k, v in value.items()}
            if isinstance(value, list):
                return [_sub(v) for v in value]
            return value

        reply = self.send(
            route.method, route.path, user=None, json_body=_sub(self.config.auth.body)
        )
        current: Any = reply.body
        for part in self.config.auth.token_field.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                current = None
                break
        if reply.status >= 400 or not current:
            raise ValueError(f"登录失败 user={user}：HTTP {reply.status} {reply.text[:200]}")
        return str(current)

    def todo_items(self, reply: Reply) -> list[dict[str, Any]] | None:
        """提取待办列表；形状不符（非 2xx / 非列表）返回 None。"""
        if reply.status >= 400:
            return None
        raw = reply.body
        items = raw.get(self.config.fields.items) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return None
        return [item for item in items if isinstance(item, dict)]
