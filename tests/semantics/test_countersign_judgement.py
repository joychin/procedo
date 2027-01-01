"""会签出口 × 票序列 判定表（2027-01-01 方法论第一批·判定表）。

三人并行会签，按出口公式与票序列逐个给出预期结果：
- 同意票达到「同意出口」→ 节点完成，其余会签人的待办被取消；
- 不同意票达到「不同意出口」（会签缺省＝全员不同意）→ 节点退回来源节点，发起人收到重办任务；
- 两者都没达到 → 节点继续等剩下的会签人。

覆盖的出口：缺省全票、任一票（>=1）、绝对门槛（>=2）、比例门槛（>=50%）。
也钉住「驳回在会签里算不同意票」：未达不同意出口时节点继续，达出口才整节点退回。
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.engine import ProcessEngine

_VOTERS = ("v1", "v2", "v3")
_HALF = "task.approve_count * 100 >= task.item_count * 50"

# (同意出口公式, 票序列, 预期实例状态, 预期剩余待办 (节点, 办理人), 节点是否以驳回结束)
CASES: list[tuple[str | None, tuple[str, ...], str, tuple[tuple[str, str], ...], bool]] = [
    # 缺省全票出口
    (None, ("agree", "agree"), "running", (("cs", "v3"),), False),
    (None, ("agree", "agree", "agree"), "completed", (), False),
    (None, ("reject",), "running", (("cs", "v2"), ("cs", "v3")), False),  # 1 票不同意不算否决
    (None, ("reject", "reject"), "running", (("cs", "v3"),), False),
    (None, ("reject", "reject", "reject"), "running", (("start", "u0"),), True),
    # 任一票出口（>=1）
    ("task.approve_count >= 1", ("agree",), "completed", (), False),
    # 绝对门槛（>=2）
    ("task.approve_count >= 2", ("agree", "agree"), "completed", (), False),
    ("task.approve_count >= 2", ("agree", "reject"), "running", (("cs", "v3"),), False),
    (
        "task.approve_count >= 2",
        ("reject", "reject", "reject"),
        "running",
        (("start", "u0"),),
        True,
    ),
    # 比例门槛（>=50%）
    (_HALF, ("agree", "agree"), "completed", (), False),
    (_HALF, ("agree",), "running", (("cs", "v2"), ("cs", "v3")), False),
    (_HALF, ("agree", "reject"), "running", (("cs", "v3"),), False),
    (_HALF, ("agree", "reject", "agree"), "completed", (), False),
]


@pytest.mark.parametrize(
    ("approve_exit", "votes", "state", "open_tasks", "rejected"),
    CASES,
    ids=lambda v: str(v) if isinstance(v, str) else "none",
)
def test_countersign_exit_by_votes(
    approve_exit: str | None,
    votes: tuple[str, ...],
    state: str,
    open_tasks: tuple[tuple[str, str], ...],
    rejected: bool,
) -> None:
    engine = ProcessEngine()
    kw: dict[str, object] = {"mode": "parallel"}
    if approve_exit:
        kw["approve_exit"] = approve_exit
    engine.repository.deploy(
        FlowBuilder("j_cs")
        .start()
        .user_task("cs", assignees=["'v1'", "'v2'", "'v3'"], multi_instance=MultiInstance(**kw))
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("j_cs", start_user="u0")
    for who, vote in zip(_VOTERS, votes, strict=False):
        task = next(t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == who)
        if vote == "agree":
            engine.task.complete(task.id, actor=who)
        else:
            engine.task.reject(task.id, actor=who)

    assert engine.runtime.get_instance(instance_id).state == state
    assert sorted(
        (t.activity_code, t.assignee) for t in engine.task.list_tasks(instance_id=instance_id)
    ) == sorted(open_tasks)
    cs_token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    if rejected:
        assert cs_token.approval_exit == "reject"
    elif state == "completed":
        assert cs_token.approval_exit == "agree"
    else:
        assert cs_token.approval_exit is None


def test_judgement_table_covers_every_exit_kind() -> None:
    """判定表要覆盖每一种出口：缺省、任一票、绝对门槛、比例门槛。"""
    kinds = {case[0] for case in CASES}
    assert kinds == {None, "task.approve_count >= 1", "task.approve_count >= 2", _HALF}
