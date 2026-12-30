"""出错连线优先级文案与运行行为一致性（batch-review-2026-12-31 F-P2-07，拍板选项 A）。

拍板：保持运行行为「条件出错边按声明顺序先匹配（命中即走），全部未命中才走无条件
兜底边（与无条件边声明位置无关）」，与 branch first_match 一致；修正 validator
WARNING 与 docstring 反说的文案，运行行为不改。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine, create_registry, validate_definition


def _build(cond: str | None, code: str) -> object:
    b = (
        FlowBuilder(code)
        .start()
        .service_task("task", action="kaboom", on_error="route")
        .end("e1")
        .end("e2")
        .end("e3")
        .connect("start", "task")
        .connect("task", "e3")
    )
    b = b.flow("task", "e1", on_error=True)
    if cond is not None:
        b = b.flow("task", "e2", on_error=True, condition=cond)
    return b.build()


def test_unconditional_first_warning_matches_conditional_priority_semantics() -> None:
    issues = validate_definition(_build("true", "err_prio_warn"), create_registry())
    target = [i for i in issues if i.rule == "flow.error.unconditional_first"]
    assert len(target) == 1
    assert target[0].level.value == "warning"
    msg = target[0].message
    assert "永远走不到" not in msg
    assert "条件" in msg and "兜底" in msg and ("位置" in msg or "排" in msg)


def test_runtime_matches_conditional_first_then_unconditional_fallback() -> None:
    # 条件为真：即使无条件兜底边写第 1 位，也走第 2 位的条件边 e2
    engine = ProcessEngine()
    engine.register_handler("kaboom", lambda ctx, params: (_ for _ in ()).throw(RuntimeError("x")))
    engine.repository.deploy(_build("true", "err_prio_true"))  # type: ignore[arg-type]
    iid = engine.runtime.start_process("err_prio_true", start_user="u1")
    assert [t.activity_code for t in engine.history.tokens(iid)][-1] == "e2"

    # 条件为假：才落到无条件兜底边 e1
    engine2 = ProcessEngine()
    engine2.register_handler("kaboom", lambda ctx, params: (_ for _ in ()).throw(RuntimeError("x")))
    engine2.repository.deploy(_build("false", "err_prio_false"))  # type: ignore[arg-type]
    iid2 = engine2.runtime.start_process("err_prio_false", start_user="u1")
    assert [t.activity_code for t in engine2.history.tokens(iid2)][-1] == "e1"
