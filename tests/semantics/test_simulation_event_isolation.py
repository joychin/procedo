"""模拟实例不投任何事件（全仓 review 2026-12-28 B15）。

模拟隔离承诺「事件不投 outbox」。修前 `variables_updated` 由
`command_tail.sync_variable_history` 直接 append 到命令事件缓冲，绕过 `record_event` 的
simulated 静默——REST/MCP 对模拟实例调 update_variables 会向订阅方发真实事件。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable


def test_simulated_update_variables_emits_no_event() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sim_events")
        .start()
        .user_task("a", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="x", type="number")])
    )
    simulated, _controls = engine.runtime.start_simulation("sim_events")
    engine.runtime.update_variables(simulated, {"x": 1}, actor="u_a")
    events = engine.history.events(simulated)
    assert [event.event_name for event in events] == []
    engine.close()
