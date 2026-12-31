"""流程响应契约校验（validator 编排件的规则组四）。

- ``response.*``：``response.mappings`` 的表达式合法性/引用检查走全位点单轨
  （iter_expression_positions kind=response——空公式/过长/语法错/未声明变量/
  未注册函数/保留词位点，规则名 ``response.*``）；``response.data_schema`` 本身
  必须是合法 JSON Schema（运行期用它校验输出，坏 schema 是图纸缺陷）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition

__all__ = ["check_response_contract"]

IssueFn = Callable[..., None]


def check_response_contract(
    definition: ProcessDefinition,
    error: IssueFn,
    warning: IssueFn,
) -> None:
    """响应契约（mappings 表达式位由 conditions/references 规则组覆盖）。"""
    response = definition.response
    if response is None or response.data_schema is None:
        return
    try:
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(response.data_schema)
    except Exception as exc:  # SchemaError（含非 dict 形状）
        error("response.schema.invalid", f"response.data_schema 不是合法 JSON Schema：{exc}")
