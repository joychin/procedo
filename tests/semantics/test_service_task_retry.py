"""service_task 当场重试（2027-01-01，同步异步收口批 2）。

来源：方案 docs_research/同步异步实施方案-2026-12-31.md §3.1（拍板记录第 2 条「当场重试」；
第二轮复核核出的回滚缺口：``enter_with_error_handling`` 除 savepoint 外还手工复原命令级
缓冲，重试的每一次尝试都要做同款复原）。

钉死：第 1..N-1 次失败后成功；耗尽后分别走 fail / continue / route；重试不跨事务；
失败尝试不留痕（事件 / 变量 / 变量改前快照都不带进下一次，耗尽走 continue 时也不随
命令提交）；退避走真实时间、不推进 ``config.now()``；单次退避有上限；模拟试跑不重试；
未配 retry 零行为变化；``retry`` 形状由 pydantic 把关。

重试耗尽后的错误类型（2027-01-01 review P1，已实测复现）：handler 抛 ``NodeError`` 等引擎错误族时
``code`` / 类型不能丢——出错连线与 ``error_mappings`` 按 ``error.code`` 分流；修前重试路径一律包成裸
``EngineExecutionError``，码退化成类名 ``"NodeError"``、掉进兜底分支且实例照常完成。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from procedo.api import (
    EngineConfig,
    EngineExecutionError,
    FlowBuilder,
    InvalidDefinitionData,
    NodeError,
    ProcessEngine,
    create_registry,
    load_definition,
)
from procedo.definitions.definition import dump_definition
from procedo.engine.pipeline.errors import RouteError, error_code_of


class FakeClock:
    def __init__(self) -> None:
        self.value = datetime(2026, 1, 1, 9, 0, 0)

    def __call__(self) -> datetime:
        return self.value


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """截获退避等待（真实 sleep 会拖慢测试；这里只记时长）。"""
    import procedo.tasks.service_retry as retry_module

    recorded: list[float] = []
    monkeypatch.setattr(retry_module, "sleep", recorded.append)
    return recorded


def _flaky(fail_times: int, calls: list[dict[str, Any]]) -> Any:
    """前 fail_times 次失败的动作：每次都写变量、发事件、留下调用痕迹，然后才失败——
    失败尝试的这些痕迹必须全部随存档点回滚。"""

    def handler(ctx: Any, params: Any) -> None:
        n = len(calls) + 1
        calls.append(
            {
                "n": n,
                "nested": ctx.session.get_nested_transaction() is not None,
                "outer": id(ctx.session.get_transaction()),
            }
        )
        ctx.variables["attempt_no"] = n
        ctx.emit("attempted", {"n": n})
        if n <= fail_times:
            ctx.variables["dirty"] = n
            raise TimeoutError(f"抖动 #{n}")

    return handler


def _engine(fail_times: int, calls: list[dict[str, Any]], *, clock: FakeClock | None = None):
    engine = ProcessEngine(EngineConfig(now=clock)) if clock is not None else ProcessEngine()
    engine.register_handler("flaky", _flaky(fail_times, calls))
    return engine


def _deploy(
    engine: ProcessEngine,
    code: str,
    retry: dict[str, Any] | None,
    *,
    action: str = "flaky",
    **fields: Any,
) -> None:
    """approve(人工) → charge(动作) → ok；extra flows 由调用方另行搭建。"""
    engine.repository.deploy(
        FlowBuilder(code)
        .start()
        .user_task("approve", assignee="'u_a'")
        .service_task("charge", action=action, retry=retry, **fields)
        .end("ok")
        .connect("start", "approve")
        .connect("approve", "charge")
        .connect("charge", "ok")
        .build()
    )


def _approve(engine: ProcessEngine, iid: str) -> None:
    engine.task.complete(engine.task.list_tasks(instance_id=iid)[0].id, actor="u_a")


def _variables(engine: ProcessEngine, iid: str) -> dict:
    return engine.runtime.variables_of(iid)


def _events(engine: ProcessEngine, iid: str, name: str) -> list[dict]:
    return [e.payload for e in engine.history.events(iid, limit=None) if e.event_name == name]


def test_succeeds_after_transient_failures(sleeps: list[float]):
    """第 1..N-1 次失败后成功：流程照常跑完，退避逐次翻倍，失败尝试的痕迹一条不留。"""
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=2, calls=calls)
    try:
        _deploy(engine, "rt_ok", {"max_retries": 3, "backoff_seconds": 0.5})
        iid = engine.runtime.start_process("rt_ok", start_user="u0")
        _approve(engine, iid)
        assert engine.runtime.get_instance(iid).state == "completed"
        assert [c["n"] for c in calls] == [1, 2, 3]
        assert sleeps == [0.5, 1.0]
        assert _variables(engine, iid)["attempt_no"] == 3  # 成功那次写的
        assert "dirty" not in _variables(engine, iid)  # 失败尝试的写入已回滚
        assert [p["n"] for p in _events(engine, iid, "attempted")] == [3]  # 失败尝试的事件不投
        assert engine.runtime.variable_history(iid, name="dirty", limit=50) == []  # 血缘也无
    finally:
        engine.close()


def test_exhausted_on_error_fail_suspends_with_incident(sleeps: list[float]):
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=99, calls=calls)
    try:
        _deploy(engine, "rt_fail", {"max_retries": 2, "backoff_seconds": 0})
        iid = engine.runtime.start_process("rt_fail", start_user="u0")
        with pytest.raises(EngineExecutionError, match="已当场重试 2 次"):
            _approve(engine, iid)
        assert [c["n"] for c in calls] == [1, 2, 3]
        assert sleeps == [0.0, 0.0]
        assert engine.runtime.get_instance(iid).state == "suspended"
        incident = engine.runtime.list_incidents(iid)[0]
        assert incident["state"] == "open"
        assert "已当场重试 2 次" in incident["message"]  # 排障时区分抖动与硬故障
        assert _events(engine, iid, "attempted") == []
        assert "dirty" not in _variables(engine, iid)
    finally:
        engine.close()


def test_exhausted_on_error_continue_commits_nothing_from_failed_attempts(sleeps: list[float]):
    """耗尽走 continue：节点等于没做成——失败尝试写的变量 / 发的事件不得随命令提交。"""
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=99, calls=calls)
    try:
        _deploy(
            engine,
            "rt_cont",
            {"max_retries": 1, "backoff_seconds": 0},
            on_error="continue",
            error_mappings={"failed": "error.code"},
        )
        iid = engine.runtime.start_process("rt_cont", start_user="u0")
        _approve(engine, iid)
        assert engine.runtime.get_instance(iid).state == "completed"
        assert len(calls) == 2
        variables = _variables(engine, iid)
        assert variables["failed"] == "TimeoutError"
        assert "dirty" not in variables and "attempt_no" not in variables
        assert _events(engine, iid, "attempted") == []
        assert _events(engine, iid, "node_error_handled")
    finally:
        engine.close()


def test_exhausted_on_error_route_takes_error_flow(sleeps: list[float]):
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=99, calls=calls)
    try:
        engine.repository.deploy(
            FlowBuilder("rt_route")
            .start()
            .service_task("charge", action="flaky", on_error="route", retry={"max_retries": 1})
            .end("ok")
            .user_task("give_up", assignee="'u_ops'")
            .end("gave_up")
            .connect("start", "charge")
            .connect("charge", "ok")
            .flow("charge", "give_up", on_error=True, condition="error.code == 'TimeoutError'")
            .connect("give_up", "gave_up")
            .build()
        )
        iid = engine.runtime.start_process("rt_route", start_user="u0")
        assert len(calls) == 2
        assert [t.activity_code for t in engine.task.list_tasks(instance_id=iid)] == ["give_up"]
    finally:
        engine.close()


def test_retries_stay_in_same_transaction(sleeps: list[float]):
    """重试不跨事务：全部尝试在同一外层事务内，各自包一层嵌套存档点。"""
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=2, calls=calls)
    try:
        _deploy(engine, "rt_tx", {"max_retries": 3, "backoff_seconds": 0})
        iid = engine.runtime.start_process("rt_tx", start_user="u0")
        _approve(engine, iid)
        assert len({c["outer"] for c in calls}) == 1
        assert all(c["nested"] for c in calls)
    finally:
        engine.close()


def test_backoff_does_not_advance_engine_clock(sleeps: list[float]):
    """退避走真实时间，不推进 config.now()——否则冻结钟下时限语义被污染。"""
    calls: list[dict[str, Any]] = []
    clock = FakeClock()
    engine = _engine(fail_times=1, calls=calls, clock=clock)
    try:
        _deploy(engine, "rt_clock", {"max_retries": 2, "backoff_seconds": 30})
        iid = engine.runtime.start_process("rt_clock", start_user="u0")
        before = clock.value
        _approve(engine, iid)
        assert sleeps == [30.0]
        assert clock.value == before
    finally:
        engine.close()


def test_backoff_caps_single_wait(sleeps: list[float]):
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=99, calls=calls)
    try:
        _deploy(engine, "rt_cap", {"max_retries": 3, "backoff_seconds": 50})
        iid = engine.runtime.start_process("rt_cap", start_user="u0")
        with pytest.raises(EngineExecutionError):
            _approve(engine, iid)
        assert sleeps == [50.0, 60.0, 60.0]  # 翻倍但单次上限 60 秒
    finally:
        engine.close()


def test_simulation_never_retries(sleeps: list[float]):
    """模拟试跑恒 stub：动作不执行、更不重试。"""
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=0, calls=calls)
    try:
        spec = dump_definition(
            FlowBuilder("rt_sim")
            .start()
            .service_task("charge", action="flaky", retry={"max_retries": 3})
            .end()
            .connect("start", "charge")
            .connect("charge", "end")
            .build(create_registry())
        )
        engine.runtime.simulate("rt_sim", spec=spec, start_user="sim")
        assert calls == [] and sleeps == []
    finally:
        engine.close()


@pytest.mark.parametrize("retry", [None, {"max_retries": 0, "backoff_seconds": 1}])
def test_without_retry_single_attempt(retry: dict[str, Any] | None, sleeps: list[float]):
    """未配 retry / max_retries=0：行为与修前一致——失败一次即按 on_error 处置，不等待。"""
    calls: list[dict[str, Any]] = []
    engine = _engine(fail_times=99, calls=calls)
    code = "rt_once" if retry is None else "rt_zero"
    try:
        _deploy(engine, code, retry)
        iid = engine.runtime.start_process(code, start_user="u0")
        with pytest.raises(EngineExecutionError, match="执行失败") as excinfo:
            _approve(engine, iid)
        assert "已当场重试" not in str(excinfo.value)
        assert len(calls) == 1 and sleeps == []
    finally:
        engine.close()


# —— 重试耗尽后引擎错误族的类型 / 错误码必须原样保留（review P1）——


def _raising(error: Exception, calls: list[int]) -> Any:
    def handler(ctx: Any, params: Any) -> None:
        calls.append(1)
        raise error

    return handler


def test_exhausted_node_error_keeps_code_for_error_route(sleeps: list[float]):
    """出错连线按 ``error.code`` 分流：重试耗尽后 ``NodeError`` 仍是 ``NodeError``、码不变。
    修前码退化成 ``"NodeError"``——条件不命中、走普通出边、实例照常 completed。"""
    calls: list[int] = []
    engine = ProcessEngine()
    engine.register_handler("coded", _raising(NodeError("STOCK_SHORT", "库存不足"), calls))
    try:
        engine.repository.deploy(
            FlowBuilder("rt_code")
            .start()
            .service_task(
                "charge",
                action="coded",
                on_error="route",
                retry={"max_retries": 1, "backoff_seconds": 0},
            )
            .end("ok")
            .user_task("restock", assignee="'u_ops'")
            .end("restocked")
            .connect("start", "charge")
            .connect("charge", "ok")
            .flow("charge", "restock", on_error=True, condition="error.code == 'STOCK_SHORT'")
            .connect("restock", "restocked")
            .build()
        )
        iid = engine.runtime.start_process("rt_code", start_user="u0")
        assert len(calls) == 2 and sleeps == [0.0]  # 带码的错误照样重试（抖动也可以带码）
        assert [t.activity_code for t in engine.task.list_tasks(instance_id=iid)] == ["restock"]
        handled = _events(engine, iid, "node_error_handled")
        assert [e["code"] for e in handled] == ["STOCK_SHORT"]
        assert "已当场重试 1 次" in handled[0]["message"]
        assert "库存不足" in handled[0]["message"]  # 原消息只追加、不改写
    finally:
        engine.close()


def test_exhausted_node_error_keeps_code_for_error_mappings(sleeps: list[float]):
    """``on_error=continue`` + ``error_mappings``：写进变量的错误码仍是 ``NodeError`` 的 code。"""
    calls: list[int] = []
    engine = ProcessEngine()
    engine.register_handler("coded", _raising(NodeError("STOCK_SHORT", "库存不足"), calls))
    try:
        _deploy(
            engine,
            "rt_map",
            {"max_retries": 1, "backoff_seconds": 0},
            action="coded",
            on_error="continue",
            error_mappings={"failed": "error.code"},
        )
        iid = engine.runtime.start_process("rt_map", start_user="u0")
        _approve(engine, iid)
        assert _variables(engine, iid)["failed"] == "STOCK_SHORT"
    finally:
        engine.close()


def test_exhausted_engine_error_raised_with_type_and_count(sleeps: list[float]):
    """``on_error=fail``：抛给调用方的仍是原类型（``isinstance`` / ``.code`` 可用），
    消息尾部带重试次数；故障单消息同。其它引擎错误子类（如 ``RouteError``）同理。"""
    calls: list[int] = []
    engine = ProcessEngine()
    engine.register_handler("coded", _raising(NodeError("STOCK_SHORT", "库存不足"), calls))
    engine.register_handler("lost", _raising(RouteError("无默认边"), []))
    try:
        _deploy(engine, "rt_node", {"max_retries": 2, "backoff_seconds": 0}, action="coded")
        iid = engine.runtime.start_process("rt_node", start_user="u0")
        with pytest.raises(NodeError) as excinfo:
            _approve(engine, iid)
        assert excinfo.value.code == "STOCK_SHORT" and error_code_of(excinfo.value) == "STOCK_SHORT"
        assert str(excinfo.value) == "STOCK_SHORT: 库存不足（已当场重试 2 次）"
        assert "已当场重试 2 次" in engine.runtime.list_incidents(iid)[0]["message"]

        _deploy(engine, "rt_route_err", {"max_retries": 1, "backoff_seconds": 0}, action="lost")
        iid = engine.runtime.start_process("rt_route_err", start_user="u0")
        with pytest.raises(RouteError) as excinfo:
            _approve(engine, iid)
        assert error_code_of(excinfo.value) == "RouteError"
    finally:
        engine.close()


def test_retry_policy_shape_is_validated():
    """``retry`` 形状由 pydantic 把关：max_retries 不为负、backoff_seconds 不为负、
    未知子字段拒绝（RetryPolicy extra=forbid）——写错在装载期报，不静默失效。"""
    base = dump_definition(
        FlowBuilder("rt_shape")
        .start()
        .service_task("charge", action="x")
        .end()
        .connect("start", "charge")
        .connect("charge", "end")
        .build(create_registry())
    )
    for bad in ({"max_retries": -1}, {"attempt": 3}, {"backoff_seconds": -0.5}):
        spec = {**base, "nodes": [dict(n) for n in base["nodes"]]}
        spec["nodes"][1]["retry"] = bad
        with pytest.raises(InvalidDefinitionData, match="retry"):
            load_definition(spec, create_registry())
    ok = {**base, "nodes": [dict(n) for n in base["nodes"]]}
    ok["nodes"][1]["retry"] = {"max_retries": 2, "backoff_seconds": 0.5}
    assert load_definition(ok, create_registry()).node("charge").retry.max_retries == 2  # type: ignore[union-attr]
