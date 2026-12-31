"""流程响应契约的结果求值：FlowResult 信封在结束节点求值落实例 result 列。

信封 ``{outcome, code, message, data}``：

- ``outcome`` 是**业务**成败（success/failure）——流程状态恒落 completed，与引擎级
  ``failed``（技术故障语义）分开：业务被拒不该触发运维告警；
- ``code`` / ``message``：流程级默认（success→"0"/"success"、failure→"1"/"failure"）
  由结束节点逐个覆盖（字面量；动态值放 data）；
- ``data``：响应契约 ``mappings``（字段名 → CEL 值表达式）在实例上下文求值——
  变量 + initiator/instance/now + node()/prev_task 判断面词汇；裸标识符缺键得
  None（数据缺失≠求值错，同子流程映射），其余求值错＝技术故障；``schema`` 有值
  时结果不合格同样是技术故障（图纸自己产出了不合约的输出）。

消费方三处共用这一份落库值：同步调用返回、结果查询、process_completed 事件载荷。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.engine.flow.mapping_values import missing_bare, native_mapping_value
from procedo.engine.pipeline.errors import EngineExecutionError
from procedo.tasks.facts import attach_node, instance_facts, prev_task_snapshot

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.definition import ProcessDefinition
    from procedo.engine.pipeline.kernel import Kernel
    from procedo.persistence.orm import ProcessInstanceRow

__all__ = ["ensure_instance_result", "resolve_flow_result", "result_of"]

_DEFAULTS = {"success": ("0", "success"), "failure": ("1", "failure")}


def resolve_flow_result(
    session: Session,
    instance: ProcessInstanceRow,
    definition: ProcessDefinition,
    *,
    config: Any,
    outcome: str = "success",
    code: str = "",
    message: str = "",
) -> dict[str, Any]:
    """按响应契约求值结果信封（结束节点带自身 outcome/code/message 覆盖）。"""
    from procedo.engine.flow.route_audit import _jsonable
    from procedo.expr.cel import FormulaError, evaluate_formula_value
    from procedo.expr.context import expression_context, expression_functions_of

    response = definition.response
    data: dict[str, Any] = {}
    if response is not None and response.mappings:
        context = expression_context(
            instance.variables or {},
            start_user=instance.start_user,
            instance=instance_facts(instance),
            now=config.now(),
            prev_task=prev_task_snapshot(session, instance.id),
        )
        functions = attach_node(expression_functions_of(config), session, instance.id)
        for target, expression in response.mappings.items():
            if missing_bare(expression, context):
                data[target] = None  # 裸标识符缺键：数据缺失≠求值错
                continue
            try:
                data[target] = _jsonable(
                    native_mapping_value(
                        evaluate_formula_value(expression, context, functions=functions)
                    )
                )
            except FormulaError as exc:
                raise EngineExecutionError(
                    f"流程响应 mappings.{target} 求值失败（{expression!r}）：{exc}"
                ) from exc
    if response is not None and response.data_schema:
        from procedo.definitions.contract import validate_input_contract

        try:
            validate_input_contract(response.data_schema, data, boundary="response")
        except Exception as exc:  # 契约不合格 / schema 本身非法 → 技术故障（图纸缺陷）
            raise EngineExecutionError(f"流程响应数据不符合 response.data_schema：{exc}") from exc
    default_code, default_message = _DEFAULTS.get(outcome, _DEFAULTS["success"])
    return {
        "outcome": outcome if outcome in _DEFAULTS else "success",
        "code": code or default_code,
        "message": message or default_message,
        "data": data,
    }


def ensure_instance_result(kernel: Kernel, session: Session, instance: ProcessInstanceRow) -> None:
    """completed 实例恒有结果：结束节点未先写入（管理员强制完成）按流程级默认求值。"""
    if instance.result is not None:
        return
    definition = kernel.definition_of(session, instance)
    instance.result = resolve_flow_result(session, instance, definition, config=kernel.config)


def result_of(instance: ProcessInstanceRow) -> dict[str, Any] | None:
    """实例 result 列 → 信封 dict（未完成为 None）。"""
    return dict(instance.result) if instance.result is not None else None
