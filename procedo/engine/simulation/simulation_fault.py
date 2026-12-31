"""模拟故障注入：桩里的 ``{"$error": {"code", "message"}}``。

模拟不执行真实 handler，节点的「出错」只能靠注入。注入的故障与真实 handler
抛错**同路**（NodeError 是 EngineExecutionError，经行为层 on_enter 抛出）：节点
声明了 ``on_error`` 就按处置分支走（continue / 出错连线），没声明则模拟如实
报错——「兜底分支到底走不走」在试跑里可验，行业调研里「出错分支验证不了」
的空白由此补上。适用 service_task 与 call_activity（后者＝子流程「启动失败」，
不建子实例）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.errors import ProcedoError

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.engine.pipeline.errors import NodeError

__all__ = ["check_fault_shape", "injected_fault", "simulation_fault"]

FAULT_KEY = "$error"
_SHAPE = '{"$error": {"code": "错误码", "message": "错误描述"}}'


def check_fault_shape(node: str, stub: dict[str, Any]) -> None:
    """桩里的故障注入形状校验（parse_controls 调用）：code / message 须为字符串。"""
    fault = stub.get(FAULT_KEY)
    if fault is None:
        return
    if not isinstance(fault, dict) or any(
        key in fault and not isinstance(fault[key], str) for key in ("code", "message")
    ):
        raise ProcedoError(f"桩故障注入的形状须为 {_SHAPE}（节点 {node}）：{fault!r}")


def injected_fault(stub: dict[str, Any] | None) -> NodeError | None:
    """桩里的故障注入 → 待抛的 NodeError；无注入返回 None。"""
    if not stub or FAULT_KEY not in stub:
        return None
    from procedo.engine.pipeline.errors import NodeError

    fault = stub[FAULT_KEY] if isinstance(stub[FAULT_KEY], dict) else {}
    return NodeError(
        str(fault.get("code") or "SimulatedError"),
        str(fault.get("message") or "模拟注入的节点故障"),
    )


def simulation_fault(engine: ProcessEngine | None, instance_id: str, node: str) -> NodeError | None:
    """取节点桩并判故障注入（取桩即记「已消费」）；无桩/普通桩返回 None。"""
    from procedo.engine.simulation.simulation_controls import simulation_stub_of

    return injected_fault(simulation_stub_of(engine, instance_id, node))
