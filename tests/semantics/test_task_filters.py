"""待办三过滤维（spec §12 扩参，2026-12-28）：flow_code / priority / due_before。

修前只能按实例/办理人/候选/状态查——待办中心无法「按流程编码分组、按优先级
排、只看今天到期」，REST/MCP 同缺（登记后置多年）。另：priority 此前只有
字段与默认值 50、没有任何声明面（任何任务恒为 50，过滤器形同虚设）——
本批补 `UserTaskSpec.priority`（0–100）。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from procedo.api import EngineConfig, FlowBuilder, ProcessEngine

FIXED = datetime(2026, 1, 1, 9, 0, 0)


def _engine() -> ProcessEngine:
    return ProcessEngine(EngineConfig(now=lambda: FIXED))


def _flow(code: str, **kwargs: Any) -> Any:
    return (
        FlowBuilder(code)
        .start()
        .user_task("a", assignee="'u1'", **kwargs)
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )


def test_filters_by_flow_code_priority_and_due_before() -> None:
    engine = _engine()
    engine.repository.deploy(
        _flow("urgent_flow", priority=90, deadlines=[{"after_minutes": 30, "action": "notify"}])
    )
    engine.repository.deploy(_flow("idle_flow", priority=10))
    urgent = engine.runtime.start_process("urgent_flow", start_user="u1")
    idle = engine.runtime.start_process("idle_flow", start_user="u1")

    def instances(**filters: Any) -> list[str]:
        return [task.instance_id for task in engine.task.list_tasks(**filters)]

    assert instances(flow_code="urgent_flow") == [urgent]
    assert instances(priority=90) == [urgent]
    assert instances(priority=50) == []
    # due_before：只有配了 deadlines 的 urgent 有 due_at（09:30，首条时限物化）
    assert instances(due_before=FIXED + timedelta(minutes=45)) == [urgent]
    assert instances(due_before=FIXED + timedelta(minutes=15)) == []
    # 三维组合（AND）
    assert instances(flow_code="idle_flow", priority=10) == [idle]
    assert instances(flow_code="idle_flow", priority=90) == []

    # 未声明 priority 的节点＝默认 50
    engine.repository.deploy(_flow("plain_flow"))
    plain = engine.runtime.start_process("plain_flow", start_user="u1")
    assert instances(priority=50) == [plain]
    # 未给过滤维时不筛（行为不变）
    assert {*instances(), urgent, idle, plain} == {urgent, idle, plain}
    engine.close()


def test_priority_is_declared_range_checked() -> None:
    """priority 声明面：0–100（spec C.5）——越界在部署期（节点结构校验）被拦。"""
    from procedo.api import DefinitionError

    engine = _engine()
    with pytest.raises(DefinitionError):
        engine.repository.deploy(_flow("bad_priority", priority=101))
    with pytest.raises(DefinitionError):
        engine.repository.deploy(_flow("bad_priority", priority=-1))
    engine.close()
