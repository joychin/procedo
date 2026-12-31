"""目录读复用命令会话（全仓 review 2026-12-28 B10）。

手册推荐的装配（`ProcessEngine()` + `DirectoryStore(engine.session_factory)`）在
内存库上必炸：命令内取人解析会调 `delegation_of`，目录读另开会话；关闭时对
StaticPool 共享连接发 ROLLBACK，把外层已 flush 的令牌行抹掉 → 乐观锁冲突。
修法：命令进行中，目录读复用当前命令会话（同线程作用域），不开第二个会话。
"""

from __future__ import annotations

from examples.org_directory import DirectoryStore
from procedo import contrib
from procedo.api import FlowBuilder, ProcessEngine


def test_directory_read_reuses_command_session() -> None:
    engine = ProcessEngine()
    store = DirectoryStore(engine.session_factory)
    engine.config.org = store
    engine.config.expression_functions = contrib.cel_vocabulary(store)
    engine.repository.deploy(
        FlowBuilder("dir_scope")
        .start()
        .user_task("review", assignee="'u_a'")
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("dir_scope", start_user="u_a")
    assert engine.runtime.get_instance(instance_id).state == "running"
    assert [task.assignee for task in engine.task.list_tasks(instance_id=instance_id)] == ["u_a"]
    engine.close()
