"""deploy 的设计期校验须带引擎的表达式函数注册表（多智能体对打 FINDINGS #2，2026-12-28）。

修前 ``repository_service.deploy`` 调 ``assert_valid(definition, node_registry)``——
只传节点注册表，不传 ``expression_functions``/``org_configured``：配了注册表的引擎
上，未注册函数、参数个数不符的定义经 REST 与 MCP 的 deploy 均 200 发布成功，
运行期起实例才挂起并留下没有实例的孤儿故障单；而同类的 ``validate()`` 是传全的
（「能查不能拦」）。
"""

from __future__ import annotations

import pytest

from procedo import contrib
from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessDefinition
from procedo.definitions.validator import InvalidDefinition, IssueLevel
from procedo.engine.pipeline.config import EngineConfig
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.participants.org_directory import OrgDirectory

ORG = OrgDirectory.from_dict(
    {
        "users": {
            "u_zhang": {"manager": "u_bob", "department": "d_eng"},
            "u_bob": {"manager": "u_ceo", "department": "d_eng", "roles": ["eng_lead"]},
        },
        "departments": {"d_eng": {"head": "u_bob"}},
    }
)


def _engine(*, with_registry: bool) -> ProcessEngine:
    functions = contrib.cel_vocabulary(ORG) if with_registry else None
    return ProcessEngine(EngineConfig(org=ORG, expression_functions=functions))


def _flow(code: str, assignee: str) -> ProcessDefinition:
    return (
        FlowBuilder(code)
        .start()
        .user_task("review", assignee=assignee)
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )


def _error_rules(engine: ProcessEngine, definition: ProcessDefinition) -> set[str]:
    return {
        issue.rule
        for issue in engine.repository.validate(definition)
        if issue.level == IssueLevel.ERROR
    }


def test_deploy_rejects_unregistered_function_when_registry_configured():
    """validate() 报 ERROR 的定义，deploy 必须同样拦下——修前 deploy 200。"""
    engine = _engine(with_registry=True)
    definition = _flow("dply_unknown", "no_such_fn('x')")
    assert any(r.endswith("function.unknown") for r in _error_rules(engine, definition))
    with pytest.raises(InvalidDefinition, match="未注册的函数"):
        engine.repository.deploy(definition)


def test_deploy_rejects_arity_mismatch_when_registry_configured():
    """已注册函数参数个数不符同理（users_with_role 只收一个参数）。"""
    engine = _engine(with_registry=True)
    definition = _flow("dply_arity", "users_with_role('eng_lead', 'extra')")
    assert any(r.endswith("function.arity") for r in _error_rules(engine, definition))
    with pytest.raises(InvalidDefinition, match="参数"):
        engine.repository.deploy(definition)


def test_deploy_without_registry_keeps_warning_only():
    """对照组：没配注册表＝无法静态核对，仅 WARNING 不拦（既有语义不变）。"""
    engine = _engine(with_registry=False)
    definition = _flow("dply_noreg", "no_such_fn('x')")
    assert not _error_rules(engine, definition)
    verdict = engine.repository.deploy(definition)
    assert verdict.next_major == 1


def test_deploy_accepts_registered_function():
    """对照组：注册表里有的函数照常发布。"""
    engine = _engine(with_registry=True)
    verdict = engine.repository.deploy(_flow("dply_ok", "users_with_role('eng_lead')"))
    assert verdict.next_revision == 1
