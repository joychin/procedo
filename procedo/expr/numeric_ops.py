"""CEL 算术与比较运算符的数值提升：整数与小数可以直接混算。

CEL 规范把 int 与 double 当两种类型，运算符两侧须同型、不自动转换——``amount * 0.5``、
``amount > 1.5`` 在标准 CEL 里是「no matching overload」。对写业务公式的人（尤其是按
Skill 生成流程的 AI）这是高频坑（折扣、比例、以小时计的时长），而且设计期不做类型
推断——发布能过、跑到才炸。cel-python 另有一处静默错误：``amount / 2.0`` 不报错，却按
整数除法算（21 / 2.0 得 10）。

做法：cel-python 把每个运算符实现成一个命名函数（``_*_``、``_>_``……），并公开了
「用户函数可覆盖」的 ``base_functions`` 表。本模块据此给出「先提升、再调原生实现」的
版本——一侧是整数（int/uint）、另一侧是小数（double）时把整数一侧转成 double，其余
情况原样交给原生函数：

- 整数之间的运算零变化（``amount / 2`` 仍是整数除法，与 CEL 规范一致）；
- 字符串、列表、时间/时长、逻辑运算零变化（不命中提升条件，调的就是原生函数）；
- 比较与 ``in`` 同样支持混型：``21 == 21.0`` 为真（cel-python 原生在混型相等上直接报错）；
  整数与 double 的相等/大小/成员比较按精确数学值比较（Python 原生 int/float 比较不把大整数
  截断成 float，>2^53 的整数与 double 比较不失真，NaN/±inf 按 IEEE 语义）；**算术**结果仍
  返回 double（>2^53 时存在二进制浮点舍入边界，见手册第 5 章）；
- ``in`` 对全数值列表同样支持混型：``21 in [21.0, 22.5]`` 为真；列表含非数值元素时不接管；
- 小数不支持取余：``amount % 0.5`` 由原生的静默截断（算出 0）变为报错——宁可报错，
  不要悄悄算错；
- 小数除以零一律报错：cel-python 对 ``0.5 / 0.0`` 给 inf，整数 ÷ 0.0 本来就报错——提升
  之后同一个公式不能因为变量今天是整数还是小数，一个报错、一个算出无穷大。

接入点唯一：`expr.cel._evaluate` 把本表并进交给 cel-python 的函数表（宿主注册的函数
排在本表之后——同名时宿主优先）。偏离 CEL 规范的这一点成文于手册第 5 章。
"""

from __future__ import annotations

import operator
from typing import Any

from celpy import celtypes
from celpy.evaluation import base_functions

__all__ = ["NUMERIC_OPERATOR_OVERRIDES", "PROMOTED_OPERATORS", "promote"]

# 本批提升的运算符：算术五个 + 比较四个 + 相等两个 + 成员判断一个
PROMOTED_OPERATORS = (
    "_+_",
    "_-_",
    "_*_",
    "_/_",
    "_%_",
    "_<_",
    "_<=_",
    "_>_",
    "_>=_",
    "_==_",
    "_!=_",
    "_in_",
)

_INTEGERS = (celtypes.IntType, celtypes.UintType)
_NUMBERS = (*_INTEGERS, celtypes.DoubleType)


def promote(left: Any, right: Any) -> tuple[Any, Any]:
    """一侧整数、一侧小数 → 两侧都成 double；其余原样返回。"""
    if isinstance(left, _INTEGERS) and isinstance(right, celtypes.DoubleType):
        return celtypes.DoubleType(float(left)), right
    if isinstance(right, _INTEGERS) and isinstance(left, celtypes.DoubleType):
        return left, celtypes.DoubleType(float(right))
    return left, right


_CMP_FUNCS = {
    "_<_": operator.lt,
    "_<=_": operator.le,
    "_>_": operator.gt,
    "_>=_": operator.ge,
    "_==_": operator.eq,
    "_!=_": operator.ne,
}


def _mixed_int_double_values(left: Any, right: Any) -> tuple[int | float, int | float] | None:
    """整数与 double 混型 → 解包为原生 int 与 float（不相互强转，保留精确值）；否则 None。"""
    if isinstance(left, _INTEGERS) and isinstance(right, celtypes.DoubleType):
        return int(left), float(right)
    if isinstance(right, _INTEGERS) and isinstance(left, celtypes.DoubleType):
        return float(left), int(right)
    return None


def _binary(name: str) -> Any:
    """比较/算术运算符的处理版：混型比较精确比，算术先提升再调原生实现。"""
    native = base_functions[name]
    cmp_func = _CMP_FUNCS.get(name)

    def promoted(left: Any, right: Any) -> Any:
        if cmp_func is not None:
            exact = _mixed_int_double_values(left, right)
            if exact is not None:
                # Python 原生 int/float 比较按精确数学值比较（含 NaN/±inf IEEE 语义）
                return celtypes.BoolType(cmp_func(exact[0], exact[1]))
        left, right = promote(left, right)
        if name == "_/_" and isinstance(right, celtypes.DoubleType) and right == 0.0:
            raise ZeroDivisionError("modulus or divide by zero")
        return native(left, right)

    promoted.__name__ = f"promoted_{name}"
    return promoted


def _membership() -> Any:
    """``in`` 的提升版：只接管「数值 ∈ 全数值列表」，其余原样交原生。

    原生逐个元素用 ``==`` 比对、类型不一致即报错；列表里混着非数值元素时不接管——
    那种写法按原生语义报错，不做猜测。
    """
    native = base_functions["_in_"]

    def promoted(left: Any, right: Any) -> Any:
        if (
            isinstance(right, celtypes.ListType)
            and isinstance(left, _NUMBERS)
            and all(isinstance(element, _NUMBERS) for element in right)
        ):
            equal_native = base_functions["_==_"]
            return celtypes.BoolType(
                any(
                    (
                        (exact[0] == exact[1])
                        if (exact := _mixed_int_double_values(left, element)) is not None
                        else bool(equal_native(left, element))
                    )
                    for element in right
                )
            )
        return native(left, right)

    promoted.__name__ = "promoted__in_"
    return promoted


# cel-python 升级后若改名/删运算符，这里不炸导入（可选便民功能不该拖垮整个包）——
# 由 tests/expr/test_numeric_promotion.py 的守卫钉住「全部运算符都被覆盖」，升级即红灯。
NUMERIC_OPERATOR_OVERRIDES: dict[str, Any] = {
    name: (_membership() if name == "_in_" else _binary(name))
    for name in PROMOTED_OPERATORS
    if name in base_functions
}
