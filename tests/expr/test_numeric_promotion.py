"""expr/numeric_ops.py：CEL 运算符的数值提升（2026-12-30，用户「开干」）。

整数与小数可以直接混算——CEL 规范要求运算符两侧同型、不自动转换（``amount * 0.5`` /
``amount > 1.5`` 在标准 CEL 里是 no matching overload），对写业务公式的人与按 Skill 生成
流程的 AI 是高频坑，且设计期不做类型推断、发布能过跑到才炸；cel-python 另有一处静默
错误（``amount / 2.0`` 按整数除法算）。本文件钉死：混算成立、整数之间零变化、非数值
运算零变化（与原生 cel-python 逐条对照）、该报错的仍然报错、与宿主函数共存、端到端
（条件路由 / 赋值节点），以及 cel-python 升级守卫（全部目标运算符都被覆盖，改名即红灯）。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import celpy
import pytest
from celpy.adapter import json_to_cel
from celpy.evaluation import base_functions

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable
from procedo.expr.cel import FormulaError, evaluate_formula, evaluate_formula_value
from procedo.expr.numeric_ops import NUMERIC_OPERATOR_OVERRIDES, PROMOTED_OPERATORS

_VARS = {"amount": 21, "count": 3, "rate": 0.5}


# —— 混算成立（修前全部「no matching overload」，除法静默算错）——


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("amount * 0.5", 10.5),
        ("0.5 * amount", 10.5),
        ("amount + 0.5", 21.5),
        ("amount - 0.5", 20.5),
        ("amount / 2.0", 10.5),
        ("amount > 1.5", True),
        ("amount > 21.0", False),
        ("amount >= 21.0", True),
        ("amount < 21.5", True),
        ("amount <= 21.0", True),
        ("amount == 21.0", True),
        ("amount != 21.5", True),
        ("-amount * 0.5", -10.5),
        ("(amount + count) * 0.5", 12.0),
        ("amount * rate + 1", 11.5),
        ("amount * 0.5 == 10.5", True),
        ("amount > 2.5 && count < 1.5", False),
        ("amount > 20.5 ? 'big' : 'small'", "big"),
        ("amount in [20.5, 21.0]", True),
        ("amount in [20.5, 22.5]", False),
        ("rate in [1, 0.5]", True),
        ("21.0 in [21]", True),  # 小数在整数列表里找，同样提升
        ("[1, 2, 3].map(x, x * 0.5)", [0.5, 1.0, 1.5]),
        ("[1, 2, 3].filter(x, x > 1.5)", [2, 3]),
    ],
)
def test_int_and_double_mix_freely(formula: str, expected: object) -> None:
    assert evaluate_formula_value(formula, _VARS) == expected


def test_promoted_results_are_floats_not_ints() -> None:
    """提升后的结果是浮点（cel-python 的 double 运算返回原生 float）；整数之间仍是 IntType。"""
    from celpy import celtypes

    half = evaluate_formula_value("amount * 0.5", _VARS)
    assert isinstance(half, float) and not isinstance(half, int)
    assert isinstance(evaluate_formula_value("amount * 2", _VARS), celtypes.IntType)
    assert evaluate_formula("amount > 1.5", _VARS) is True  # 条件位 bool 收敛不变


# —— 零变化：整数之间 ——


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("amount / 2", 10),  # 整数相除仍是整数除法（CEL 规范）
        ("1 / 3 * 3.0", 0.0),  # 整数之间先算：1 / 3 得 0，再乘小数是 0.0（要小数精度先写 1.0）
        ("amount * 2", 42),
        ("amount + 2", 23),
        ("amount - 2", 19),
        ("amount % 2", 1),
        ("amount > 2", True),
        ("amount == 21", True),
        ("rate * 2", 1.0),  # 小数在左本就能算
        ("double(amount) * 0.5", 10.5),  # 显式转换写法照旧成立
    ],
)
def test_integer_semantics_unchanged(formula: str, expected: object) -> None:
    assert evaluate_formula_value(formula, _VARS) == expected


# —— 零变化：非数值运算 ——


def test_non_numeric_operators_untouched() -> None:
    assert evaluate_formula_value("'a' + 'b'", {}) == "ab"
    assert evaluate_formula_value("[1, 2] + [3]", {}) == [1, 2, 3]
    assert evaluate_formula_value("amount in [21, 22]", _VARS) is True
    assert evaluate_formula_value("duration('90s') * 2", {}) == timedelta(seconds=180)
    assert (
        evaluate_formula_value("timestamp('2026-01-01T00:00:00Z') + duration('1h')", {}).isoformat()
        == "2026-01-01T01:00:00+00:00"
    )
    assert evaluate_formula("(true && false) || true", {}) is True
    assert evaluate_formula_value("'x' == 'x' && 'y' != 'x'", {}) is True
    assert evaluate_formula_value("[1, 2].size()", {}) == 2


def _vanilla(formula: str, variables: dict[str, object]) -> object:
    """对照组：不经提升、直接交给 cel-python（bool 收敛与值位入口对齐）。"""
    env = celpy.Environment()
    program = env.program(env.compile(formula))
    value = program.evaluate({key: json_to_cel(item) for key, item in variables.items()})
    return bool(value) if isinstance(value, celpy.celtypes.BoolType) else value


def _outcome(run: Callable[[], object]) -> tuple[str, str]:
    """只看「算没算出来、算出什么」——报错文本两边包装不同，不比。"""
    try:
        return "ok", repr(run())
    except Exception:
        return "error", ""


_VANILLA_VARS = {**_VARS, "name": "x"}

# 不涉「整数遇小数」的公式：整数之间、小数之间、字符串/列表/时间/逻辑/uint，以及原生就报错的写法
_UNCHANGED = [
    "amount / 2",
    "amount % 2",
    "amount * count",
    "amount - count",
    "amount + count",
    "amount > 2",
    "amount == 21",
    "amount != 21",
    "amount <= 21",
    "amount >= 21",
    "rate / 0.5",
    "rate * 2",
    "rate + 1.0",
    "rate == 0.5",
    "rate > 0.25",
    "rate % 1.0",
    "amount / 0",
    "amount % 0",
    "amount + 'x'",
    "'x' * 3",
    "null + 1",
    "name + name",
    "name == 'x'",
    "[1, 2] + [3]",
    "[1, 2].size()",
    "'a' in {'a': 1}",
    "amount in [21, 22]",
    "rate in [0.5, 1.0]",
    "1 in []",
    # 列表里数值与非数值混放：不接管，沿用原生语义（类型不一致即报错）
    "amount in [21.0, 'x']",
    "duration('90s') * 2",
    "duration('90s') / 2",
    "duration('90s') % 60",
    "duration('90s') > duration('1m')",
    # 时长/时间不是整数，不参与提升（原生报错，提升后仍报错，不会变成一个普通小数）
    "duration('90s') * 2.0",
    "duration('90s') / 2.0",
    "duration('90s') % 60.0",
    "timestamp('2026-01-01T00:00:00Z') + duration('1h')",
    "timestamp('2026-01-01T00:00:00Z') > timestamp('2025-12-31T00:00:00Z')",
    "true && false",
    "true || false",
    "!true",
    "true == true",
    "true * 0.5",
    "null == null",
    "uint(3) + amount",
    "amount + uint(3)",
    "uint(3) * amount",
    "amount == uint(3)",
    "uint(3) > amount",
    "int(3.9)",
    "double(amount)",
    "string(amount)",
    "type(amount) == int",
    "1e308 / 1e-308",
    "-rate * 2",
]


@pytest.mark.parametrize("formula", _UNCHANGED)
def test_matches_vanilla_celpy_when_no_mixing(formula: str) -> None:
    """提升只改「整数遇小数」：其余公式的结果（或报错）必须与原生 cel-python 一致。"""
    assert _outcome(lambda: evaluate_formula_value(formula, _VANILLA_VARS)) == _outcome(
        lambda: _vanilla(formula, _VANILLA_VARS)
    )


# —— 该报错的仍然报错 ——


@pytest.mark.parametrize(
    ("formula", "why"),
    [
        ("amount / 0", "整数除零"),
        ("amount / 0.0", "整数 ÷ 0.0：修前报错，提升后不得变成 inf"),
        (
            "rate / 0.0",
            "小数 ÷ 0.0：cel-python 原生给 inf；与上一行只差变量类型，不能一个报错一个无穷大",
        ),
        ("0.0 / 0.0", "零 ÷ 零"),
        ("amount / (rate - rate)", "除数是算出来的 0.0，同样报错"),
        ("amount % 0.5", "小数不支持取余——修前静默截断算出 0"),
        ("'x' * 0.5", "字符串不能乘小数"),
        ("amount + 'x'", "整数不能加字符串"),
    ],
)
def test_real_errors_still_raise(formula: str, why: str) -> None:
    with pytest.raises(FormulaError, match=r"no matching overload|divide by zero"):
        evaluate_formula_value(formula, _VARS)


def test_host_functions_coexist_and_take_precedence() -> None:
    """宿主函数与提升后的运算符同表共存；宿主若真注册了同名运算符，宿主优先。"""
    from celpy import celtypes

    def triple(value: object) -> object:
        return celtypes.IntType(int(value) * 3)  # type: ignore[arg-type]

    assert evaluate_formula_value("triple(count) * 0.5", _VARS, functions={"triple": triple}) == 4.5
    # 宿主显式覆盖运算符（极少见，但优先级要说清）
    assert (
        evaluate_formula_value(
            "amount * 2", _VARS, functions={"_*_": lambda a, b: celtypes.IntType(0)}
        )
        == 0
    )


# —— 端到端：同一个求值入口 ——


def test_mixed_arithmetic_works_end_to_end_in_routing_and_assign() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mixed")
        .start()
        .assign("calc", mappings={"payable": "amount * 0.8", "hours": "minutes / 60.0"})
        .branch("check")
        .end("big")
        .end("small")
        .connect("start", "calc")
        .connect("calc", "check")
        .flow("check", "big", condition="payable > 1000.5")
        .flow("check", "small", default=True)
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="minutes", type="number"),
                ProcessVariable(name="payable", type="number"),
                ProcessVariable(name="hours", type="number"),
            ]
        )
    )
    iid = engine.runtime.start_process(
        "mixed", start_user="u1", variables={"amount": 2000, "minutes": 90}
    )
    variables = engine.runtime.variables_of(iid)
    assert variables["payable"] == 1600.0 and variables["hours"] == 1.5
    tokens = [token.activity_code for token in engine.history.tokens(iid)]
    assert tokens == ["start", "calc", "check", "big"]  # 1600.0 > 1000.5 走大额


# —— cel-python 升级守卫 ——


def test_every_target_operator_is_overridden() -> None:
    """cel-python 升级后若改名/删运算符，numeric_ops 会静默少覆盖——这里红灯。

    升级 celpy 后本条红：先核对新版 ``base_functions`` 的运算符名与提升是否仍必要
    （上游若自己修了混型运算，可缩小 PROMOTED_OPERATORS），别直接删测试。
    """
    missing = [name for name in PROMOTED_OPERATORS if name not in NUMERIC_OPERATOR_OVERRIDES]
    assert not missing, f"cel-python 的 base_functions 已无这些运算符：{missing}"
    for name in PROMOTED_OPERATORS:
        assert NUMERIC_OPERATOR_OVERRIDES[name] is not base_functions[name]


# —— batch-review-2026-12-31 F-P1-04：>2^53 大整数与浮点比较精确，不静默误判 ——


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("9007199254740993 > 9007199254740992.0", True),
        ("9007199254740993 == 9007199254740992.0", False),
        ("9007199254740993 != 9007199254740992.0", True),
        ("9007199254740993 <= 9007199254740992.0", False),
        ("9007199254740993 >= 9007199254740993.0", True),
        ("9007199254740993 < 9007199254740994.0", True),
        ("9007199254740992.0 < 9007199254740993", True),
        ("9007199254740993 in [9007199254740992.0]", False),
        ("9007199254740994 in [9007199254740994.0, 1.5]", True),
        ("9007199254740994 in [9007199254740993.0, 1.5]", False),  # 字面量 double 舍入为 2^53
        ("9223372036854775807 == 9223372036854775808.0", False),
        ("9223372036854775807 < 9223372036854775808.0", True),
        ("uint(9223372036854775807) == 9223372036854775808.0", False),
        ("uint(9223372036854775807) < 9223372036854775808.0", True),
    ],
)
def test_large_int_double_comparison_is_exact(formula: str, expected: bool) -> None:
    assert evaluate_formula(formula, {}) is expected


def test_large_int_arithmetic_still_returns_double() -> None:
    # 拍板边界：算术保持 double 结果语义（>2^53 精度截断已在文档声明）；比较不走 float 截断
    result = evaluate_formula_value("9007199254740993 - 0.0", {})
    assert isinstance(result, float)


# —— batch-review-2026-12-31 F-P1-04：in 混合列表逐元素精确相等 ——
def test_membership_mixed_int_double_exact_with_non_numeric_untouched() -> None:
    assert evaluate_formula("9007199254740993 in [1.0, 9007199254740992.0, 3.5]", {}) is False
    # 原生行为对照：列表含非数值元素时不接管，仍按原生语义报错
    with pytest.raises(FormulaError):
        evaluate_formula("9007199254740993 in [9007199254740992.0, 'x']", {})
