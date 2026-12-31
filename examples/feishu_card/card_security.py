# procedo-reference: feishu_card@0.4.0
"""飞书卡片回调 v2/v1 结构解析与 webhook 安全校验（纯函数，便于单测与抄改）。"""

from __future__ import annotations

import hmac
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from examples.feishu_card.card_render import verify_lark_signature


@dataclass(frozen=True)
class CallbackPayload:
    """统一回调视图：v2 嵌套 ``event.*`` 优先，回退 v1 平铺字段。

    ``update_token`` 仅取 v2 ``event.token``（单次回调卡片更新凭证）；
    ``app_token`` 是应用级 Verification Token（v2 ``header.token`` / v1 ``body.token``），
    只用于身份校验，绝不能当卡片更新 token 或频控 key。
    """

    open_id: str
    value: dict[str, Any]
    msg_id: str
    update_token: str
    app_token: str


def is_challenge_request(body: dict[str, Any]) -> bool:
    raw_ev = body.get("event")
    ev = raw_ev if isinstance(raw_ev, dict) else {}
    return bool(
        body.get("type") == "url_verification"
        or ("challenge" in body and "action" not in body and "action" not in ev)
    )


def parse_callback_payload(body: dict[str, Any]) -> CallbackPayload:
    ev = body.get("event") if isinstance(body.get("event"), dict) else {}
    header = body.get("header") if isinstance(body.get("header"), dict) else {}
    operator = (ev.get("operator") or {}) if isinstance(ev.get("operator"), dict) else {}
    if not operator and isinstance(body.get("operator"), dict):
        operator = body["operator"]
    action_obj = (ev.get("action") or {}) if isinstance(ev.get("action"), dict) else {}
    if not action_obj and isinstance(body.get("action"), dict):
        action_obj = body["action"]
    ctx = ev.get("context") if isinstance(ev.get("context"), dict) else {}
    if not ctx and isinstance(body.get("context"), dict):
        ctx = body["context"]
    open_id = str(operator.get("open_id") or body.get("open_id") or "")
    msg_id = str(
        ctx.get("open_message_id") or body.get("open_message_id") or body.get("message_id") or ""
    )
    update_token = str(ev.get("token") or "")
    app_token = str(header.get("token") or body.get("token") or "")
    value = dict(action_obj.get("value") or {}) if isinstance(action_obj.get("value"), dict) else {}
    return CallbackPayload(
        open_id=open_id,
        value=value,
        msg_id=msg_id,
        update_token=update_token,
        app_token=app_token,
    )


def verify_callback_security(
    raw_body: bytes,
    headers: dict[str, str],
    *,
    encrypt_key: str,
    verification_token: str = "",
    app_token: str = "",
    clock: Callable[[], float] | None = None,
    tolerance_seconds: float = 300.0,
    demo_mode: bool = False,
) -> str | None:
    """校验签名、timestamp 新鲜度与 Verification Token；通过返回 ``None``，否则返回原因码。

    规则：
    - 提供了 ``encrypt_key`` 就必须验签且校验 ``X-Lark-Request-Timestamp`` 在偏差窗口内；
    - 未提供 ``encrypt_key`` 仅允许显式 ``demo_mode=True`` 放行；
    - 提供了 ``verification_token`` 时（含 demo 模式）一律强制常量时间比对。
    """
    lower = {str(k).lower(): str(v) for k, v in headers.items()}
    if encrypt_key:
        ts = lower.get("x-lark-request-timestamp", "")
        nonce = lower.get("x-lark-request-nonce", "")
        if not verify_lark_signature(
            ts, nonce, encrypt_key, raw_body, lower.get("x-lark-signature", "")
        ):
            return "bad_signature"
        now = clock() if callable(clock) else time.time()
        try:
            ts_num = float(ts)
        except ValueError:
            return "bad_timestamp"
        if abs(now - ts_num) > tolerance_seconds:
            return "stale_timestamp"
    elif not demo_mode:
        return "missing_encrypt_key"

    if verification_token and not hmac.compare_digest(app_token, verification_token):
        return "bad_verification_token"
    return None


def build_updated_card(
    h5_base_url: str, task_id: str, text: str, *, action: str = "complete"
) -> dict[str, Any]:
    """已办结/已认领后的卡片视图（claim 文案为「已认领，待办理」，不误标已办理）。"""
    title = "已认领，待办理" if action == "claim" else f"已办理：{text}"
    return {
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "template": "green",
        },
        "elements": [
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"详情与后续操作请见 [H5]({h5_base_url}/task/{task_id})",
                },
            }
        ],
    }
