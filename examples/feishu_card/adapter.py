# procedo-reference: feishu_card@0.4.0
"""飞书卡片参考适配器核心：outbox 推卡、回调裁决、先回执后更新（不做通用 IM 抽象）。"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

from examples.feishu_card.card_render import (
    CARD_LIGHT_ACTIONS,
    TokenBudget,
    build_todo_card,
    verify_lark_signature,
)
from procedo.api import (
    DomainEvent,
    IdempotentSink,
    OutboxConsumer,
    ProcedoError,
    ProcessEngine,
    TaskNotAvailableError,
    dispatch_task_action,
)
from procedo.contrib import hostkit


def build_outbox_consumer(
    engine: ProcessEngine, on_envelope: Callable[[dict[str, Any]], None]
) -> OutboxConsumer:
    """OutboxConsumer + IdempotentSink 标准组合（至少一次投递下按事件 id 幂等）。"""
    return OutboxConsumer(engine.session_factory, IdempotentSink(on_envelope))


class FeishuCardAdapter:
    """飞书卡片适配器实例（一个宿主进程一个；outbox 事件泵可手动 poll 或定时驱动）。"""

    def __init__(
        self,
        engine: ProcessEngine,
        *,
        h5_base_url: str = "http://127.0.0.1:8000",
        encrypt_key: str = "",
        open_id_to_user: dict[str, str] | None = None,
        user_to_open_id: dict[str, str] | None = None,
        pool_recipients: Callable[[dict[str, Any]], list[str]] | None = None,
        allow_unmapped_passthrough: bool = True,
        card_expire_days: float = 14.0,
        clock: Callable[[], float] = time.time,
        sender: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> None:
        self.engine = engine
        self.h5_base_url = h5_base_url.rstrip("/")
        self.encrypt_key = encrypt_key
        self.open_id_to_user = dict(open_id_to_user or {})
        self.user_to_open_id = dict(user_to_open_id or {})
        self.pool_recipients = pool_recipients
        self.allow_unmapped_passthrough = allow_unmapped_passthrough
        self.card_expire_days = card_expire_days
        self.clock = clock
        self.sender = sender  # None＝本地模拟发送（只记台账）；生产注入 HTTP 发送函数

        self.sent_cards: list[dict[str, Any]] = []
        self.card_updates: list[dict[str, Any]] = []
        self.token_updates_skipped = 0
        self.budget = TokenBudget(clock=clock)
        self._messages: dict[str, float] = {}
        self._carded_tasks: set[str] = set()
        self._consumer = build_outbox_consumer(engine, self.on_envelope)

    def pump(self) -> int:
        """消费一轮 outbox（宿主可放后台定时器或随业务操作触发）。"""
        return self._consumer.poll()

    def resolve_user(self, open_id: str) -> str | None:
        if open_id in self.open_id_to_user:
            return self.open_id_to_user[open_id]
        return open_id if (self.allow_unmapped_passthrough and open_id) else None

    def on_envelope(self, envelope: dict[str, Any]) -> None:
        if envelope.get("type") != DomainEvent.TASK_CREATED.value:
            return
        data = dict(envelope.get("data") or {})
        task_id = str(data.get("task_id") or "")
        if not task_id or task_id in self._carded_tasks:
            return
        assignee = str(data.get("assignee") or "")
        users = (
            [assignee] if assignee else (self.pool_recipients(data) if self.pool_recipients else [])
        )
        for user in users:
            msg_id = f"om_{uuid.uuid4().hex[:10]}"
            self._messages[msg_id] = self.clock()
            action, label = ("complete", "同意") if assignee else ("claim", "认领")
            record = {
                "msg_id": msg_id,
                "user": user,
                "open_id": self.user_to_open_id.get(user, user),
                "task_id": task_id,
                "sent_at": self._messages[msg_id],
                "card": build_todo_card(
                    data, h5_base_url=self.h5_base_url, action=action, label=label
                ),
            }
            if self.sender is not None:
                real_mid = self.sender("send_card", record)
                # 真实飞书发送返回真 message_id 时改用它登记发卡时间（用于 14 天有效期判定）
                if isinstance(real_mid, str) and real_mid:
                    self._messages[real_mid] = self.clock()
                    record["msg_id"] = real_mid
            self.sent_cards.append(record)
        self._carded_tasks.add(task_id)

    def _toast(self, kind: str, text: str, task_id: str = "") -> dict[str, Any]:
        types = {
            "ok": "success",
            "already_handled": "info",
            "forbidden": "error",
            "retry": "warning",
        }
        h5_url = f"{self.h5_base_url}/task/{task_id}" if task_id else f"{self.h5_base_url}/m"
        return {
            "toast": {"type": types[kind], "content": text},
            "x_procedo": {"receipt_kind": kind, "task_id": task_id, "h5_url": h5_url},
        }

    def _parse_callback(self, body: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
        ev = body.get("event") or {}
        operator = body.get("operator") or ev.get("operator") or {}
        open_id = str(body.get("open_id") or operator.get("open_id") or "")
        action_obj = body.get("action") or ev.get("action") or {}
        value = dict(action_obj.get("value") or {})
        ctx = body.get("context") or {}
        msg_id = str(body.get("open_message_id") or ctx.get("open_message_id") or "")
        return open_id, value, msg_id

    def handle_callback(
        self, body: dict[str, Any], raw_body: bytes, headers: dict[str, str]
    ) -> tuple[int, dict[str, Any], Callable[[], None] | None]:
        """回调裁决链；返回 (HTTP状态, 立即响应 JSON, 响应后再执行的卡片更新函数)。"""
        if body.get("type") == "url_verification" or ("challenge" in body and "action" not in body):
            return 200, {"challenge": body.get("challenge")}, None
        if self.encrypt_key and not self._check_sig(raw_body, headers):
            return 401, {"toast": {"type": "error", "content": "签名验证失败"}}, None

        open_id, value, msg_id = self._parse_callback(body)
        task_id = str(value.get("task_id") or "")
        action = str(value.get("action") or "")

        engine_user = self.resolve_user(open_id)
        if engine_user is None:
            return 200, self._toast("forbidden", "飞书账号未绑定审批人，请到 H5 登录"), None

        sent_at = self._messages.get(msg_id)
        if sent_at is not None and self.clock() - sent_at > self.card_expire_days * 86400:
            msg = f"卡片已超 {self.card_expire_days:g} 天有效期，请到 H5 办理"
            return 200, self._toast("already_handled", msg, task_id), None

        if action not in CARD_LIGHT_ACTIONS or not task_id:
            msg = f"该操作请前往 H5 页面完成：{self.h5_base_url}/task/{task_id}"
            return 200, self._toast("already_handled", msg, task_id), None

        task = self.engine.task.get_task(task_id)
        if task is None or (action not in task.available_actions and action != "claim"):
            receipt = hostkit.card_receipt(TaskNotAvailableError("任务已办结或不可办"))
            return 200, self._toast(receipt.kind, receipt.text, task_id), None

        denied = not hostkit.may_act(task, engine_user, action).allowed
        outcome: BaseException | None = None
        if not denied:
            try:
                step = {"comment": str(value.get("comment") or "")}
                dispatch_task_action(self.engine, task_id, action, actor=engine_user, step=step)
            except ProcedoError as exc:
                outcome = exc
        receipt = hostkit.card_receipt(outcome, denied=denied)
        resp = self._toast(receipt.kind, receipt.text, task_id)

        token = str(body.get("token") or "")
        defer = None
        if receipt.kind == "ok" and (token or msg_id):
            defer = self._make_card_updater(token or msg_id, msg_id, task_id, receipt.text)
        return 200, resp, defer

    def _check_sig(self, raw_body: bytes, headers: dict[str, str]) -> bool:
        lower = {k.lower(): v for k, v in headers.items()}
        return verify_lark_signature(
            lower.get("x-lark-request-timestamp", ""),
            lower.get("x-lark-request-nonce", ""),
            self.encrypt_key,
            raw_body,
            lower.get("x-lark-signature", ""),
        )

    def _make_card_updater(
        self, token_key: str, msg_id: str, task_id: str, text: str
    ) -> Callable[[], None]:
        def _update() -> None:
            if not self.budget.try_consume(token_key):
                self.token_updates_skipped += 1
                return
            card = {
                "header": {
                    "title": {"tag": "plain_text", "content": f"已办理：{text}"},
                    "template": "green",
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": (
                                f"详情与后续操作请见 [H5]({self.h5_base_url}/task/{task_id})"
                            ),
                        },
                    }
                ],
            }
            record = {
                "token": token_key,
                "msg_id": msg_id,
                "task_id": task_id,
                "receipt_kind": "ok",
                "card": card,
            }
            if self.sender is not None:
                self.sender("update_card", record)
            self.card_updates.append(record)

        return _update
