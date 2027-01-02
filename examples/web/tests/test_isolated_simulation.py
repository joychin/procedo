"""隔离模拟会话引擎回归（designer 框架化方案批 0 / Spike A 判据固化）。

来源：docs_research/designer-framework 拍板 2 与第六节 Spike A——模拟默认
不得写宿主业务库；模拟引擎必须与宿主共享词汇/目录/handler 名录，否则
设计器预演会报「未声明函数」或与部署期校验口径分叉（Spike A 必测项）。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from examples.web.simulation_engine import create_simulation_engine
from procedo.api import (
    EngineConfig,
    ProcessEngine,
    StaticOrgDirectory,
    expression_functions_of,
    load_definition,
)
from procedo.contrib import cel_vocabulary
from procedo.spi.ports import ExpressionFunction, FunctionSignature

ORG_YAML = Path(__file__).resolve().parents[3] / "examples" / "org.yaml"

SPEC: dict = {
    "code": "isolated_sim_flow",
    "name": "隔离模拟回归流程",
    "nodes": [
        {"code": "start", "name": "发起", "kind": "start"},
        {
            "code": "manager",
            "name": "经理审批",
            "kind": "user_task",
            "assignee": "manager_of(initiator)",
        },
        {"code": "notify", "name": "通知归档", "kind": "service_task", "action": "acme.notify"},
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [
        {"source": "start", "target": "manager"},
        {"source": "manager", "target": "notify"},
        {"source": "notify", "target": "end"},
    ],
    "layout": {},
}


class _CustomFunctions:
    """宿主自定义词汇样板：dept_of（目录查部门）。"""

    def __init__(self, org: StaticOrgDirectory) -> None:
        self._org = org

    def functions(self) -> dict:
        def dept_of(user: str) -> object:
            return self._org.snapshot(user).get("department")

        return {
            "dept_of": ExpressionFunction(
                signature=FunctionSignature(params=("user",), returns="string", label="查部门"),
                fn=dept_of,
            )
        }


def _counts(engine: ProcessEngine, table: str) -> int:
    with engine.session_factory() as session:
        return int(session.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


def _host_engine(db_file: str) -> tuple[ProcessEngine, StaticOrgDirectory]:
    org = StaticOrgDirectory.from_yaml(ORG_YAML)

    class _Composed:
        def functions(self) -> dict:
            merged: dict = dict(cel_vocabulary(org).functions())
            merged.update(_CustomFunctions(org).functions())
            return merged

    engine = ProcessEngine(EngineConfig(db_file=db_file, org=org, expression_functions=_Composed()))
    engine.register_handler("acme.notify", lambda **_kw: None)
    engine.register_handler("acme.archive", lambda **_kw: None)
    return engine, org


def test_simulation_writes_session_db_not_host_db(tmp_path: Path) -> None:
    """判据 1+2：模拟行落独立会话库（simulated=True），宿主库零写入；
    manager_of(initiator) 经共享组织目录解析出真实审批人，流程跑完。"""
    host_db = tmp_path / "host.db"
    host, _org = _host_engine(str(host_db))
    sim = create_simulation_engine(host, db_file=":memory:")

    before = (_counts(host, "wf_process_instance"), _counts(host, "wf_task"))
    assert before == (0, 0)

    report = sim.runtime.simulate(
        "isolated_sim_flow",
        spec=SPEC,
        variables={"amount": 3000},
        start_user="u_zhang",  # manager_of(u_zhang) = u_bob（examples/org.yaml）
    )
    assert report.final_state == "completed"
    assert set(report.visited) == {"start", "manager", "notify", "end"}
    assert "notify" in report.stubbed

    with sim.session_factory() as session:
        rows = session.execute(
            text("SELECT COUNT(*) FROM wf_process_instance WHERE simulated = 1")
        ).scalar_one()
    assert rows == 1, "模拟会话库应有 1 条 simulated 实例行"

    # 宿主库（模拟前后）零写入；spec 直通也不落定义表
    assert (_counts(host, "wf_process_instance"), _counts(host, "wf_task")) == (0, 0)
    assert _counts(host, "wf_process_definition") == 0


def test_simulation_engine_shares_host_capabilities(tmp_path: Path) -> None:
    """判据 3：模拟引擎可见宿主 handler 名录与自定义函数；
    同一份 spec 在两个引擎上设计期校验结论一致（都不报 ERROR）。"""
    host, _org = _host_engine(str(tmp_path / "host.db"))
    sim = create_simulation_engine(host, db_file=":memory:")

    expected = {"acme.notify", "acme.archive"}
    assert set(sim.handlers.names()) == set(host.handlers.names()) == expected

    # 自定义函数与取人词汇都经共享端口可见
    resolved = expression_functions_of(sim.config)
    assert "dept_of" in resolved
    assert "manager_of" in resolved

    for engine in (host, sim):
        definition = load_definition(SPEC, engine.config.node_registry)
        issues = engine.repository.validate(definition)
        errors = [i for i in issues if i.level.value == "error"]
        assert not errors, f"{type(engine)} 校验不应报 ERROR: {[str(i) for i in errors]}"


def test_simulation_engine_default_memory_and_no_repo_files(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """判据 4：缺省内存库；构造过程不在工作目录落任何 .db 文件。"""
    import os

    monkeypatch.chdir(tmp_path)
    host, _org = _host_engine(":memory:")
    before = set(tmp_path.rglob("*.db")) | set(tmp_path.rglob("*.db-*"))
    sim = create_simulation_engine(host)
    after = set(tmp_path.rglob("*.db")) | set(tmp_path.rglob("*.db-*"))
    assert before == after == set()
    assert sim.config.db_file == ":memory:"
    assert os.listdir(tmp_path) == []
