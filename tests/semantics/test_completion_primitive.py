"""完成原语统一与行为角色单一（来源：behavior.py 契约评审整改批次 S3/S4）。

推翻的错误机制：全员自动通过漏死循环防线、完成路径手抄导致声明式 on_exit 分叉、
等待快照与出错出口借 behavior_override 污染行为实例状态。
"""

from __future__ import annotations

import inspect

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.wait_node import WaitTimeout
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.engine.pipeline.kernel import Kernel
from procedo.tasks.wait import WaitBehavior, finish_wait

_MARK_HOOK = {"on_exit": {"handler": "mark_exit", "params": {}}}


def test_three_completion_paths_share_exit_hook_and_sequence() -> None:
    engine = ProcessEngine()
    marked: list[str] = []

    def mark_exit(ctx, params) -> None:
        marked.append(ctx.node.code)

    engine.handlers.register("mark_exit", mark_exit)

    f1 = (
        FlowBuilder("c_task")
        .start()
        .user_task("u", assignee="'u1'", hooks=_MARK_HOOK)
        .end()
        .connect("start", "u")
        .connect("u", "end")
        .build()
    )
    engine.repository.deploy(f1)
    i1 = engine.runtime.start_process("c_task", start_user="u0")
    t1 = engine.task.list_tasks(instance_id=i1)[0]
    engine.task.complete(t1.id, actor="u1")

    f2 = (
        FlowBuilder("c_auto")
        .start()
        .user_task("u", assignee="'u0'", auto_pass_originator=True, hooks=_MARK_HOOK)
        .end()
        .connect("start", "u")
        .connect("u", "end")
        .build()
    )
    engine.repository.deploy(f2)
    i2 = engine.runtime.start_process("c_auto", start_user="u0")

    f3 = (
        FlowBuilder("c_wait")
        .start()
        .wait("w", timeout=WaitTimeout(after_minutes=30), hooks=_MARK_HOOK)
        .user_task("after", assignee="'u2'")
        .end()
        .connect("start", "w")
        .flow("w", "after", condition="wait.result == 'matched'")
        .flow("w", "end", default=True)
        .connect("after", "end")
        .build()
    )
    engine.repository.deploy(f3)
    i3 = engine.runtime.start_process("c_wait", start_user="u0")

    def _finish_wait(cctx) -> None:
        from procedo.persistence.orm import ProcessInstanceRow, TokenRow

        wtok = next(
            t
            for t in cctx.session.query(TokenRow).filter_by(instance_id=i3, activity_code="w")
            if t.state == "unfinished"
        )
        inst = cctx.session.get(ProcessInstanceRow, i3)
        assert inst is not None
        finish_wait(engine.kernel_for(cctx), cctx.session, inst, wtok, result="matched")

    engine.execute(_finish_wait)

    assert marked == ["u", "u", "w"]
    # i3 经 extra_variables 注入 wait.result 选中 after 分支（未直接到 end），其余两个直达 end
    assert [t.activity_code for t in engine.task.list_tasks(instance_id=i3)] == ["after"]

    def _inst_states(cctx) -> list[str]:
        from procedo.persistence.orm import ProcessInstanceRow

        return [cctx.session.get(ProcessInstanceRow, x).state for x in (i1, i2)]

    assert engine.execute(_inst_states) == ["completed", "completed"]


def test_auto_pass_path_runs_dead_loop_guard(monkeypatch) -> None:
    guarded: list[str] = []
    orig_guard = Kernel.assert_not_dead_loop

    def spy_guard(self, session, instance, node):
        guarded.append(node.code)
        return orig_guard(self, session, instance, node)

    monkeypatch.setattr(Kernel, "assert_not_dead_loop", spy_guard)
    engine = ProcessEngine()
    f2 = (
        FlowBuilder("c_auto_guard")
        .start()
        .user_task("u", assignee="'u0'", auto_pass_originator=True)
        .end()
        .connect("start", "u")
        .connect("u", "end")
        .build()
    )
    engine.repository.deploy(f2)
    engine.runtime.start_process("c_auto_guard", start_user="u0")
    assert "u" in guarded  # 修前 _finish_now 手抄序列跳过 assert_not_dead_loop


def test_behavior_statelessness_and_route_signature() -> None:
    params = inspect.signature(Kernel.route).parameters
    assert "behavior_override" not in params
    assert "outgoing" in params and "extra_variables" in params
    assert "resolution" not in WaitBehavior.__dict__
    assert "get_outgoing" not in WaitBehavior.__dict__
    from procedo.engine.pipeline import error_handling

    assert not hasattr(error_handling, "ErrorExitBehavior")
