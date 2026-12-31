# procedo-reference: feishu_card@0.4.0
"""飞书卡片参考适配器核心：outbox 推卡、回调裁决、先回执后更新（不做通用 IM 抽象）。"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from examples.feishu_card.card_render import CARD_LIGHT_ACTIONS, TokenBudget, build_todo_card
from examples.feishu_card.card_security import (
    build_updated_card,
    decrypt_envelope,
    is_challenge_request,
    parse_callback_payload,
    verify_app_token,
    verify_transport_security,
)
from examples.feishu_card.card_store import DeliveryStore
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
        verification_token: str = "",
        open_id_to_user: dict[str, str] | None = None,
        user_to_open_id: dict[str, str] | None = None,
        pool_recipients: Callable[[dict[str, Any]], list[str]] | None = None,
        allow_unmapped_passthrough: bool = False,
        demo_mode: bool = False,
        timestamp_tolerance_seconds: float = 300.0,
        delivery_db_path: str | Path | None = None,
        delivery_store: DeliveryStore | None = None,
        card_expire_days: float = 14.0,
        clock: Callable[[], float] = time.time,
        sender: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> None:
        if not demo_mode and not encrypt_key:
            raise ValueError(
                "非 demo_mode 模式必须配置非空 encrypt_key 以校验回调签名；"
                "本地无凭证联调请显式传 demo_mode=True"
            )
        self.engine = engine
        self.h5_base_url = h5_base_url.rstrip("/")
        self.encrypt_key = encrypt_key
        self.verification_token = verification_token
        self.open_id_to_user = dict(open_id_to_user or {})
        self.user_to_open_id = dict(user_to_open_id or {})
        self.pool_recipients = pool_recipients
        self.allow_unmapped_passthrough = allow_unmapped_passthrough
        self.demo_mode = demo_mode
        self.timestamp_tolerance_seconds = timestamp_tolerance_seconds
        self.card_expire_days = card_expire_days
        self.clock = clock
        self.sender = sender  # None＝本地模拟发送（只记台账）；生产注入 HTTP 发送函数

        self.sent_cards: list[dict[str, Any]] = []
        self.card_updates: list[dict[str, Any]] = []
        self.token_updates_skipped = 0
        self.budget = TokenBudget(clock=clock)
        # _messages 是进程内热缓存（供测试直接调整过期时间）；持久真源在 delivery_store
        self._messages: dict[str, float] = {}
        self.delivery_store = delivery_store or DeliveryStore(delivery_db_path)
        self._pump_lock = threading.RLock()
        self._consumer = build_outbox_consumer(engine, self.on_envelope)

    def pump(self) -> int:
        """消费一轮 outbox（宿主可放后台定时器或随业务操作触发）。"""
        with self._pump_lock:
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
        if not task_id:
            return
        assignee = str(data.get("assignee") or "")
        users = (
            [assignee] if assignee else (self.pool_recipients(data) if self.pool_recipients else [])
        )
        # 按 (task_id, recipient) 逐个去重并持久化：部分收件人发送失败重试时只补发未发者
        with self._pump_lock:
            for user in users:
                if self.delivery_store.is_sent(task_id, user):
                    continue
                local_msg_id = f"om_{uuid.uuid4().hex[:10]}"
                action, label = ("complete", "同意") if assignee else ("claim", "认领")
                record = {
                    "msg_id": local_msg_id,
                    "user": user,
                    "open_id": self.user_to_open_id.get(user, user),
                    "task_id": task_id,
                    "card": build_todo_card(
                        data, h5_base_url=self.h5_base_url, action=action, label=label
                    ),
                }
                if self.sender is not None:
                    real_mid = self.sender("send_card", record)
                    # 真实飞书发送返回真 message_id 时用它登记发卡时间（用于 14 天有效期判定）
                    if isinstance(real_mid, str) and real_mid:
                        record["msg_id"] = real_mid
                now = self.clock()
                record["sent_at"] = now
                self._messages[record["msg_id"]] = now
                self.delivery_store.record_sent(task_id, user, record["msg_id"], now)
                self.sent_cards.append(record)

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

    def _sent_at_of(self, msg_id: str) -> float | None:
        if msg_id in self._messages:
            return self._messages[msg_id]
        return self.delivery_store.sent_at_of_message(msg_id)

    def handle_callback(
        self, body: dict[str, Any], raw_body: bytes, headers: dict[str, str]
    ) -> tuple[int, dict[str, Any], Callable[[], None] | None]:
        """回调裁决链；返回 (HTTP状态, 立即响应 JSON, 响应后再执行的卡片更新函数)。

        安全链顺序：明文 challenge 直通 → 签名+时间窗（对密文原文验，飞书原样
        签名）→ ``{"encrypt": ...}`` AES 信封解密（验签通过后才动）→ 解密内层的
        challenge（URL 配置挑战也走加密信封）→ 解析 + Verification Token 比对 →
        业务裁决。任一环不过直接 401，不触碰引擎。
        """
        if is_challenge_request(body):
            return 200, {"challenge": body.get("challenge")}, None
        sec_err = verify_transport_security(
            raw_body,
            headers,
            encrypt_key=self.encrypt_key,
            clock=self.clock,
            tolerance_seconds=self.timestamp_tolerance_seconds,
            demo_mode=self.demo_mode,
        )
        if sec_err is None and isinstance(body.get("encrypt"), str) and self.encrypt_key:
            body, sec_err = decrypt_envelope(body, self.encrypt_key)
        if sec_err is not None:
            resp = self._toast("forbidden", "回调鉴权失败")
            resp["x_procedo"]["auth_error"] = sec_err
            return 401, resp, None
        if is_challenge_request(body):
            return 200, {"challenge": body.get("challenge")}, None
        payload = parse_callback_payload(body)
        vt_err = verify_app_token(payload.app_token, self.verification_token)
        if vt_err is not None:
            resp = self._toast("forbidden", "回调鉴权失败", str(payload.value.get("task_id") or ""))
            resp["x_procedo"]["auth_error"] = vt_err
            return 401, resp, None

        task_id = str(payload.value.get("task_id") or "")
        action = str(payload.value.get("action") or "")

        engine_user = self.resolve_user(payload.open_id)
        if engine_user is None:
            return 200, self._toast("forbidden", "飞书账号未绑定审批人，请到 H5 登录"), None

        sent_at = self._sent_at_of(payload.msg_id)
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
                step = {"comment": str(payload.value.get("comment") or "")}
                dispatch_task_action(self.engine, task_id, action, actor=engine_user, step=step)
            except ProcedoError as exc:
                outcome = exc
        receipt = hostkit.card_receipt(outcome, denied=denied)
        ok_text = "已认领，待办理" if (action == "claim" and receipt.kind == "ok") else receipt.text
        resp = self._toast(receipt.kind, ok_text, task_id)

        # 频控 key：v2 用单次回调 event.token；v1 用 msg_id，绝不用应用 Verification Token
        budget_key = payload.update_token or payload.msg_id
        defer = None
        if receipt.kind == "ok" and budget_key:
            defer = self._make_card_updater(
                budget_key, payload.update_token, payload.msg_id, task_id, ok_text, action
            )
        return 200, resp, defer

    def _make_card_updater(
        self,
        budget_key: str,
        update_token: str,
        msg_id: str,
        task_id: str,
        text: str,
        action: str = "complete",
    ) -> Callable[[], None]:
        def _update() -> None:
            if not self.budget.try_consume(budget_key):
                self.token_updates_skipped += 1
                return
            record = {
                "budget_key": budget_key,
                "update_token": update_token or None,  # v2 单次回调更新 token（可选）
                "msg_id": msg_id,  # 消息更新接口路径参数维度
                "token": update_token or msg_id,  # 兼容字段：绝不放应用 Verification Token
                "task_id": task_id,
                "receipt_kind": "ok",
                "card": build_updated_card(self.h5_base_url, task_id, text, action=action),
            }
            if self.sender is not None:
                self.sender("update_card", record)
            self.card_updates.append(record)

        return _update
