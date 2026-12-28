"""validate_definition 入参形状守卫。

回归来源：冷启动对打 round2（2026-12-28）——集成代理把
``load_definition_file(...).model_dump()`` 传给 ``validate_definition``，
拿到的是规则层深处漏出的裸 ``AttributeError: 'dict' object has no attribute 'nodes'``，
零指路。现在应抛 ``InvalidDefinitionData`` 并指明正确调用姿势。
"""

from __future__ import annotations

import pytest

from flowork.api import (
    InvalidDefinitionData,
    create_registry,
    load_definition,
    validate_definition,
)

_SPEC = {
    "code": "demo",
    "name": "demo",
    "nodes": [
        {"code": "start", "name": "开始", "kind": "start"},
        {"code": "end", "name": "结束", "kind": "end"},
    ],
    "flows": [{"source": "start", "target": "end"}],
}


def _definition():
    return load_definition(_SPEC, create_registry())


def test_model_dump_result_raises_guiding_error():
    with pytest.raises(InvalidDefinitionData) as exc:
        validate_definition(_definition().model_dump(), create_registry())
    message = str(exc.value)
    assert "ProcessDefinition" in message
    assert "load_definition" in message
    assert "model_dump" in message


def test_none_gives_same_guiding_error():
    with pytest.raises(InvalidDefinitionData) as exc:
        validate_definition(None, create_registry())  # type: ignore[arg-type]
    assert "NoneType" in str(exc.value)


def test_process_definition_still_returns_issues():
    issues = validate_definition(_definition(), create_registry())
    assert isinstance(issues, list)
