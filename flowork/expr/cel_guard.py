"""CEL 公式的运算链计数护栏（自 cel.py 拆出守 300 行红线）。

lark 把运算符揉进规则形状，数不了节点——按源码串数二元运算符近似链长。
口径（第三十二轮修正）：比较符与三元 ? : 计入（同样加深语法树）；一元正负号
不计（修前每个 -1 都算一次，几百个元素的负字面量列表会误触链上限）。
"""

from __future__ import annotations

__all__ = ["binary_op_count"]

_TWO_CHAR_OPS = ("&&", "||", "==", "!=", ">=", "<=")
_ONE_CHAR_OPS = "+-*/%<>?:"


def binary_op_count(formula: str) -> int:
    """数字符串里的二元运算符（跳过字符串字面量；lark 把运算符揉进规则形状，不可数节点）。

    口径（第三十二轮修正）：比较符与三元 ``? :`` 计入（同样加深语法树——
    修前 200 个比较的 ``a > 1 && a > 2 && ...`` 链只数出 &&）；一元正负号
    不计（修前每个 ``-1`` 都算一次，几百个元素的字面量列表会误触链上限）。
    """
    count = 0
    quote: str | None = None
    prev = ""  # 上一个非空白字符（串首为空；字符串结束记作 x）
    i = 0
    while i < len(formula):
        ch = formula[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
                prev = "x"
            i += 1
            continue
        if ch in "\"'":
            quote = ch
            i += 1
            continue
        pair = formula[i : i + 2]
        if pair in _TWO_CHAR_OPS:
            count += 1
            prev = "="
            i += 2
            continue
        if ch in "+-" and (prev == "" or prev in "(,?:=<>!+-*/%&|["):
            prev = ch  # 一元正负号：不计
            i += 1
            continue
        if ch in _ONE_CHAR_OPS:
            count += 1
        if not ch.isspace():
            prev = ch
        i += 1
    return count
