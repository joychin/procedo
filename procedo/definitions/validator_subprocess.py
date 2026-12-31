"""子流程节点的组合校验（validator 编排件的规则组）。

``call_activity`` 采用 BPM 引擎 reusable sub-process 的两属性模型：``wait_for_completion``
（父令牌等不等子结算）× ``independent``（父被终止 / 取消 / 撤回时子是否一并取消）。
两属性各自独立，组合却互相约束——全部设计期 ERROR（拦发布）：

- ``call_activity.detached_bound``：不等 + 绑树非法（四组合里唯一的非法组合，与 BPM 引擎
  一致）。不只是对齐行业：父令牌发起子实例后立即完成，父实例很快走完，
  ``instance_completed`` 收尾 / 终止级联会把刚发起（多实例时甚至尚未激活）的子实例
  一并砍掉——「不等」在这套引擎里只有配「独立」才自洽；
- ``call_activity.output_without_wait``：不等却没有结果回传，写了输出映射等于静默丢弃；
- ``call_activity.mi_completion_without_wait``：父不等时多实例的提前收工阈值无意义；
- ``call_activity.mi_completion_with_independent``：提前收工会砍掉用户显式要求独立的
  子实例，两条语义在运行期没有「都对」的解释（比 BPM 引擎 严——它没有代码级组合校验）；
- ``call_activity.legacy_is_synchronous``：旧键 ``is_synchronous`` 显式拒绝（true /
  false 一律）。它从未被引擎消费，``FlowNode`` 又是 ``extra="allow"``——只删字段会让
  它变成新的被静默吞掉的假开关。检测必须看 ``model_extra``（``getattr`` 对 false
  落袋的值会漏报）。``node.field.unknown`` 的 WARNING 会同时报——接受双报，可见优于静默。

多实例 + 不等（``completion=all``）按 BPM 引擎 保留：发起即走的展开，父立即继续。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from procedo.definitions.builtin import KIND_CALL_ACTIVITY
from procedo.definitions.validator_positions import mi_config

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition

__all__ = [
    "LEGACY_SUBPROCESS_KEY",
    "LEGACY_SUBPROCESS_RULE",
    "check_call_activity",
    "has_legacy_subprocess_key",
    "legacy_subprocess_message",
]

IssueFn = Callable[..., None]

# 已删除的子流程字段（从未被引擎消费）：写了即拒绝
LEGACY_SUBPROCESS_KEY = "is_synchronous"
LEGACY_SUBPROCESS_RULE = "call_activity.legacy_is_synchronous"


def has_legacy_subprocess_key(node: Any) -> bool:
    """节点扩展袋里是否带旧键（``model_extra`` 是 ``extra="allow"`` 的落点）。"""
    return LEGACY_SUBPROCESS_KEY in (getattr(node, "model_extra", None) or {})


def legacy_subprocess_message(node_code: str) -> str:
    """旧键拒绝的说明（设计期与部署期双保险共用同一段话）。"""
    return (
        f"子流程节点 {node_code} 写了已删除的字段 {LEGACY_SUBPROCESS_KEY}——它从未被"
        "引擎消费（运行期恒等待子实例结算），已由 wait_for_completion / independent "
        "取代；请删掉该键（true 与 false 一律拒绝，防止它变成被静默吞掉的假开关）"
    )


def _flag(node: Any, name: str, default: bool) -> bool:
    """布尔属性读取：基类袋形态（FlowBuilder 不带 registry 构建）落 model_extra，
    装载后的 Spec 形态是声明字段——两处都看。"""
    extra = getattr(node, "model_extra", None) or {}
    if name in extra:
        return bool(extra[name])
    return bool(getattr(node, name, default))


def check_call_activity(
    definition: ProcessDefinition,
    error: IssueFn,
    warning: IssueFn,
) -> None:
    """call_activity 两属性的组合校验 + 旧键拒绝（规则见模块 docstring）。"""
    for node in definition.nodes:
        if node.kind != KIND_CALL_ACTIVITY:
            continue
        if has_legacy_subprocess_key(node):
            error(
                LEGACY_SUBPROCESS_RULE,
                legacy_subprocess_message(node.code),
                node=node.code,
            )
        wait = _flag(node, "wait_for_completion", True)
        independent = _flag(node, "independent", False)
        mi = mi_config(node)
        early_finish = mi is not None and mi.completion != "all"
        if not wait and not independent:
            error(
                "call_activity.detached_bound",
                f"子流程节点 {node.code} 同时设置 wait_for_completion=false 与 independent=false："
                "父不等子结算、却又要父终止时砍子——父会很快走完并把刚发起的子实例一并取消"
                "（不等 + 绑树非法）。要「发起即走」请设 independent=true；"
                "要「父死子死」请保留 wait_for_completion=true",
                node=node.code,
            )
        if not wait and (getattr(node, "output_mappings", None) or {}):
            error(
                "call_activity.output_without_wait",
                f"子流程节点 {node.code} 设了 wait_for_completion=false（不等子流程办完）却配了 "
                "output_mappings——不等就没有结果回传，输出映射会被静默丢弃；"
                "要接回结果请保留 wait_for_completion=true",
                node=node.code,
            )
        if not wait and early_finish:
            error(
                "call_activity.mi_completion_without_wait",
                f"子流程节点 {node.code} 设了 wait_for_completion=false 却配了多实例提前收工公式"
                "（multi_instance.completion）——父不等时阈值无意义；"
                "要按阈值提前收工请保留 wait_for_completion=true",
                node=node.code,
            )
        if independent and early_finish:
            error(
                "call_activity.mi_completion_with_independent",
                f"子流程节点 {node.code} 同时设置 independent=true 与多实例提前收工公式"
                "（multi_instance.completion）——提前收工会终止剩余子实例，与「子实例独立存活」"
                "矛盾；想「少数服从多数、剩下的不管」请用 independent=false",
                node=node.code,
            )
