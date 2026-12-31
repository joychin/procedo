"""等待节点行为：等消息 / 等时长 / 两者竞速。

完成只经 :func:`finish_wait` 外部触发（消息命中 / 到时 / 广播唤醒三路统一），
``try_complete`` 恒 False；等待结果快照经 ``extra_variables``（ctx.routing_extra）
随路由注入（wait.* 仅出边条件可用，不落实例变量）。竞速仲裁零新代码——命中与到时
各经 touch 乐观锁串行，后到者查令牌已完结即 no-op。
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from procedo.definitions.wait_node import WaitSpec
from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.engine.pipeline.kernel import EngineExecutionError
from procedo.expr.cel import FormulaError, evaluate_formula_value
from procedo.runtime.behavior import NodeBehavior, NodeContext

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow, TokenRow

__all__ = ["WaitBehavior", "finish_wait", "schedule_wait_job"]


class WaitBehavior(NodeBehavior):
    """等待节点：on_enter 登记订阅与到时 Job；完成由外部触发收口 finish_wait。"""

    advances_on_message = True  # 消息命中即推进（NodeBehavior 类级标志）
    spec_cls = WaitSpec
    spec: WaitSpec

    def on_enter(self, ctx: NodeContext) -> None:
        spec = self.spec
        if ctx.instance.simulated:
            # 模拟：不订阅消息（消息面对试跑关闭），但到时 Job 照建并置
            # virtual——真实调度器不可见，由虚拟时钟按 run_at 兑现 elapsed
            if spec.timeout is not None:
                schedule_wait_job(ctx, spec)
            return
        if spec.message is not None:
            assert ctx.token is not None
            from procedo.engine.services.message_flow import subscribe_open

            command_ctx = ctx.kernel.command_ctx
            assert command_ctx is not None, "等待节点订阅须在命令事务内登记"
            subscribe_open(
                command_ctx,
                ctx.kernel.engine,
                instance_id=ctx.instance.id,
                token_id=ctx.token.id,
                node_id=spec.code,
                name=spec.message.name.strip(),
                correlation_key=self._correlation_key(ctx, spec),
            )
        if spec.timeout is not None:
            schedule_wait_job(ctx, spec)

    def try_complete(self, ctx: NodeContext) -> bool:
        return False  # 等待节点永不自完成（外部触发经 finish_wait 推进）

    def on_exit(self, ctx: NodeContext) -> None:
        self._cleanup(ctx)

    def on_cancel(self, ctx: NodeContext) -> None:
        self._cleanup(ctx)

    # —— 内部 ——

    def _correlation_key(self, ctx: NodeContext, spec: WaitSpec) -> str:
        """实例上下文求值一次并快照（Zeebe 同语义）；非 string=技术故障。"""
        from procedo.engine.flow.routing import evaluation_variables

        expression = spec.message.correlation_key if spec.message else None
        if not expression:
            return ""
        context = evaluation_variables(
            ctx.instance, ctx.variables, session=ctx.session, now=ctx.kernel.config.now()
        )
        try:
            value = evaluate_formula_value(expression, context, functions=_functions_of(ctx))
        except FormulaError as exc:
            raise EngineExecutionError(
                f"wait {spec.code} correlation_key 求值失败（{expression!r}）：{exc}"
            ) from exc
        if not isinstance(value, str):
            raise EngineExecutionError(
                f"wait {spec.code} correlation_key 须求值为 string"
                f"（{expression!r} → {type(value).__name__}）"
            )
        return value

    def _cleanup(self, ctx: NodeContext) -> None:
        """关本节点 open 订阅 + 删未触发的到时 Job（正常收尾/竞速败者共用）。"""
        assert ctx.token is not None
        from sqlalchemy import delete

        from procedo.persistence.orm import MessageSubscriptionRow

        ctx.session.execute(
            delete(MessageSubscriptionRow).where(
                MessageSubscriptionRow.instance_id == ctx.instance.id,
                MessageSubscriptionRow.node_id == ctx.node.code,
                MessageSubscriptionRow.state == "open",
            )
        )
        for job in ctx.session.scalars(select_jobs_of(ctx.instance.id)).all():
            payload = dict(job.payload or {})
            if payload.get("kind") == "wait_timeout" and payload.get("token_id") == ctx.token.id:
                ctx.session.delete(job)


def select_jobs_of(instance_id: str) -> Any:
    """实例的定时 Job 查询（清理用，避免行为层拼查询重复）。

    含 ``virtual``：模拟域的到时 Job 同样要随等待解决清掉（否则残留到
    下一次推钟空烧一轮）。
    """
    from sqlalchemy import select

    from procedo.persistence.orm import JobRow

    return select(JobRow).where(
        JobRow.instance_id == instance_id,
        JobRow.job_type == "timer",
        JobRow.state.in_(("scheduled", "virtual")),
    )


def schedule_wait_job(ctx: NodeContext, spec: WaitSpec) -> None:
    """登记到时 Job（与任务超时同款形态；暂停冻结/恢复顺延走既有 tick 规则）。

    模拟实例置 ``virtual``（真实调度器不可见，虚拟时钟兑现）。
    """
    import uuid

    from procedo.persistence.orm import JobRow

    assert ctx.token is not None
    assert spec.timeout is not None
    ctx.session.add(
        JobRow(
            id=uuid.uuid4().hex,
            job_type="timer",
            state="virtual" if ctx.instance.simulated else "scheduled",
            created_at=ctx.kernel.config.now(),  # 与 run_at 同钟
            run_at=ctx.kernel.config.now() + timedelta(minutes=spec.timeout.after_minutes),
            instance_id=ctx.instance.id,
            payload={
                "kind": "wait_timeout",
                "activity_code": spec.code,
                "token_id": ctx.token.id,
            },
        )
    )


def finish_wait(
    kernel: Kernel,
    session: Session,
    instance: ProcessInstanceRow,
    token: TokenRow,
    *,
    result: str,
    message_name: str | None = None,
    message_id: str | None = None,
) -> None:
    """等待解决收尾（消息命中/到时/广播统一入口，同事务）。

    与内核 _finish_and_route / 全员自动通过共用 complete_token_and_route 唯一序列，
    等待结果快照经 ``extra_variables`` 注入出边条件求值（不落实例变量）。
    """
    definition = kernel.definition_of(session, instance)
    node = definition.node(token.activity_code)
    if node is None:
        raise EngineExecutionError(f"令牌节点不存在：{token.activity_code}")
    ctx = RuntimeNodeContext(kernel, session, instance, node, token)
    try:  # 错误归因：等待收口失败定位到等待节点
        ctx.complete_and_route(
            extra_variables={
                "wait": {
                    "result": result,
                    "message_name": message_name,
                    "message_id": message_id,
                }
            }
        )
    except EngineExecutionError as error:
        from procedo.engine.pipeline.errors import attribute_node_error

        attribute_node_error(error, node.code)
        raise


def _functions_of(ctx: NodeContext) -> Any:
    from procedo.expr.context import expression_functions_of
    from procedo.tasks.facts import attach_node

    engine = getattr(ctx.kernel, "engine", None)
    functions = expression_functions_of(engine.config if engine else None)
    # node() 判断面在 correlation 位可用（catalog 位点承诺）——装配对齐
    # （目录放行、求值面未装配，fire 时必挂起）
    return attach_node(functions, ctx.session, ctx.instance.id)
