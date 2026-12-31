"""实例结果面：同步发起（start_process_result）与结果查询（instance_result）。

流程响应契约（同步调用批）的 Python 入口。**同步调用不等待、不开线程**：引擎的
启动命令同步跑到静止——纯自动流程一次命令内即落 completed，命令返回什么状态就
是什么状态。终态即带结果信封返回；仍在跑（含人工任务/等待的 auto 流程）交调用方
按 instance_id 轮询结果查询（REST ``GET /v2/instances/{id}/result``）。

``invocation="async"`` 的定义拒绝同步请求（InvocationNotSupportedError，REST 422）
——检查在启动事务内、建实例之前，不会「先起一个再拒绝」。

RuntimeService 经 mixin 组合（engine.runtime 入口不变；``start_process`` 是本面的
薄壳，只取 instance_id——公开签名不变）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy.exc import IntegrityError

from procedo.engine.flow.instance_lifecycle import _load
from procedo.engine.pipeline.ops import CommandContext
from procedo.errors import DuplicateStartError
from procedo.tasks.models import FlowResult, InstanceResult

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.persistence.orm import ProcessInstanceRow

__all__ = ["InstanceResultMixin", "to_result"]

_REUSE = Literal["reject", "return_existing", "allow_duplicate"]


def to_result(instance: ProcessInstanceRow) -> InstanceResult:
    """实例行 → InstanceResult（result 列为信封 dict；未完成为 None）。"""
    result = FlowResult.model_validate(instance.result) if instance.result else None
    return InstanceResult(instance_id=instance.id, state=instance.state, result=result)


class InstanceResultMixin:
    """RuntimeService 的结果面：同步发起 + 结果查询。"""

    _engine: ProcessEngine

    # —— 跨 Mixin 依赖（RuntimeService 组合时由宿主类自身的 _start /
    # _existing_instance 遮蔽本桩；同 IncidentMixin 的 _cancel_in_ctx 先例）——
    def _start(self, *args: Any, **kwargs: Any) -> str:
        raise NotImplementedError

    def _existing_instance(self, ctx: Any, code: str, key: str) -> str | None:
        raise NotImplementedError

    def start_process_result(
        self,
        code: str,
        *,
        start_user: str,
        variables: dict[str, Any] | None = None,
        business_key: str | None = None,
        major: int | None = None,
        revision: int | None = None,
        idempotency_key: str | None = None,
        reuse: _REUSE = "reject",
        sync: bool = False,
        simulated: bool = False,
    ) -> InstanceResult:
        """发起流程并返回 ``InstanceResult{instance_id, state, result}``。

        Args:
            sync: 请求同步调用。定义声明 ``invocation="async"`` 时拒绝
                （InvocationNotSupportedError）；其余定义照常发起——命令内跑完
                即 state=completed 且带 result，仍在跑则 state=running/paused 且
                result=None（调用方按 instance_id 轮询）。其余参数同 ``start_process``。
        """

        def _command(ctx: CommandContext) -> InstanceResult:
            instance_id = self._start(
                ctx,
                code,
                start_user,
                variables,
                business_key,
                None,
                None,
                major,
                revision,
                idempotency_key,
                reuse,
                sync_requested=sync,
                simulated=simulated,
            )
            return to_result(_load(ctx, instance_id))

        try:
            return self._engine.execute(_command)
        except IntegrityError as exc:
            # 并发同 key 撞联合唯一索引：败者事务已回滚，新事务重查后按策略收口
            if idempotency_key is None or reuse == "allow_duplicate":
                raise
            existing = self._engine.execute(
                lambda ctx: self._existing_instance(ctx, code, idempotency_key)
            )
            if existing is None:
                raise
            if reuse == "reject":
                raise DuplicateStartError(
                    f"启动幂等键冲突（并发）：{code}#{idempotency_key} 已有实例 {existing}"
                ) from exc
            return self._engine.execute(lambda ctx: to_result(_load(ctx, existing)))

    def instance_result(self, instance_id: str) -> InstanceResult:
        """结果查询：实例状态 + 结果信封（未完成为 None；不存在 → InstanceNotFoundError）。"""
        return self._engine.execute(lambda ctx: to_result(_load(ctx, instance_id)))
