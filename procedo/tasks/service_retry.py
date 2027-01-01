"""service_task 动作调用与当场重试。

未配 ``retry``（或 ``max_retries=0``）：单次调用，异常归一 ``EngineExecutionError``
（既有语义不变）。配了 ``retry``：动作失败时在**同一命令内**原地重试——每次尝试包
一层存档点并复原命令级缓冲（``CommandMark``，与 on_error 处置同一份清单），失败尝试
的库内写入 / 事件 / 变量留痕全部回滚；退避走真实时间（不推进引擎时钟），全部失败
才抛错交给既有 ``on_error``——handler 抛的引擎错误族（``NodeError`` 等）原样抛、只补
重试次数，其余异常包成 ``EngineExecutionError``。

只治「几秒内能完」的抖动。不解决长耗时与进程重启（原地重试期间流程事务不提交、
发起方请求一直挂起）——那走手工接线：handler 内 ``create_worker_job`` 派活 + ``wait``
等回执。模拟试跑不经本模块的动作路径（service_task 恒 stub）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from time import sleep
from typing import TYPE_CHECKING

from procedo.engine.pipeline.command_mark import CommandMark
from procedo.engine.pipeline.errors import EngineExecutionError
from procedo.engine.pipeline.nested_command import _in_dbapi_transaction
from procedo.persistence.savepoint import savepoint

if TYPE_CHECKING:
    from procedo.definitions.builtin import ServiceTaskSpec
    from procedo.runtime.behavior import NodeContext

__all__ = ["invoke_handler"]

logger = logging.getLogger(__name__)

# 单次退避上限：翻倍再久也不能让发起方请求无限挂
_MAX_BACKOFF_SECONDS = 60.0


def invoke_handler(ctx: NodeContext, spec: ServiceTaskSpec, handler: Callable[..., None]) -> None:
    """执行动作；按 ``spec.retry`` 决定单次调用还是原地重试。"""
    policy = spec.retry
    # 无存档点就不假装能重试：回滚不了上一次的半截写入，重试只会叠加脏数据
    if policy is None or policy.max_retries <= 0 or not _in_dbapi_transaction(ctx.session):
        _invoke_once(ctx, spec, handler)
        return
    total = policy.max_retries + 1
    for attempt in range(1, total + 1):
        mark = CommandMark.capture(ctx.kernel)
        try:
            with savepoint(ctx.session):
                handler(_fresh_context(ctx), spec.params)
            return
        except Exception as exc:
            mark.restore(ctx.kernel)
            retried = attempt - 1  # 到此已重试的次数
            if attempt == total:
                if isinstance(exc, EngineExecutionError):
                    _annotate(exc, retried)
                    raise  # 同一个对象抛回去：类型 / code / traceback 原样
                raise _wrap(spec, exc, retried) from exc
            delay = min(policy.backoff_seconds * 2**retried, _MAX_BACKOFF_SECONDS)
            logger.warning(
                "service_task %s 动作 %r 第 %d 次尝试失败，%.1f 秒后重试：%s",
                spec.code,
                spec.action,
                attempt,
                delay,
                exc,
            )
            sleep(delay)


def _invoke_once(ctx: NodeContext, spec: ServiceTaskSpec, handler: Callable[..., None]) -> None:
    try:
        handler(ctx, spec.params)
    except EngineExecutionError:
        raise
    except Exception as exc:
        raise _wrap(spec, exc, None) from exc


def _wrap(spec: ServiceTaskSpec, exc: Exception, retried: int | None) -> EngineExecutionError:
    """技术故障 → 故障单：原始异常包成引擎错误，命令管线挂起实例；重试过的写明次数。"""
    suffix = "" if retried is None else f"（已当场重试 {retried} 次）"
    return EngineExecutionError(
        f"service_task {spec.code} 动作 {spec.action!r} 执行失败{suffix}：{exc}"
    )


def _annotate(error: EngineExecutionError, retried: int) -> None:
    """引擎错误族（``NodeError`` 等）耗尽后**原样抛出**，这里只往消息尾部补重试次数。

    类型与 ``code`` 不能丢：出错连线 / ``error_mappings`` 按 ``error.code`` 分流，``NodeError``
    取 ``code``、其余取类名——包成新的裸 ``EngineExecutionError`` 会让码退化成 ``"NodeError"``、
    走错分支。同一个对象抛回去，后续节点帧的 ``activity_code`` 归因照常补。
    """
    if error.args and isinstance(error.args[0], str):
        error.args = (f"{error.args[0]}（已当场重试 {retried} 次）", *error.args[1:])


def _fresh_context(ctx: NodeContext) -> NodeContext:
    """回滚后重建上下文：上一次尝试若抓过变量字典引用，它已随回滚失效。"""
    from procedo.engine.pipeline.context import RuntimeNodeContext

    return RuntimeNodeContext(ctx.kernel, ctx.session, ctx.instance, ctx.node, ctx.token)
