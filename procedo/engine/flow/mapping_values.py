"""映射右侧求值（目标名 → CEL 值表达式）的共用件。

赋值节点 ``mappings`` 与出错处置 ``error_mappings`` 共用；与子流程映射、流程
响应 mappings 同语义（各自模块内联实现、消息文案已被测试钉死，不在此收口）：

- 裸标识符且键缺失 → ``None``（数据缺失≠求值错；``missing_bare`` 全部映射位共用，
  含流程响应与子流程映射）；其余表达式严格；
- 求值错（FormulaError）＝技术故障 ``EngineExecutionError``（消息带节点与表达式）。

写入侧：两处都是**节点输出边界**（保留词拒收 + input 契约），并各自以独立
写方归因落变量血缘（``variable_write_source`` 分段结算，见 command_tail）。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.errors import EngineExecutionError
from procedo.expr.cel import FormulaError, evaluate_formula_value

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = [
    "WRITE_SOURCE_ASSIGN",
    "WRITE_SOURCE_ERROR_MAPPING",
    "evaluate_mappings",
    "missing_bare",
    "native_mapping_value",
]

WRITE_SOURCE_ASSIGN = "node_assign"  # 变量血缘的写方：赋值节点
WRITE_SOURCE_ERROR_MAPPING = "node_error_mapping"  # 变量血缘的写方：出错处置映射

_BARE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# CEL 字面量形似标识符——不是「缺键的变量」
_CEL_LITERALS = frozenset({"true", "false", "null"})


def missing_bare(expression: str, variables: Mapping[str, Any]) -> bool:
    """表达式是「裸标识符且上下文无此键」——映射语义下得 None（数据缺失≠求值错）。

    全部映射位共用（赋值/出错处置/流程响应/子流程映射）：``true``/``false``/
    ``null`` 是字面量不算缺键——修前三处既有映射位把它们当缺键变量求成 None
    （响应契约写 ``"flag": "true"`` 实际返回 null，套件走查发现）。
    """
    return (
        _BARE_IDENT.match(expression) is not None
        and expression not in _CEL_LITERALS
        and expression not in variables
    )


def native_mapping_value(value: Any) -> Any:
    """CEL 求值结果 → 原生 JSON 类型。

    celpy 的 IntType/DoubleType/StringType/MapType/ListType 是原生类型的子类，
    进了实例变量字典就是隐患——``IntType(1) == None`` 直接抛 TypeError（变量
    血缘结算比对新键旧值时踩中），JSON 列落库后读回又是原生类型（前后不一致）。
    datetime/timedelta 与宿主函数的原生返回值原样。
    """
    from celpy import celtypes

    if isinstance(value, celtypes.BoolType):
        return bool(value)
    if isinstance(value, (celtypes.IntType, celtypes.UintType)):
        return int(value)
    if isinstance(value, celtypes.DoubleType):
        return float(value)
    if isinstance(value, (celtypes.StringType, celtypes.BytesType)):
        return str(value)
    if isinstance(value, celtypes.NullType):
        return None
    if isinstance(value, celtypes.MapType):
        return {str(key): native_mapping_value(item) for key, item in value.items()}
    if isinstance(value, celtypes.ListType):
        return [native_mapping_value(item) for item in value]
    return value


_native = native_mapping_value


def evaluate_mappings(
    where: str,
    mappings: dict[str, str],
    *,
    variables: dict[str, Any],
    functions: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """逐条求值映射右侧（``where`` 进错误消息定位，如「变量赋值节点 calc.mappings」）。"""
    values: dict[str, Any] = {}
    for target, expression in mappings.items():
        if missing_bare(expression, variables):
            values[target] = None  # 裸标识符缺键：数据缺失≠求值错
            continue
        try:
            values[target] = native_mapping_value(
                evaluate_formula_value(expression, variables, functions=functions)
            )
        except FormulaError as exc:
            raise EngineExecutionError(
                f"{where}（{expression!r} → {target}）求值失败：{exc}"
            ) from exc
    return values
