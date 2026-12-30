"""出错处理与赋值节点的校验（validator 编排件的规则组五）。

出错连线（``trigger=error``）与节点 ``on_error`` 是一对契约，任何半边声明都是
静默失效的图纸缺陷——本组规则全部设计期 ERROR（``flow.error.unconditional_first``
是顺序提示，WARNING）：

- ``on_error.kind_unsupported``：出错处理只属于会调用外部代码的节点
  （service_task / call_activity）；其它节点的失败是图纸/配置缺陷（取人解析不出、
  公式写错），兜底分支救不了，声明了也不生效；
- ``on_error.route_without_flow`` / ``on_error.continue_with_error_flow``：
  ``route`` 必须有出错连线；``continue``/``fail`` 配了出错连线则永远走不到；
- ``on_error.mappings_without_handling``：``on_error=fail`` 时节点出错即挂起，
  ``error_mappings`` 永远不执行；
- ``flow.error.is_default``：出错连线为条件优先路由，无「默认」语义；
- ``flow.error.only_exit``：出错连线不能是节点的唯一出边——正常完成时无路可走；
- ``flow.error.unconditional_first``（WARNING）：无条件出错连线排在条件边之前（位置
  不影响运行优先级，仅提醒确认其确为兜底边而非写错顺序）。

赋值节点：``assign.mappings_empty``（WARNING）——不写任何变量的赋值节点是漏配。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from procedo.definitions.builtin import (
    KIND_ASSIGN,
    KIND_CALL_ACTIVITY,
    KIND_SERVICE_TASK,
)

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition

__all__ = ["ERROR_HANDLING_KINDS", "check_error_handling"]

IssueFn = Callable[..., None]

# 会调用外部代码的节点——出错处理只属于它们
ERROR_HANDLING_KINDS = frozenset({KIND_SERVICE_TASK, KIND_CALL_ACTIVITY})


def check_error_handling(
    definition: ProcessDefinition,
    error: IssueFn,
    warning: IssueFn,
) -> None:
    """on_error × 出错连线的配对校验 + 赋值节点空映射提示。"""
    for node in definition.nodes:
        if node.kind == KIND_ASSIGN and not (getattr(node, "mappings", None) or {}):
            warning(
                "assign.mappings_empty", "赋值节点未配置任何赋值（mappings 为空）", node=node.code
            )
        on_error = getattr(node, "on_error", None) or "fail"
        error_flows = [f for f in definition.outgoing(node.code) if f.is_error()]
        if node.kind not in ERROR_HANDLING_KINDS:
            if on_error != "fail" or getattr(node, "error_mappings", None) or error_flows:
                error(
                    "on_error.kind_unsupported",
                    f"节点 {node.code}（{node.kind}）声明了 on_error/error_mappings/出错连线："
                    "出错处理只属于会调用外部代码的节点（service_task / call_activity）——"
                    "其它节点的失败是图纸或配置缺陷，兜底分支救不了；请移除",
                    node=node.code,
                )
            continue
        mappings = getattr(node, "error_mappings", None) or {}
        if on_error == "route" and not error_flows:
            error(
                "on_error.route_without_flow",
                f"节点 {node.code} 声明 on_error=route 但没有出错连线"
                "（连线须标 trigger=error）；没有可走的出错分支等于没声明",
                node=node.code,
            )
        if on_error != "route" and error_flows:
            error(
                "on_error.continue_with_error_flow",
                f"节点 {node.code} 有出错连线但 on_error={on_error}：出错连线只在 "
                "on_error=route 时参与路由——请改 on_error 或删除出错连线",
                node=node.code,
            )
        if mappings and on_error == "fail":
            error(
                "on_error.mappings_without_handling",
                f"节点 {node.code} 声明了 error_mappings 但 on_error=fail："
                "节点出错即挂起，映射永远不执行——请声明 continue/route 或删除映射",
                node=node.code,
            )
        for flow in error_flows:
            if flow.is_default:
                error(
                    "flow.error.is_default",
                    "出错连线不能同时是默认边（条件出错边优先按声明顺序匹配，全未命中才走无条件兜底边）",
                    node=node.code,
                    flow=flow.flow_code(),
                )
        if error_flows and len(error_flows) == len(definition.outgoing(node.code)):
            error(
                "flow.error.only_exit",
                f"节点 {node.code} 的出边全是出错连线：节点正常完成时无路可走——至少留一条普通出边",
                node=node.code,
            )
        first_plain = next(
            (index for index, flow in enumerate(error_flows) if flow.condition is None), None
        )
        if first_plain is not None and first_plain < len(error_flows) - 1:
            warning(
                "flow.error.unconditional_first",
                "无条件出错连线仅作兜底：条件出错边命中时即使本边排在前面也不会触发（与声明位置无关）；若非兜底意图请补充条件",
                node=node.code,
                flow=error_flows[first_plain].flow_code(),
            )
