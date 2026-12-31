"""批 4 ORM 布局守卫：orm.py 唯一再出口、tables/base 零表模块反向依赖、orm_v2 彻底删除。"""

from __future__ import annotations

import ast
from pathlib import Path

import procedo.persistence.orm as orm

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "wf_process_definition",
    "wf_process_instance",
    "wf_token",
    "wf_task",
    "wf_task_history",
    "wf_event_outbox",
    "wf_cc_task",
    "wf_identity_link",
    "wf_job",
    "wf_message_buffer",
    "wf_message_subscription",
    "wf_variable_index",
    "wf_variable_history",
    "wf_route_decision",
    "wf_incident",
}

EXPECTED_ROWS = {
    "ProcessDefinitionRow",
    "ProcessInstanceRow",
    "TokenRow",
    "TaskRow",
    "TaskHistoryRow",
    "EventOutboxRow",
    "CcItemRow",
    "IdentityLinkRow",
    "JobRow",
    "MessageBufferRow",
    "MessageSubscriptionRow",
    "VariableIndexRow",
    "VariableHistoryRow",
    "RouteDecisionRow",
    "IncidentRow",
}


def test_orm_v2_removed_and_orm_is_single_reexport() -> None:
    assert not (ROOT / "procedo" / "persistence" / "orm_v2.py").exists()
    assert set(orm.Base.metadata.tables) == EXPECTED_TABLES
    for name in EXPECTED_ROWS:
        cls = getattr(orm, name)
        assert cls.__module__.startswith("procedo.persistence.tables.")


def test_base_py_does_not_import_table_modules() -> None:
    tree = ast.parse(
        (ROOT / "procedo" / "persistence" / "tables" / "base.py").read_text(encoding="utf-8")
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "tables" not in node.module.split("."), node.module
