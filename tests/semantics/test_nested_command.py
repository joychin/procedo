"""命令内再调用引擎（2026-12-28 修复后复查 R1–R4）。

规则：命令内（handler、声明式钩子）调任何引擎入口都复用当前命令的会话；
嵌套的写命令是一个独立的原子单元——失败只回滚它自己，涉及实例挂起+故障单，
外层可以捕获异常后继续。四种坏形态各有回归：

- R4 三个自开会话的只读 API（variables_of / waiting / list_messages）：
  修前内存库把外层命令搞挂、文件库对在途实例报「实例不存在」。
- R1 嵌套写命令失败且外层吞错：修前票被记成同意、待办消失、无故障单。
- R2 嵌套调用覆盖命令级归因字段：修前变量血缘记错人、多发事件。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from flowork.api import EngineConfig, FlowBuilder, ProcessEngine


def _engine(kind: str, tmp_path: Path) -> ProcessEngine:
    if kind == "memory":
        return ProcessEngine()
    return ProcessEngine(EngineConfig(db_file=tmp_path / "nested.db"))


@pytest.fixture(params=["memory", "file"])
def engine_factory(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[[], ProcessEngine]:
    kind = str(request.param)
    return lambda: _engine(kind, tmp_path)


# —— R4：命令内调自开会话的只读 API ——


def test_read_apis_inside_command_see_in_flight_instance(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    engine = engine_factory()
    seen: list[object] = []

    def reader(ctx, params):  # type: ignore[no-untyped-def]
        seen.append(engine.runtime.variables_of(ctx.instance.id))
        seen.append(engine.messages.waiting())
        seen.append(engine.messages.list_messages())

    engine.register_handler("reader", reader)
    engine.repository.deploy(
        FlowBuilder("readprobe")
        .start()
        .service_task("s", action="reader")
        .user_task("a", assignee="'u_a'")
        .end()
        .connect("start", "s")
        .connect("s", "a")
        .connect("a", "end")
        .build()
    )
    iid = engine.runtime.start_process("readprobe", start_user="u")
    assert engine.runtime.get_instance(iid).state == "running"
    assert [t.assignee for t in engine.task.list_tasks(instance_id=iid)] == ["u_a"]
    # 命令内读到在途实例（无变量＝空字典，不是「实例不存在」）
    assert seen[0] == {}
    assert seen[1] == [] and seen[2] == []
    engine.close()
