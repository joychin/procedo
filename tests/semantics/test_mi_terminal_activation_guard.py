"""多实例子流程 fan-out 不得激活已取消子实例（batch-review-2026-12-31 F-P1-05）。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from procedo.definitions.builder import FlowBuilder
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError
from procedo.persistence.orm import ProcessInstanceRow, TokenRow


def test_mi_early_completion_does_not_activate_cancelled_sibling_children() -> None:
    engine = ProcessEngine()
    try:
        engine.repository.deploy(
            FlowBuilder("auto_sub_guard").start().end("e").connect("start", "e").build()
        )
        engine.repository.deploy(
            FlowBuilder("mi_guard_parent")
            .start()
            .call_activity(
                "sub",
                process_code="auto_sub_guard",
                multi_instance={
                    "items": ["['a', 'b', 'c']"],
                    "completion": "child_completed >= 1",
                },
            )
            .end()
            .connect("start", "sub")
            .connect("sub", "end")
            .build()
        )
        parent_id = engine.runtime.start_process("mi_guard_parent", start_user="u_starter")
        assert engine.runtime.get_instance(parent_id).state == "completed"

        def _child_rows(ctx: Any) -> list[Any]:
            stmt = (
                select(ProcessInstanceRow)
                .where(ProcessInstanceRow.parent_id == parent_id)
                .order_by(ProcessInstanceRow.parent_index)
            )
            return list(ctx.session.scalars(stmt))

        children = engine.execute(_child_rows)
        assert len(children) == 3
        states = [c.state for c in children]
        assert states == ["completed", "cancelled", "cancelled"], states
        for child in children:
            tasks = engine.task.list_tasks(instance_id=child.id, state=None)
            entered = [e for e in engine.history.events(child.id) if e.event_name == "node_entered"]
            if child.state == "cancelled":
                assert tasks == [], f"已取消子实例出现僵尸任务：{tasks}"
                assert entered == [], f"已取消子实例仍被激活进入 start：{entered}"
    finally:
        engine.close()


def test_kernel_activate_rejects_terminal_instance_direct_call() -> None:
    engine = ProcessEngine()
    try:
        engine.repository.deploy(
            FlowBuilder("term_act_guard").start().end("e").connect("start", "e").build()
        )
        iid = engine.runtime.start_process("term_act_guard", start_user="u1")
        assert engine.runtime.get_instance(iid).state == "completed"
        before_completed = engine.execute(_token_count_fn(iid))

        def _try(ctx: Any) -> None:
            kernel = engine.kernel_for(ctx)
            row = _row(ctx.session, iid)
            node = kernel.definition_of(ctx.session, row).node("e")
            assert node is not None
            kernel.activate(ctx.session, row, node)

        with pytest.raises(TaskNotAvailableError):
            engine.execute(_try)
        assert engine.execute(_token_count_fn(iid)) == before_completed

        engine.repository.deploy(
            FlowBuilder("term_act_guard2")
            .start()
            .user_task("u", assignee="'u1'")
            .end("e")
            .connect("start", "u")
            .connect("u", "e")
            .build()
        )
        iid2 = engine.runtime.start_process("term_act_guard2", start_user="u1")
        engine.runtime.terminate_process(iid2, actor="admin")
        before_cancelled = engine.execute(_token_count_fn(iid2))

        def _try2(ctx: Any) -> None:
            kernel = engine.kernel_for(ctx)
            row = _row(ctx.session, iid2)
            node = kernel.definition_of(ctx.session, row).node("u")
            assert node is not None
            kernel.activate(ctx.session, row, node)

        with pytest.raises(TaskNotAvailableError):
            engine.execute(_try2)
        assert engine.execute(_token_count_fn(iid2)) == before_cancelled
    finally:
        engine.close()


def _token_count_fn(instance_id: str) -> Any:
    def _run(ctx: Any) -> int:
        stmt = select(TokenRow).where(TokenRow.instance_id == instance_id)
        return len(list(ctx.session.scalars(stmt)))

    return _run


def _row(session: Any, instance_id: str) -> Any:
    row = session.get(ProcessInstanceRow, instance_id)
    assert row is not None
    return row
