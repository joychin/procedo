"""NodeBehavior 契约可执行守卫（来源：behavior.py 契约评审整改批次 S0）。

钉死机制：防止「docstring 被类属性挤掉变成 None」「标志位散落且无类型注解」
「钩子可变状态借实例属性传递」再次以静默方式回归。
"""

from __future__ import annotations

import pytest

from procedo.definitions.node import FlowNode
from procedo.runtime.behavior import InMemoryNodeContext, NodeBehavior, WithdrawReason
from procedo.runtime.registry import create_registry
from procedo.tasks.behaviors import register_builtin_behaviors

FLAGS = ("owns_pending_tasks", "performs_external_work", "replay_safe", "advances_on_message")


def test_node_behavior_docstring_is_real_docstring() -> None:
    assert NodeBehavior.__doc__ is not None
    assert "无状态实例" in NodeBehavior.__doc__
    assert "幂等" in NodeBehavior.__doc__
    assert "ctx.variables" in NodeBehavior.__doc__


def test_builtin_behaviors_have_docstring_and_bool_flags() -> None:
    registry = create_registry()
    register_builtin_behaviors(registry)
    for kind in registry.kinds():
        behavior_cls = registry.behavior_cls(kind)
        assert behavior_cls is not None, kind
        assert behavior_cls.__doc__ and behavior_cls.__doc__.strip(), kind
        for flag in FLAGS:
            assert type(getattr(behavior_cls, flag)) is bool, (kind, flag)


@pytest.mark.parametrize("times", [2, 5])
def test_base_try_complete_is_pure_and_idempotent(times: int) -> None:
    ctx = InMemoryNodeContext(FlowNode(code="s", kind="start"))
    node_ctx_vars = dict(ctx.variables)
    results = [NodeBehavior(ctx.node).try_complete(ctx) for _ in range(times)]
    assert results == [True] * times
    assert ctx.variables == node_ctx_vars
    assert ctx.events == [] and ctx.logs == []


def test_withdraw_reason_values_are_stable_strings() -> None:
    assert WithdrawReason.SOURCE_WITHDRAWN == "source_withdrawn"
    assert WithdrawReason.UPSTREAM_WITHDRAWN == "upstream_withdrawn"
    assert isinstance(WithdrawReason.SOURCE_WITHDRAWN, str)
