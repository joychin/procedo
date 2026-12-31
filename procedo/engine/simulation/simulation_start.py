"""模拟启动面：只建 simulated 实例不驱动（simulate 与场景共用的启动路径）。

拆出 runtime_service 守 300 行红线：启动本体（草稿直通、桩注册先于启动链、
隔离语义、instance_id 预生成）与驱动（simulation_runner）分居两文件。
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.errors import EngineExecutionError
from procedo.engine.pipeline.ops import CommandContext
from procedo.errors import SimulationFaultError

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine

__all__ = ["start_simulation"]


def start_simulation(
    engine: ProcessEngine,
    code: str,
    *,
    variables: dict[str, Any] | None = None,
    start_user: str = "simulator",
    major: int | None = None,
    revision: int | None = None,
    spec: dict[str, Any] | None = None,
    controls: dict[str, Any] | None = None,
) -> tuple[str, Any]:
    """只启动不驱动：返回（模拟实例 id，解析后的控制面）。

    场景运行器需要自己掌控驱动节奏（脚本按序推进），与 simulate
    共用同一启动路径（草稿直通、桩注册先于启动链、隔离语义全同）。
    """
    from procedo.engine.simulation.simulation_controls import (
        clear_simulation_state,
        parse_controls,
        register_simulation_stubs,
    )

    parsed = parse_controls(controls)
    # 先定实例 id：桩注册必须先于启动链（服务节点在启动命令内即会到访）
    instance_id = uuid.uuid4().hex
    if parsed.stubs:
        register_simulation_stubs(engine, instance_id, parsed.stubs)

    def _command(ctx: CommandContext) -> str:
        return engine.runtime._start(
            ctx,
            code,
            start_user,
            variables,
            None,
            None,
            None,
            major,
            revision,
            None,
            "reject",
            simulated=True,
            spec=spec,
            instance_id=instance_id,
        )

    try:
        engine.execute(_command)
    except EngineExecutionError as error:
        # 启动链上的未处置故障（典型：桩故障注入打到没声明 on_error 的节点）
        # ——实例整笔回滚出不了报告；桩值随即清理（实例已不存在）
        clear_simulation_state(engine, instance_id)
        raise SimulationFaultError(
            f"模拟在启动阶段失败——节点 {error.activity_code or '?'} 出错且未被接住：{error}"
            "（给该节点声明 on_error，或去掉这处故障注入）"
        ) from error
    return instance_id, parsed
