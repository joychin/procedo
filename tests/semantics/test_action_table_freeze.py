"""动作表反映实例冻结：暂停/挂起实例上的待办 available_actions 收敛为空集。

来源：2026-12-29 门面批走查发现的引擎观察——实例被暂停或挂起后，待办的
``available_actions`` 仍非空，而入口守卫（``_assert_operable``）会拒绝一切动作：
照表渲染按钮的应用会让用户看到一个点了必报错的按钮。修法＝动作表与守卫同一
判据（实例处于冻结态 → 空集），查询面（get_task/list_tasks）把实例状态传进表。
"""

from __future__ import annotations

import pytest

from procedo.api import ProcessEngine, create_registry, load_definition
from procedo.errors import ProcedoError


@pytest.fixture
def engine():
    engine = ProcessEngine()
    yield engine
    engine.close()


def _deploy(engine: ProcessEngine) -> None:
    definition = load_definition(
        {
            "code": "freeze_demo",
            "variables": [{"name": "amount", "type": "number", "label": "金额"}],
            "nodes": [
                {"code": "start", "name": "发起", "kind": "start"},
                {"code": "manager", "name": "经理审批", "kind": "user_task", "assignee": "'u_m'"},
                {"code": "route", "name": "分流", "kind": "branch", "route_mode": "first_match"},
                {"code": "big", "name": "大额", "kind": "end"},
                {"code": "small", "name": "小额", "kind": "end"},
            ],
            "flows": [
                {"source": "start", "target": "manager"},
                {"source": "manager", "target": "route"},
                {"source": "route", "target": "big", "condition": "amount > 10000"},
                {"source": "route", "target": "small", "condition": "amount < 5000"},
            ],
        },
        create_registry(),
    )
    engine.repository.deploy(definition)


def _start(engine: ProcessEngine, amount: int) -> str:
    return engine.runtime.start_process(
        "freeze_demo", start_user="u_zhang", variables={"amount": amount}
    )


def _complete_manager(engine: ProcessEngine, instance_id: str) -> None:
    (task,) = engine.task.list_tasks(instance_id=instance_id)
    engine.task.complete(task.id, actor="u_m")


def _running_instance(engine: ProcessEngine) -> str:
    _deploy(engine)
    instance_id = _start(engine, 8000)  # 落在条件缝隙外？不——8000 在缝隙内，走到 manager 待办
    return instance_id


def test_running_instance_lists_actions(engine: ProcessEngine) -> None:
    """对照组：运行中的实例动作表照常下发（防收紧过头）。"""
    instance_id = _running_instance(engine)
    (info,) = engine.task.list_tasks(instance_id=instance_id)
    assert "complete" in info.available_actions
    fetched = engine.task.get_task(info.id)
    assert fetched is not None and "complete" in fetched.available_actions


def test_paused_instance_action_table_is_empty(engine: ProcessEngine) -> None:
    instance_id = _running_instance(engine)
    engine.runtime.pause_process(instance_id, actor="admin", reason="盘点")
    (info,) = engine.task.list_tasks(instance_id=instance_id)
    assert info.available_actions == []
    fetched = engine.task.get_task(info.id)
    assert fetched is not None and fetched.available_actions == []


def test_paused_instance_recovers_after_resume(engine: ProcessEngine) -> None:
    instance_id = _running_instance(engine)
    engine.runtime.pause_process(instance_id, actor="admin", reason="盘点")
    engine.runtime.resume_process(instance_id, actor="admin")
    (info,) = engine.task.list_tasks(instance_id=instance_id)
    assert "complete" in info.available_actions


def test_suspended_instance_action_table_is_empty(engine: ProcessEngine) -> None:
    _deploy(engine)
    instance_id = _start(engine, 8000)  # 条件缝隙：>10000 与 <5000 都不命中
    with pytest.raises(ProcedoError):
        _complete_manager(engine, instance_id)
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    (info,) = engine.task.list_tasks(instance_id=instance_id)
    assert info.available_actions == []
    fetched = engine.task.get_task(info.id)
    assert fetched is not None and fetched.available_actions == []
