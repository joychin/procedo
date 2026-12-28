"""命令尾结算：变量索引与变量血缘（从 ops 抽出守 300 行红线）。

结算分两处调用：命令结束时（含嵌套边界的顺序结算，见
``settle_variables``）与嵌套调用边界——嵌套会改写命令级写方归因字段，
必须分段结算才不串写方（2026-12-28 修复后复查 R2）。
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flowork.engine.ops import CommandContext

__all__ = ["settle_variables", "sync_variable_history", "sync_variable_index"]


def sync_variable_index(ctx: CommandContext) -> None:
    """变量索引同步：触及实例的 searchable 变量同事务重写。"""
    from flowork.persistence.orm import ProcessInstanceRow
    from flowork.persistence.variable_index import sync_variable_index as _sync

    for instance_id in ctx.instances_touched:
        instance = ctx.session.get(ProcessInstanceRow, instance_id)
        if instance is not None:
            _sync(ctx.session, instance)


def sync_variable_history(ctx: CommandContext) -> None:
    """变量留痕：触及实例逐键 diff → wf_variable_history。

    全写方覆盖（发起/任务提交/钩子/消息/映射/外部命令），值相等跳过；
    仅外部更新命令（write_source=external_update）追发 variables_updated 事件
    （引擎内部写变量不发——防刷屏，血缘走表）。

    逐实例结算后把「改前快照」推进到当前值：嵌套调用的边界要分段结算
    （见 ``settle_variables``），命令尾再结算剩余段。
    """
    from flowork.events.domain import DomainEvent
    from flowork.persistence.orm import ProcessInstanceRow, VariableHistoryRow

    for instance_id in sorted(ctx.instances_touched):
        instance = ctx.session.get(ProcessInstanceRow, instance_id)
        if instance is None:
            continue
        before = ctx.variable_before.get(instance_id, {})
        after = dict(instance.variables or {})
        changes: list[dict[str, Any]] = []
        for name in sorted(set(before) | set(after)):
            old, new = before.get(name), after.get(name)
            if old == new:
                continue
            ctx.session.add(
                VariableHistoryRow(
                    id=ctx.engine.next_event_id(ctx.engine.config.now()),
                    instance_id=instance_id,
                    name=name,
                    old_value=old,
                    new_value=new,
                    source=ctx.write_source,
                    acted_by=ctx.write_actor,
                    # 统一引擎时钟（列 default 是墙钟——冻结钟下血缘行时刻与
                    # 命令/事件时刻分叉）
                    created_at=ctx.engine.config.now(),
                )
            )
            changes.append({"name": name, "old": old, "new": new})
        if changes and ctx.write_source == "external_update" and not instance.simulated:
            ctx.events.append(
                (
                    DomainEvent.VARIABLES_UPDATED,
                    {
                        "actor": ctx.write_actor,
                        "reason": ctx.write_reason,
                        "changes": changes,
                    },
                    instance_id,
                )
            )
        ctx.variable_before[instance_id] = copy.deepcopy(after)


def settle_variables(ctx: CommandContext) -> None:
    """把目前为止的变量改动按当前归因落账，并推进「改前快照」。

    嵌套调用边界用（nested_command）：嵌套会改写命令级的写方归因字段，必须
    在边界两侧分段结算——外层段按外层归因、嵌套段按嵌套归因（2026-12-28
    修复后复查 R2：修前整条命令被嵌套的归因覆盖，人对任务写入的变量记成
    机器人写的）。
    """
    sync_variable_history(ctx)
