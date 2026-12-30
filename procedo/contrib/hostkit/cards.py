"""IM 卡片回执语义（成功 / 已处理 / 无权 / 请重试）。

只做「按钮点下去该回什么话」的语义归类，不碰传输（飞书/钉钉/企业微信各自
webhook 形状是宿主面的事——设计稿拍板④：卡片适配器只做飞书一家，不做通用
抽象层）。
"""

from __future__ import annotations

from procedo.api import NotFoundError, ProcedoError, TaskNotAvailableError
from procedo.contrib.hostkit.models import CardReceipt

__all__ = ["card_receipt"]


def card_receipt(outcome: BaseException | None, *, denied: bool = False) -> CardReceipt:
    """动作结果 → 卡片回执。

    ``denied=True`` 走宿主越权（403，``may_act`` 判的）；``outcome=None`` 成功；
    引擎拒绝按类型归一为「已处理/不可办」（含撤回口径），其余一律「请重试」。
    """
    if denied:
        return CardReceipt(kind="forbidden", text="你不是该任务的办理人")
    if outcome is None:
        return CardReceipt(kind="ok", text="已处理")
    if isinstance(outcome, (TaskNotAvailableError, NotFoundError)):
        return CardReceipt(
            kind="already_handled", text="该任务当前不可办（可能已处理），请刷新后重试"
        )
    if isinstance(outcome, ProcedoError):
        return CardReceipt(kind="retry", text="处理未成功，请重试")
    return CardReceipt(kind="retry", text="处理异常，请稍后重试")
