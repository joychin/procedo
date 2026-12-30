"""动作标签与入参规格（引擎面知识：动作词表 + 引擎必填 vs 宿主策略）。

守卫：``set(ACTION_SPECS) == KNOWN_TASK_ACTIONS``——动作表新增动作而无标签 /
入参规格即红灯（tests/test_hostkit.py）。
"""

from __future__ import annotations

from collections.abc import Iterable

from procedo.api import KNOWN_TASK_ACTIONS, ProcedoError
from procedo.contrib.hostkit.models import ActionSpec

__all__ = ["ACTION_SPECS", "describe_actions", "validate_hidden"]

# requires＝引擎必填的 step 键（缺了 dispatch_task_action 会拒）；
# policy＝宿主策略必填（引擎本身不要求，如驳回理由＝SKILL 契约 4）。
ACTION_SPECS: dict[str, ActionSpec] = {
    "complete": ActionSpec(action="complete", label="同意", group="work"),
    "reject": ActionSpec(action="reject", label="驳回", group="work", policy=["comment"]),
    "complete_assist": ActionSpec(action="complete_assist", label="交还协办意见", group="work"),
    "complete_consult": ActionSpec(action="complete_consult", label="交回咨询意见", group="work"),
    "transfer": ActionSpec(action="transfer", label="转办", group="dispatch", requires=["to"]),
    "assist": ActionSpec(action="assist", label="协办", group="dispatch", requires=["users"]),
    "consult": ActionSpec(action="consult", label="咨询", group="dispatch", requires=["users"]),
    "add_countersigner": ActionSpec(
        action="add_countersigner", label="加签", group="dispatch", requires=["users"]
    ),
    "claim": ActionSpec(action="claim", label="认领", group="dispatch"),
    "unclaim": ActionSpec(action="unclaim", label="放弃认领", group="dispatch"),
}


def validate_hidden(hidden: Iterable[str]) -> frozenset[str]:
    """隐藏清单必须是动作词表的子集——「我漏实现了」不许伪装成「我隐藏了」。"""
    unknown = sorted(set(hidden) - set(KNOWN_TASK_ACTIONS))
    if unknown:
        raise ProcedoError(
            f"hidden_actions 含未知动作：{unknown}（可选 {sorted(KNOWN_TASK_ACTIONS)}）"
        )
    return frozenset(hidden)


def describe_actions(available: Iterable[str], *, hidden: Iterable[str] = ()) -> list[ActionSpec]:
    """引擎 ``available_actions`` → 带中文标签与入参规格的视图（减去 hidden）。

    空集如实为空（实例冻结态 / 咨询持有中，引擎给的就是空集）。未知动作直接报错
    ——ACTION_SPECS 与动作词表由守卫测试锁死，此处报错只为暴露宿主自造动作。
    """
    hidden_set = validate_hidden(hidden)
    specs: list[ActionSpec] = []
    for action in available:
        spec = ACTION_SPECS.get(action)
        if spec is None:
            raise ProcedoError(f"未知动作：{action}（ACTION_SPECS 与动作词表漂移）")
        if action not in hidden_set:
            specs.append(spec)
    return specs
