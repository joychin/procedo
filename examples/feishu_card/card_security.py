# procedo-reference: feishu_card@0.4.0
"""飞书卡片回调 v2/v1 结构解析与 webhook 安全校验（纯函数，便于单测与抄改）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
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


def verify_transport_security(
    raw_body: bytes,
    headers: dict[str, str],
    *,
    encrypt_key: str,
    clock: Callable[[], float] | None = None,
    tolerance_seconds: float = 300.0,
    demo_mode: bool = False,
) -> str | None:
    """签名 + timestamp 新鲜度（对**原始请求体**做——飞书对加密信封密文原样签名）。

    通过返回 ``None``，否则原因码：``bad_signature`` / ``bad_timestamp`` /
    ``stale_timestamp`` / ``missing_encrypt_key``。提供了 ``encrypt_key`` 就必须验签；
    未提供仅允许显式 ``demo_mode=True`` 放行。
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
    return None


def verify_app_token(app_token: str, verification_token: str) -> str | None:
    """应用级 Verification Token 常量时间比对（字节化——非 ASCII 输入不再 TypeError 裸 500）。"""
    if verification_token and not hmac.compare_digest(
        app_token.encode(), verification_token.encode()
    ):
        return "bad_verification_token"
    return None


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
    """组合版（transport + Verification Token），保留给整链调用的抄改者。

    加密信封形态请分两段用：验签针对密文原文（``verify_transport_security``），
    VT 比对针对解密后的 ``header.token``（``verify_app_token``）。
    """
    err = verify_transport_security(
        raw_body,
        headers,
        encrypt_key=encrypt_key,
        clock=clock,
        tolerance_seconds=tolerance_seconds,
        demo_mode=demo_mode,
    )
    if err is not None:
        return err
    return verify_app_token(app_token, verification_token)


def decrypt_envelope(
    body: dict[str, Any], encrypt_key: str
) -> tuple[dict[str, Any] | None, str | None]:
    """飞书加密信封解密（官方事件订阅加密方案）：``{"encrypt": <base64>}`` → 明文 dict。

    AES-256-CBC：key = sha256(encrypt_key)（32 字节），密文前 16 字节为 IV，
    PKCS7 去填充，明文为 UTF-8 JSON。依赖宿主安装 ``cryptography``；缺依赖与
    解密失败统一返回原因码（``missing_crypto_dependency`` / ``bad_envelope``），
    调用方回 401 不 5xx。body 无 ``encrypt`` 键时返回 ``(None, "bad_envelope")``
    （调用方只在确认密文形态后才走到这里）。
    """
    envelope = body.get("encrypt")
    if not isinstance(envelope, str) or not envelope:
        return None, "bad_envelope"
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        return None, "missing_crypto_dependency"
    try:
        data = base64.b64decode(envelope)
        key = hashlib.sha256(encrypt_key.encode()).digest()
        if len(data) < 32 or len(data) % 16 != 0:
            return None, "bad_envelope"
        decryptor = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
        padded = decryptor.update(data[16:]) + decryptor.finalize()
        pad = padded[-1]
        if not 1 <= pad <= 16 or padded[-pad:] != bytes([pad]) * pad:
            return None, "bad_envelope"
        decrypted = json.loads(padded[:-pad].decode("utf-8"))
    except Exception:  # 密文破损 / 填充非法 / 明文非 UTF-8 JSON——一律不外泄细节
        return None, "bad_envelope"
    if not isinstance(decrypted, dict):
        return None, "bad_envelope"
    return decrypted, None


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
