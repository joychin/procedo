"""只给 major 时取该 major 的最新 revision（全仓 review 2026-12-28 B12）。

`_published_row` 只在 major/revision 都不给时排序取一；只给 major 时无排序无
limit，SQLite 按插入序返回**最旧** revision——`start_process(major=1)` 跑 v1.0
而不是 v1.2，`get_definition(major=1)` 同样，与文档「缺省取最高 revision」不符。
"""

from __future__ import annotations

import pytest

from flowork.api import FlowBuilder, ProcessEngine
from flowork.errors import FloworkError


def _spec(version_note: str):
    return (
        FlowBuilder("ver_lookup", name=version_note)
        .start()
        .user_task("a", assignee="'u_a'", name=version_note)
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )


def test_major_only_picks_latest_revision() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(_spec("v1.0"))
    engine.repository.deploy(_spec("v1.1"))
    assert engine.repository.get_definition("ver_lookup", major=1).name == "v1.1"
    instance_id = engine.runtime.start_process("ver_lookup", start_user="u_a", major=1)
    task = engine.task.list_tasks(instance_id=instance_id)[0]
    assert task.name == "v1.1"
    engine.close()


def test_revision_only_is_rejected() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(_spec("v1.0"))
    with pytest.raises(FloworkError, match="major"):
        engine.repository.get_definition("ver_lookup", revision=1)
    engine.close()
