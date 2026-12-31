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

from examples.org_directory import DirectoryStore
from procedo.api import EngineConfig, FlowBuilder, ProcessEngine
from procedo.errors import ProcedoError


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


# —— R3：命令内做目录写 ——


def _dir_flow() -> object:
    return (
        FlowBuilder("dirwrite")
        .start()
        .service_task("s", action="writer")
        .end()
        .connect("start", "s")
        .connect("s", "end")
        .build()
    )


def test_directory_write_inside_command_succeeds_and_joins_transaction(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """handler 里做目录写：成功路径照常（修前文件库必然 database is locked）。"""
    engine = engine_factory()
    store = DirectoryStore(engine.session_factory)
    store.create_user("u_b")
    inside: list[list[str]] = []

    def writer(ctx, params):  # type: ignore[no-untyped-def]
        store.create_role("finance", name="财务")
        store.assign_role("u_b", "finance")
        inside.append(store.users_with_role("finance"))  # 命令内读得到刚写的人

    engine.register_handler("writer", writer)
    engine.repository.deploy(_dir_flow())
    iid = engine.runtime.start_process("dirwrite", start_user="u")
    assert engine.runtime.get_instance(iid).state == "completed"
    assert inside == [["u_b"]]
    assert store.users_with_role("finance") == ["u_b"]
    engine.close()


def test_directory_write_inside_command_rolls_back_with_command(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """handler 写目录后抛错：外层失败后实例与目录写都不留（修前内存库实例残留）。"""
    engine = engine_factory()
    store = DirectoryStore(engine.session_factory)
    store.create_user("u_b")

    def writer(ctx, params):  # type: ignore[no-untyped-def]
        store.create_role("finance", name="财务")
        store.assign_role("u_b", "finance")
        raise RuntimeError("boom-after-directory-write")

    engine.register_handler("writer", writer)
    engine.repository.deploy(_dir_flow())
    with pytest.raises(ProcedoError):
        engine.runtime.start_process("dirwrite", start_user="u")
    assert engine.history.instances(include_simulated=True) == []
    assert store.users_with_role("finance") == []
    engine.close()


# —— R1：嵌套写命令失败只回滚自己 ——


def _two_flow_setup(engine: ProcessEngine, *, swallow: bool = True) -> tuple[list[str], list[str]]:
    """victim 流程（待办 b → 会炸的 service）与 caller 流程（handler 里嵌套办理）。"""
    victim_tasks: list[str] = []
    caught: list[str] = []

    def boom(ctx, params):  # type: ignore[no-untyped-def]
        raise RuntimeError("boom")

    def caller(ctx, params):  # type: ignore[no-untyped-def]
        if not swallow:
            engine.task.complete(victim_tasks[0], actor="u_b")
            return
        try:
            engine.task.complete(victim_tasks[0], actor="u_b")
        except ProcedoError as error:
            caught.append(type(error).__name__)

    engine.register_handler("boom", boom)
    engine.register_handler("caller", caller)
    engine.repository.deploy(
        FlowBuilder("victim")
        .start()
        .user_task("b", assignee="'u_b'")
        .service_task("s2", action="boom")
        .end()
        .connect("start", "b")
        .connect("b", "s2")
        .connect("s2", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("caller")
        .start()
        .service_task("s", action="caller")
        .end()
        .connect("start", "s")
        .connect("s", "end")
        .build()
    )
    return victim_tasks, caught


def test_nested_write_failure_rolls_back_only_itself(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """嵌套办理失败且外层吞错：这一票不记、待办保留、相关实例挂起+故障单，
    外层命令照常提交。修前三者全错（票记成同意/待办消失/无故障单）。"""
    engine = engine_factory()
    victim_tasks, caught = _two_flow_setup(engine)
    vb = engine.runtime.start_process("victim", start_user="u_v")
    victim_tasks.append(engine.task.list_tasks(instance_id=vb)[0].id)
    va = engine.runtime.start_process("caller", start_user="u_c")

    assert caught == ["EngineExecutionError"]
    assert engine.runtime.get_instance(va).state == "completed"  # 外层不受影响
    assert engine.runtime.get_instance(vb).state == "suspended"
    assert [t.assignee for t in engine.task.list_tasks(instance_id=vb)] == ["u_b"]
    assert engine.history.task_history(instance_id=vb) == []
    incidents = engine.runtime.list_incidents(instance_id=vb)
    assert [row["state"] for row in incidents] == ["open"]
    engine.close()


def test_nested_failure_propagated_records_single_incident(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """嵌套失败不吞：外层整体失败；受害实例的故障单恰好一条（嵌套侧与外层不重复）。"""
    engine = engine_factory()
    victim_tasks, caught = _two_flow_setup(engine, swallow=False)
    vb = engine.runtime.start_process("victim", start_user="u_v")
    victim_tasks.append(engine.task.list_tasks(instance_id=vb)[0].id)
    with pytest.raises(ProcedoError):
        engine.runtime.start_process("caller", start_user="u_c")
    assert caught == []
    incidents = engine.runtime.list_incidents()
    assert [row["state"] for row in incidents] == ["open", "open"]  # 受害实例 + 外层孤儿
    assert [row["instance_id"] for row in incidents].count(vb) == 1
    engine.close()


def test_outer_failure_after_nested_success_leaves_nothing(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """嵌套写成功、外层随后失败：零残留。

    守存档点的实现细节：外层命令在嵌套之前只读过时，pysqlite 传统事务模式下
    直接 RELEASE SAVEPOINT 会把嵌套写入提前提交——本测试在「只读在前」的形态
    上抓这个回退。
    """
    engine = engine_factory()
    victim_tasks: list[str] = []

    def nested_then_fail(ctx, params):  # type: ignore[no-untyped-def]
        engine.task.complete(victim_tasks[0], actor="u_b")  # 嵌套写成功
        raise RuntimeError("outer fails afterwards")

    engine.register_handler("outer_fail", nested_then_fail)
    engine.repository.deploy(
        FlowBuilder("victim")
        .start()
        .user_task("b", assignee="'u_b'")
        .service_task("s2", action="noop")
        .end()
        .connect("start", "b")
        .connect("b", "s2")
        .connect("s2", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("outer_fail")
        .start()
        .service_task("s", action="outer_fail")
        .end()
        .connect("start", "s")
        .connect("s", "end")
        .build()
    )
    engine.register_handler("noop", lambda ctx, params: None)
    vb = engine.runtime.start_process("victim", start_user="u_v")
    victim_tasks.append(engine.task.list_tasks(instance_id=vb)[0].id)
    with pytest.raises(ProcedoError):
        engine.runtime.start_process("outer_fail", start_user="u_c")

    assert [i.id for i in engine.history.instances(include_simulated=True)] == [vb]
    assert [t.assignee for t in engine.task.list_tasks(instance_id=vb)] == ["u_b"]
    assert engine.history.task_history(instance_id=vb) == []
    engine.close()


# —— R2：变量归因在嵌套边界结算 ——


def test_nested_update_variables_keeps_outer_attribution(
    engine_factory: Callable[[], ProcessEngine],
) -> None:
    """handler 里嵌套 update_variables：人对任务写入的变量仍记 task_output/u_a，
    事件的改动集只含嵌套那一笔。修前整条命令归因被嵌套改写（amount 记成 bot）。"""
    from procedo.api import ProcessVariable

    engine = engine_factory()

    def setter(ctx, params):  # type: ignore[no-untyped-def]
        engine.runtime.update_variables(ctx.instance.id, {"bot": 1}, actor="bot", reason="auto")

    engine.register_handler("setter", setter)
    engine.repository.deploy(
        FlowBuilder("attrib")
        .start()
        .user_task("a", assignee="'u_a'")
        .service_task("s", action="setter")
        .end()
        .connect("start", "a")
        .connect("a", "s")
        .connect("s", "end")
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="bot", type="number"),
            ]
        )
    )
    iid = engine.runtime.start_process("attrib", start_user="u_a", variables={"amount": 0})
    task = engine.task.list_tasks(instance_id=iid)[0]
    engine.task.complete(task.id, actor="u_a", variables={"amount": 5})

    rows = engine.runtime.variable_history(iid)
    amount = next(row for row in rows if row.name == "amount" and row.new_value == 5)
    bot = next(row for row in rows if row.name == "bot")
    assert (amount.source, amount.acted_by) == ("task_output", "u_a")
    assert (bot.source, bot.acted_by) == ("external_update", "bot")

    emitted = [e for e in engine.history.events(iid) if e.event_name == "variables_updated"]
    assert len(emitted) == 1
    assert [change["name"] for change in emitted[0].payload["changes"]] == ["bot"]
    engine.close()
