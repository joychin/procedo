"""否决侧出口的回退路由：激活驳回目标（进入节点即满足否决条件时用）。

与驳回动作的出口段同一语义：目标解析 = 节点配置 reject_target > 来源节点；
并行兄弟令牌归零；目标节点以 reject_flag 重建（发起人 / 原办理人拿到重办任务）。
"""

from __future__ import annotations

from typing import Any

from procedo.persistence.orm import TaskHistoryRow
from procedo.runtime.lifecycle import TokenState
from procedo.tasks.vote import vote_criteria

__all__ = ["activate_reject_exit"]


def activate_reject_exit(
    kernel: Any,
    session: Any,
    instance: Any,
    node: Any,
    token: Any,
    *,
    actor: str = "system:exit_reject",
) -> None:
    """否决侧出口的回退路由：取消其它未完令牌、激活驳回目标（与驳回动作同一语义）。

    用在「进入节点即满足否决条件」（如 ``disapprove_exit`` 用变量写「金额 >= 1000 即否决」）
    的自动收口：否决了就要退回驳回目标，不能嘴上标记翻闭、路线照常往下走。
    目标解析 = 节点配置 ``reject_target`` > 来源节点；目标节点以 ``reject_flag`` 重建。
    """
    from sqlalchemy import select

    from procedo.definitions.builtin import UserTaskSpec
    from procedo.engine.pipeline.errors import RejectTargetMissing
    from procedo.persistence.orm import TokenRow as _TokenRow
    from procedo.tasks.auto_pass import archive_auto_pass

    spec = node if isinstance(node, UserTaskSpec) else None
    reject_target = (spec.reject_target if spec else None) or token.source_activity_code
    if not reject_target:
        raise RejectTargetMissing(f"节点 {node.code} 无可用驳回目标")
    for other in kernel.tokens(session, instance.id, states=(TokenState.UNFINISHED.value,)):
        if other.id != token.id:
            kernel.cancel_token(session, other, cause="reject", actor=actor)
    for pending in kernel.tasks(session, instance.id, token_id=token.id):
        archive_auto_pass(
            kernel,
            session,
            pending,
            comment="节点已否决",
            cause_token_id=token.id,
            reason="node_rejected",
        )
    latest_settled = (
        select(_TokenRow.id)
        .where(
            _TokenRow.instance_id == instance.id,
            _TokenRow.activity_code == reject_target,
            _TokenRow.state != TokenState.UNFINISHED.value,
        )
        .order_by(_TokenRow.token_no.desc())
        .limit(1)
    )
    stmt = select(TaskHistoryRow).where(
        TaskHistoryRow.instance_id == instance.id,
        TaskHistoryRow.activity_code == reject_target,
        *vote_criteria(),
    )
    latest_token_id = session.scalars(latest_settled).first()
    if latest_token_id is not None:
        stmt = stmt.where(TaskHistoryRow.token_id == latest_token_id)
    handlers = [row.assignee for row in session.scalars(stmt)]
    manual = {reject_target: list(dict.fromkeys(handlers))} if handlers else None
    definition = kernel.definition_of(session, instance)
    target_node = definition.node(reject_target)
    if target_node is None:
        raise RejectTargetMissing(f"驳回目标节点不存在：{reject_target}")
    kernel.activate(
        session,
        instance,
        target_node,
        source_activity_code=node.code,
        reject_flag=True,
        manual_participants=manual,
    )
