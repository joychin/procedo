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


def test_context_variables_cannot_be_rebound() -> None:
    import pytest as _pytest

    ctx = InMemoryNodeContext(FlowNode(code="s", kind="start"), {"a": 1})
    with _pytest.raises(AttributeError):
        ctx.variables = {"b": 2}  # type: ignore[misc]
    ctx.variables["a"] = 3  # 原地写合法
    assert ctx.variables == {"a": 3}


def test_memory_context_runtime_capabilities_raise_clearly() -> None:
    import pytest as _pytest

    ctx = InMemoryNodeContext(FlowNode(code="s", kind="start"))
    with _pytest.raises(RuntimeError, match="session"):
        _ = ctx.session
    with _pytest.raises(RuntimeError, match="instance"):
        _ = ctx.instance
    with _pytest.raises(NotImplementedError):
        _ = ctx.kernel
    with _pytest.raises(NotImplementedError):
        ctx.open_tasks()
    with _pytest.raises(NotImplementedError):
        ctx.token_updated()
    with _pytest.raises(NotImplementedError):
        ctx.complete_instance()
    with _pytest.raises(NotImplementedError):
        ctx.create_task(assignee="u1")


def test_builtin_spec_cls_pairing_matches_registry() -> None:
    registry = create_registry()
    register_builtin_behaviors(registry)
    for kind in registry.kinds():
        behavior_cls = registry.behavior_cls(kind)
        assert behavior_cls is not None
        assert behavior_cls.spec_cls is registry.spec_cls(kind), kind


def test_spec_mismatch_rejected_at_init_and_register() -> None:
    from procedo.definitions.builtin import StartSpec, UserTaskSpec
    from procedo.tasks.behaviors import UserTaskBehavior

    UserTaskBehavior(UserTaskSpec(code="u"))
    with pytest.raises(TypeError, match="UserTaskSpec"):
        UserTaskBehavior(StartSpec(code="s"))

    registry = create_registry()
    with pytest.raises(ValueError, match="不配对"):
        registry.register("bad_pair", StartSpec, UserTaskBehavior)
    assert "bad_pair" not in registry


def test_third_party_behavior_without_spec_cls_stays_compatible() -> None:
    class CustomSpec(FlowNode):
        kind: str = "custom_pair_test"

    class CustomBehavior(NodeBehavior):
        pass

    registry = create_registry()
    registry.register("custom_pair_test", CustomSpec, CustomBehavior)
    spec = registry.spec_cls("custom_pair_test")(code="c1")
    assert isinstance(registry.behavior_cls("custom_pair_test")(spec).spec, CustomSpec)


def test_spec_cls_mismatch_raises_even_under_optimized_mode() -> None:
    """2026-12-31 review P3 修复：spec_cls 配对校验用显式 raise，不依赖 assert。

    ``python -O`` 会剥掉 assert——直接实例化行为（绕过注册表校验）时配对错误
    必须仍以 ``TypeError`` 响亮失败，而不是静默带病运行。
    """
    from procedo.definitions.definition import FlowNode
    from procedo.runtime.behavior import NodeBehavior

    class _OtherSpec(FlowNode):
        pass

    class _StrictBehavior(NodeBehavior):
        spec_cls = _OtherSpec

    spec = FlowNode(code="mismatch", name="m", kind="user_task")
    try:
        _StrictBehavior(spec)
    except TypeError as exc:
        assert "_StrictBehavior 要求 spec 为 _OtherSpec" in str(exc)
        assert "实际为 FlowNode" in str(exc)
    else:
        raise AssertionError("spec_cls 不配对的直接实例化必须抛 TypeError")
