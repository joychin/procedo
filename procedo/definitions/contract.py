"""input 契约三边界校验 + 变量写入口共用闸（保留标识符拒收）。

定义顶层 ``input``＝JSON Schema（2020-12）强制契约：发起实例、人工任务提交
output、节点输出映射，三处边界按 schema 校验，不合格**直接拒绝**（报错不入库，
业务失败不产生故障单）。None＝无契约，零约束（存量流程不受影响）。

保留标识符（``expr.catalog``：initiator/task/instance/now/prev_task/…）由引擎在
求值期注入，同名流程变量会遮蔽注入值（``expr.context`` 同名不覆盖）。因此
变量写入口**无论有无契约**一律先拒收保留词——外部改值、发起、任务提交
（同意/驳回）、消息载荷合并全部经本模块的两个函数，不得各自维护键集。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from procedo.errors import ProcedoError

__all__ = [
    "InputContractError",
    "assert_no_reserved_keys",
    "check_variable_write",
    "input_schema_of",
    "validate_input_contract",
]


class InputContractError(ProcedoError):
    """input 契约校验失败（边界拒收，业务失败——不产生故障单）。"""


def input_schema_of(instance: Any) -> dict[str, Any] | None:
    """实例钉住的 input 契约（快照原样字段，不做 pydantic 解析）。

    从 task_service._input_schema_of 迁入：complete 与 reject 两路共用。
    """
    import json as _json

    try:
        return (_json.loads(instance.definition_snapshot) or {}).get("input")
    except (ValueError, TypeError):
        return None


def assert_no_reserved_keys(keys: Iterable[str], *, boundary: str) -> None:
    """变量写入口共用的保留词闸：本次写入的键命中保留标识符即拒收。

    只查**本次写入**的键——既有变量集含保留词属历史数据，整包校验会让带
    历史键的实例连新变量都写不进。清单单源 ``expr.catalog.reserved_identifiers``。
    """
    from procedo.expr.catalog import reserved_identifiers

    reserved = reserved_identifiers() & set(keys)
    if reserved:
        raise InputContractError(f"保留标识符不可写入（边界={boundary}）：{sorted(reserved)}")


def validate_input_contract(
    schema: dict[str, Any] | None, data: dict[str, Any], *, boundary: str
) -> None:
    """按契约校验变量集；schema 为 None 直接通过。

    Args:
        schema: 定义顶层 input（JSON Schema 2020-12）。
        data: 待校验的实例变量全集（边界处合并后的状态）。
        boundary: 边界名（start / task_output / node_output），进错误消息定位。
    """
    if not schema:
        return
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(schema)  # 非法 schema 本身是定义错误
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        location = "/".join(str(part) for part in first.path) or "<root>"
        raise InputContractError(
            f"input 契约校验失败（边界={boundary}，位置={location}）：{first.message}"
        )


def check_variable_write(
    writes: Mapping[str, Any],
    merged: Mapping[str, Any],
    schema: dict[str, Any] | None,
    *,
    boundary: str,
) -> None:
    """变量写入口共用闸：保留词拒收（一律）→ input 契约校验合并后全集（有契约时）。

    Args:
        writes: 本次写入的键值（保留词只查这些键）。
        merged: 写入后的变量全集（契约校验对象）。
        schema: 定义顶层 input 契约；None＝无契约。
        boundary: 边界名，进错误消息定位。
    """
    assert_no_reserved_keys(writes, boundary=boundary)
    validate_input_contract(schema, dict(merged), boundary=boundary)
