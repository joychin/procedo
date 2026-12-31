"""命令级缓冲快照（``CommandMark``）：存档点回滚时须同步复原的 Python 态。

存档点（SAVEPOINT）只管库内行；一次命令里还有一批**只活在内存**的缓冲——事件缓冲、
路由工作栈、处置出口表、归因集合、变量改前快照、延迟故障单、写方归因四元组。
回滚区间内动过它们而不复原，就会把「已撤销的事」带进下一次尝试 / 随命令提交
（典型症状：故障单挂到已回滚的实例上、命令尾把撤销记成一次反向改动、已回滚的
推进被外层泵继续弹出执行）。

两个消费方共用本清单：``error_handling.enter_with_error_handling``（on_error 处置的
进入段回滚）与 ``tasks.service_retry``（service_task 当场重试的每次尝试）。
``kernel._route_work`` 只截断快照时刻之后的尾部（之下可能有外层扇出余边项）。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from procedo.engine.pipeline.kernel import Kernel

__all__ = ["CommandMark"]


@dataclass(frozen=True)
class CommandMark:
    """一次快照：``capture`` 于存档点之前，``restore`` 于回滚之后。"""

    events_start: int
    touched_before: frozenset[str]
    history_before: dict[str, dict[str, Any]]
    deferred_before: int
    attribution: tuple[str, str | None, str | None, bool] | None
    work_start: int
    error_exits_before: dict[str, Any]

    @classmethod
    def capture(cls, kernel: Kernel) -> CommandMark:
        command_ctx: Any = getattr(kernel, "command_ctx", None)
        return cls(
            events_start=len(kernel.events),
            touched_before=(
                frozenset(command_ctx.instances_touched) if command_ctx is not None else frozenset()
            ),
            history_before=(
                {key: copy.deepcopy(value) for key, value in command_ctx.variable_before.items()}
                if command_ctx is not None
                else {}
            ),
            deferred_before=len(command_ctx.deferred_incidents) if command_ctx is not None else 0,
            attribution=(
                (
                    command_ctx.write_source,
                    command_ctx.write_actor,
                    command_ctx.write_reason,
                    command_ctx.suppress_events,
                )
                if command_ctx is not None
                else None
            ),
            work_start=len(kernel._route_work),
            error_exits_before=dict(kernel.error_exits),
        )

    def restore(self, kernel: Kernel) -> None:
        """回滚区间内动过的命令级缓冲复原（存档点只管行，不管这些 Python 态）。"""
        del kernel.events[self.events_start :]  # 对应行已回滚，事件不能先行
        del kernel._route_work[self.work_start :]
        # 处置出口表整表复原（回滚区间内写入口已随令牌回滚作废）
        kernel.error_exits.clear()
        kernel.error_exits.update(self.error_exits_before)
        command_ctx: Any = getattr(kernel, "command_ctx", None)
        if command_ctx is None:
            return
        command_ctx.instances_touched.intersection_update(self.touched_before)
        command_ctx.variable_before.clear()
        command_ctx.variable_before.update(self.history_before)
        del command_ctx.deferred_incidents[self.deferred_before :]
        if self.attribution is not None:
            (
                command_ctx.write_source,
                command_ctx.write_actor,
                command_ctx.write_reason,
                command_ctx.suppress_events,
            ) = self.attribution
