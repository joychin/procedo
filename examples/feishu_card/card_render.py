# procedo-reference: feishu_card@0.4.0
"""飞书卡片 JSON 构造、token 频控与 webhook 验签（纯函数/小对象，便于单测与抄改）。"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Callable
from typing import Any

CARD_LIGHT_ACTIONS = frozenset({"complete", "claim"})  # 卡片只放无需表单的轻动作，其余引导 H5


def verify_lark_signature(
    timestamp: str, nonce: str, encrypt_key: str, raw_body: bytes, signature: str
) -> bool:
    """飞书 webhook 签名校验：兼容 sha256 拼接 hex 与 HMAC-SHA256 hex 两种写法（常量时间比较）。"""
    if not timestamp or not nonce or not signature:
        return False
    concat = f"{timestamp}{nonce}{encrypt_key}".encode() + raw_body
    sha_concat = hashlib.sha256(concat).hexdigest()
    hmac_hex = hmac.new(
        f"{timestamp}{nonce}{encrypt_key}".encode(), raw_body, hashlib.sha256
    ).hexdigest()
    # 字节化比较：真实 HTTP 栈允许头值含非 ASCII 字节（latin-1 解码），
    # str 版 compare_digest 遇非 ASCII 直接 TypeError → 裸 500
    return any(
        hmac.compare_digest(signature.lower().encode(), cand.encode())
        for cand in (sha_concat, hmac_hex)
    )


def sign_body(timestamp: str, nonce: str, encrypt_key: str, raw_body: bytes) -> str:
    """测试/联调辅助：按 sha256 拼接法给请求体签名。"""
    return hashlib.sha256(f"{timestamp}{nonce}{encrypt_key}".encode() + raw_body).hexdigest()


class TokenBudget:
    """更新卡片 token 频控：默认 30 分钟窗口内最多 2 次（飞书硬约束）。"""

    def __init__(
        self, clock: Callable[[], float] = time.time, window_seconds: float = 1800
    ) -> None:
        self._clock = clock
        self._window = window_seconds
        self._hits: dict[str, list[float]] = {}

    def try_consume(self, token: str) -> bool:
        now = self._clock()
        recent = [t for t in self._hits.get(token, []) if now - t < self._window]
        if len(recent) >= 2:
            self._hits[token] = recent
            return False
        recent.append(now)
        self._hits[token] = recent
        return True


def build_todo_card(
    data: dict[str, Any], *, h5_base_url: str, action: str = "complete", label: str = "同意"
) -> dict[str, Any]:
    """按 task_created 载荷建轻量审批卡片（飞书 interactive card JSON）。"""
    h5 = h5_base_url.rstrip("/")
    tid = str(data.get("task_id") or "")
    title = str(data.get("name") or data.get("activity_code") or "待办审批")
    amount_hint = data.get("business_key") or data.get("definition_code") or ""
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"审批待办：{title}"},
            "template": "blue",
        },
        "elements": [
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": (
                        f"**事项**：{title}\n**发起人**：{data.get('start_user') or '-'}\n"
                        f"**节点/单号**：{data.get('activity_code')} · {amount_hint}\n"
                        f"**截止**：{data.get('due_at') or '无'}"
                    ),
                },
            },
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": label},
                        "type": "primary",
                        "value": {"task_id": tid, "action": action},
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "去 H5 详情/驳回/转办"},
                        "type": "default",
                        "multi_url": {"url": f"{h5}/task/{tid}"},
                    },
                ],
            },
        ],
    }
