"""命令原子性：命令内嵌套引擎调用不得提前提交外层（全仓 review 2026-12-28 P0-2）。

内存库（默认引擎）所有会话共享一条 StaticPool 连接。修前命令内任何
`engine.execute(...)`（模拟查桩的根实例上溯、宿主 handler 内调公开读 API）
都会另开会话；关闭时 COMMIT/ROLLBACK 作用在共享连接上，把外层已 flush
未提交的行提前落库——外层随后失败也回滚不掉，留下半提交实例。
"""

from __future__ import annotations

import pytest

from procedo.api import FlowBuilder, ProcessEngine
from procedo.errors import ProcedoError


def test_simulate_failure_leaves_no_instance() -> None:
    engine = ProcessEngine()
    spec = (
        FlowBuilder("simfail")
        .start()
        .service_task("s")
        .user_task("a", assignee="no_such_function()")
        .end()
        .connect("start", "s")
        .connect("s", "a")
        .connect("a", "end")
        .build()
    )
    engine.repository.deploy(spec)
    with pytest.raises(ProcedoError):
        engine.runtime.simulate("simfail")
    assert engine.history.instances(include_simulated=True) == []
    engine.close()


def test_host_handler_reading_inside_command_keeps_atomicity() -> None:
    engine = ProcessEngine()

    def peek_then_fail(ctx, params):  # type: ignore[no-untyped-def]
        engine.history.events(ctx.instance.id)  # 命令内嵌套公开读 API
        raise RuntimeError("boom")

    engine.register_handler("peek_then_fail", peek_then_fail)
    spec = (
        FlowBuilder("atomic_fail")
        .start()
        .service_task("s", action="peek_then_fail")
        .end()
        .connect("start", "s")
        .connect("s", "end")
        .build()
    )
    engine.repository.deploy(spec)
    with pytest.raises(ProcedoError):
        engine.runtime.start_process("atomic_fail", start_user="u")
    assert engine.history.instances(include_simulated=True) == []
    engine.close()


def test_host_handler_reading_inside_command_works() -> None:
    """对照：命令内嵌套读在成功路径照常返回（不另开会话、不抛错）。"""

    engine = ProcessEngine()
    seen: list[int] = []

    def peek(ctx, params):  # type: ignore[no-untyped-def]
        # 事件在命令末尾统一 flush，命令内读到 0 是正常时序；关键是读不炸
        seen.append(len(engine.history.events(ctx.instance.id)))

    engine.register_handler("peek", peek)
    spec = (
        FlowBuilder("atomic_ok")
        .start()
        .service_task("s", action="peek")
        .end()
        .connect("start", "s")
        .connect("s", "end")
        .build()
    )
    engine.repository.deploy(spec)
    instance_id = engine.runtime.start_process("atomic_ok", start_user="u")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert seen == [0]
    assert engine.history.events(instance_id)  # 命令结束后事件已落库
    engine.close()
