"""结构矩阵：动作 × 流程结构（2027-01-01 方法论第一批·第二张表）。

用途：把「动作（7 种会改变流程的动作）× 流程结构（8 种）」的格子逐个登记处置，
让「还没探」的格子可见。

「有测试」的格子引用具体测试（文件名相对 tests/semantics/，另注者除外）；不能确认的标「还没探」，
不冒充覆盖。允许「还没探」存在，但必须登记在 UNTRIED 里、且有测试钉住这个集合——格子不能被悄悄
漏掉或悄悄增加。

本文件补齐的格子（此前没有直接覆盖的效果规则；_COVERED 里标「本文件新增」的条目）：
- 咨询 × 并行会签（只挂起发起人那张待办）、咨询 × 串行会签（挂起当前席位、交回后轮转继续）；
- 协办 × 串行会签（不阻塞不占票；办结时未交回协办以 assist_cancel 收口）、
  协办 × 阈值会签（不阻塞、不加票）；
- 转办 × 阈值会签、转办 × 并行会签（席位换人；阈值 / 全票照常可达）；
- 撤回 × 按数据展开的多实例子流程（取消全部在跑子实例，重办重起）；
- 驳回 × 多实例子流程（驳回取消在跑子实例，退回发起人）；
- 转办 × 子流程、加签 × 子流程（子实例内的任务照常转办 / 加签）；
- 咨询 × 阈值会签、协办 × 并行会签（挂起 / 不阻塞在这些出口下照常）。

其中：咨询 × 并行会签此前只有人数上限测试碰过组合；转办 × 阈值会签此前只有「撤回后的重建令牌上转办」
间接碰过；协办 × 串行会签已有「不吞下一棒」测试，本文件从办结收口角度补第二道。

**2027-01-01 方法论第二批**：最后 15 格「还没探」（驳回 × 循环；转办 / 加签 / 协办 / 咨询
× 并行分支 / 子流程 / 多实例子流程 / 循环）已在 `test_structure_matrix_edges.py` 逐格补上规则测试，
`UNTRIED` 现为空。矩阵的「都测到了」＝56 格全部登记为有测试。
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessVariable
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError

STRUCTURES = (
    "single",
    "parallel_cs",
    "sequential_cs",
    "threshold_cs",
    "parallel_branch",
    "call_subprocess",
    "mi_subprocess",
    "loop",
)
ACTIONS = ("complete", "reject", "transfer", "withdraw", "add_countersigner", "assist", "consult")

# (动作, 结构) → 已有测试（文件名相对 tests/semantics/）
_COVERED = [
    ("complete", "single", "tests/pilot/test_pilot_leave.py::test_leave_short_path"),
    (
        "complete",
        "parallel_cs",
        "test_withdraw_idempotency.py::test_parallel_countersign_withdraw_not_blocked_by_peers",
    ),
    (
        "complete",
        "sequential_cs",
        "tests/pilot/test_pilot_leave.py::test_leave_long_path_sequential_chain",
    ),
    (
        "complete",
        "threshold_cs",
        "test_add_countersigner_roster.py::test_added_countersigner_absorbed_by_absolute_threshold",
    ),
    (
        "complete",
        "parallel_branch",
        "test_delta_batch2.py::test_withdraw_preserves_pending_parallel_sibling",
    ),
    ("complete", "call_subprocess", "test_construct_subprocess.py"),
    ("complete", "mi_subprocess", "tests/suite/test_mi_items.py"),
    (
        "complete",
        "loop",
        "test_withdraw_cross_round_guard.py::"
        "test_loop_variable_declared_and_finished_later_round_also_guarded",
    ),
    (
        "reject",
        "single",
        "tests/pilot/test_pilot_leave.py::test_leave_hr_reject_midway_then_full_loop",
    ),
    (
        "reject",
        "sequential_cs",
        "tests/pilot/test_pilot_leave.py::test_leave_hr_reject_midway_then_full_loop",
    ),
    (
        "reject",
        "parallel_branch",
        "tests/suite/test_construct_branch.py::test_reject_in_all_match_arm_cancels_sibling",
    ),
    (
        "reject",
        "call_subprocess",
        "tests/pilot/test_pilot_purchase.py::test_purchase_subprocess_reject_to_originator",
    ),
    ("transfer", "single", "test_deadlines.py::test_reassign_deadline_transfers_task"),
    (
        "transfer",
        "sequential_cs",
        "test_withdraw_contract_v3.py::"
        "test_serial_suffix_rebuild_with_transfer_and_after_completion",
    ),
    ("transfer", "threshold_cs", "本文件新增"),
    ("withdraw", "single", "test_withdraw_blind_spots.py"),
    (
        "withdraw",
        "parallel_cs",
        "test_withdraw_idempotency.py::test_parallel_countersign_withdraw_not_blocked_by_peers",
    ),
    ("withdraw", "sequential_cs", "test_withdraw_contract_v3.py"),
    (
        "withdraw",
        "threshold_cs",
        "test_withdraw_inherit_counts.py::test_threshold_exit_reachable_after_withdraw_of_passed_round",
    ),
    (
        "withdraw",
        "parallel_branch",
        "test_delta_batch2.py::test_withdraw_preserves_pending_parallel_sibling",
    ),
    (
        "withdraw",
        "call_subprocess",
        "test_withdraw_child_cascade.py::test_withdraw_cancels_running_child_instance",
    ),
    (
        "withdraw",
        "loop",
        "test_withdraw_cross_round_guard.py::test_withdraw_superseded_round_after_condition_loop_rejected",
    ),
    ("add_countersigner", "single", "test_add_countersigner_originator.py"),
    ("add_countersigner", "parallel_cs", "test_add_countersigner_roster.py"),
    (
        "add_countersigner",
        "sequential_cs",
        "tests/pilot/test_pilot_leave.py::test_leave_add_countersigner_into_sequential",
    ),
    (
        "add_countersigner",
        "threshold_cs",
        "test_add_countersigner_roster.py::test_added_countersigner_absorbed_by_absolute_threshold",
    ),
    ("assist", "single", "test_m3_task_ops.py::test_assist_creates_independent_tasks"),
    (
        "assist",
        "sequential_cs",
        "test_outcome_semantics.py::test_sequential_mi_assist_does_not_swallow_next_turn（已有）；本文件补第二道",
    ),
    (
        "consult",
        "single",
        "test_delta_batch3.py::test_consult_creates_opinion_tasks_and_blocks_main",
    ),
    ("consult", "parallel_cs", "本文件新增"),
    ("withdraw", "mi_subprocess", "本文件新增"),
    ("transfer", "parallel_cs", "本文件新增"),
    ("consult", "sequential_cs", "本文件新增"),
    ("assist", "threshold_cs", "本文件新增"),
    ("reject", "mi_subprocess", "本文件新增"),
    (
        "reject",
        "parallel_cs",
        "test_countersign_judgement.py::test_countersign_exit_by_votes（三票全不同意→退回）",
    ),
    (
        "reject",
        "threshold_cs",
        "test_countersign_judgement.py::test_countersign_exit_by_votes（三票全不同意→退回）",
    ),
    ("transfer", "call_subprocess", "本文件新增"),
    ("add_countersigner", "call_subprocess", "本文件新增"),
    ("consult", "threshold_cs", "本文件新增"),
    ("assist", "parallel_cs", "本文件新增"),
    # —— 2027-01-01 方法论第二批：15 个「还没探」格子补齐（test_structure_matrix_edges.py）——
    (
        "reject",
        "loop",
        "test_structure_matrix_edges.py::test_reject_in_loop_second_round_returns_to_source_and_reruns",
    ),
    (
        "transfer",
        "parallel_branch",
        "test_structure_matrix_edges.py::test_transfer_in_parallel_branch_leaves_sibling_arm_untouched",
    ),
    (
        "transfer",
        "mi_subprocess",
        "test_structure_matrix_edges.py::test_transfer_in_one_mi_child_leaves_other_children_untouched",
    ),
    (
        "transfer",
        "loop",
        "test_structure_matrix_edges.py::test_transfer_in_loop_does_not_carry_to_next_round",
    ),
    (
        "add_countersigner",
        "parallel_branch",
        "test_structure_matrix_edges.py::test_add_countersigner_in_parallel_branch_only_grows_that_arm",
    ),
    (
        "add_countersigner",
        "mi_subprocess",
        "test_structure_matrix_edges.py::test_add_countersigner_in_one_mi_child_leaves_other_children_untouched",
    ),
    (
        "add_countersigner",
        "loop",
        "test_structure_matrix_edges.py::test_add_countersigner_in_loop_does_not_carry_to_next_round",
    ),
    (
        "assist",
        "parallel_branch",
        "test_structure_matrix_edges.py::test_assist_in_parallel_branch_does_not_block_and_is_cancelled_on_complete",
    ),
    (
        "assist",
        "call_subprocess",
        "test_structure_matrix_edges.py::test_assist_in_call_subprocess_stays_inside_child_and_is_cancelled",
    ),
    (
        "assist",
        "mi_subprocess",
        "test_structure_matrix_edges.py::test_assist_in_one_mi_child_does_not_leak_to_siblings",
    ),
    (
        "assist",
        "loop",
        "test_structure_matrix_edges.py::test_assist_in_loop_is_cancelled_when_round_ends",
    ),
    (
        "consult",
        "parallel_branch",
        "test_structure_matrix_edges.py::test_consult_in_parallel_branch_holds_only_that_arm",
    ),
    (
        "consult",
        "call_subprocess",
        "test_structure_matrix_edges.py::test_consult_in_call_subprocess_holds_child_not_parent",
    ),
    (
        "consult",
        "mi_subprocess",
        "test_structure_matrix_edges.py::test_consult_in_one_mi_child_does_not_hold_siblings",
    ),
    (
        "consult",
        "loop",
        "test_structure_matrix_edges.py::test_consult_in_loop_is_not_replayed_in_next_round",
    ),
]
TESTS: dict[tuple[str, str], str] = {
    (action, structure): ref for action, structure, ref in _COVERED
}

# 还没探的格子：允许存在，但必须登记；下一批补。
# 2027-01-01 方法论第二批：15 格已全部补齐（见 test_structure_matrix_edges.py），现为空。
UNTRIED: frozenset[tuple[str, str]] = frozenset()


def test_structure_matrix_has_no_unlisted_cell() -> None:
    """每个「动作 × 结构」格子都必须登记为有测试或还没探，不能既没测试也没登记。"""
    for action in ACTIONS:
        for structure in STRUCTURES:
            cell = (action, structure)
            assert cell in TESTS or cell in UNTRIED, f"格子没有处置：{action} × {structure}"


def test_structure_matrix_untried_set_is_deliberate() -> None:
    """「还没探」的集合要人改代码才能变——防止格子被悄悄漏掉或悄悄增加。"""
    assert len(ACTIONS) * len(STRUCTURES) == len(TESTS) + len(UNTRIED)
    assert not UNTRIED, "还没探的格子应逐一补测试并迁进 _COVERED"
    assert len(_COVERED) == len(TESTS), "同一格子重复登记：_COVERED 里出现了重复的 (动作, 结构)"


def _task_of(engine: ProcessEngine, instance_id: str, assignee: str):
    return next(
        t for t in engine.task.list_tasks(instance_id=instance_id) if t.assignee == assignee
    )


def _open_assignees(engine: ProcessEngine, instance_id: str) -> list[str]:
    return sorted(t.assignee or "" for t in engine.task.list_tasks(instance_id=instance_id))


def test_consult_in_parallel_countersign_holds_only_initiating_task() -> None:
    """并行会签里一人发起咨询：只挂起他那张待办，同节点其他会签人照常办。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_consult")
        .start()
        .user_task("cs", assignees=["'v1'", "'v2'"], multi_instance=MultiInstance(mode="parallel"))
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_consult", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    v2_task = _task_of(engine, instance_id, "v2")
    consult = engine.task.consult(v1_task.id, ["u_c"], actor="v1")[0]

    assert _task_of(engine, instance_id, "v1").available_actions == []  # 发起人被挂起
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(v1_task.id, actor="v1")
    assert "complete" in _task_of(engine, instance_id, "v2").available_actions  # 另一位不受影响
    engine.task.complete(v2_task.id, actor="v2")

    engine.task.complete_consult(consult.id, actor="u_c")
    engine.task.complete(v1_task.id, actor="v1")
    assert engine.runtime.get_instance(instance_id).state == "completed"


def test_assist_in_sequential_countersign_does_not_block_or_vote() -> None:
    """串行会签里发起协办：主任务不被挂起、协办不占票；办结时未交回的协办要收口。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_assist")
        .start()
        .user_task(
            "cs",
            assignees=["'u1'", "'u2'", "'u3'"],
            multi_instance=MultiInstance(mode="sequential"),
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_assist", start_user="u0")
    u1_task = _task_of(engine, instance_id, "u1")
    engine.task.assist(u1_task.id, ["u_h"], actor="u1")

    # 协办不阻塞主任务
    assert "complete" in _task_of(engine, instance_id, "u1").available_actions
    engine.task.complete(u1_task.id, actor="u1")

    # 协办不占票、不推进：下一棒是 u2，应办人数仍是 3，同意数只加这一票
    assert _open_assignees(engine, instance_id) == ["u2"]
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    assert (token.item_count, token.approve_count) == (3, 1)
    # 主任务办结时未交回的协办被收口，不是脏待办
    assist_rows = [
        h
        for h in engine.history.task_history(instance_id)
        if h.task_type == "assist" and h.assignee == "u_h"
    ]
    assert [r.outcome for r in assist_rows] == ["assist_cancel"]


def test_transfer_in_threshold_countersign_replaces_seat_and_keeps_threshold_reachable() -> None:
    """阈值会签（≥2 票通过）里转办一席：新人顶替、原人不再有待办、阈值仍可达。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_transfer")
        .start()
        .user_task(
            "cs",
            assignees=["'v1'", "'v2'", "'v3'"],
            multi_instance=MultiInstance(mode="parallel", approve_exit="task.approve_count >= 2"),
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_transfer", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    engine.task.transfer(v1_task.id, to_user="u_d", actor="v1")

    assert _open_assignees(engine, instance_id) == ["u_d", "v2", "v3"]  # 原办理人不再有待办
    assert "complete" in _task_of(engine, instance_id, "u_d").available_actions

    engine.task.complete(_task_of(engine, instance_id, "v2").id, actor="v2")
    engine.task.complete(_task_of(engine, instance_id, "u_d").id, actor="u_d")

    assert engine.runtime.get_instance(instance_id).state == "completed"  # 2 票达成阈值
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    assert (token.item_count, token.approve_count) == (3, 2)


def test_withdraw_cancels_all_mi_subprocess_children_and_rerun_recreates() -> None:
    """撤回 × 按数据展开的多实例子流程：在跑的子实例全部取消，重办后按新流程重起。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_mi_child")
        .start()
        .user_task("work", assignee="'u_worker'")
        .end()
        .connect("start", "work")
        .connect("work", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("sm_mi_parent")
        .start()
        .user_task("submit", assignee="'u1'")
        .call_activity("each", process_code="sm_mi_child", multi_instance={"items": ["assets"]})
        .end()
        .connect("start", "submit")
        .connect("submit", "each")
        .connect("each", "end")
        .build(variables=[ProcessVariable(name="assets", type="list")])
    )
    instance_id = engine.runtime.start_process(
        "sm_mi_parent",
        start_user="u0",
        variables={"assets": [{"code": "x"}, {"code": "y"}]},
    )

    def children():
        return [
            row
            for row in engine.history.instances(include_simulated=True)
            if row.parent_id == instance_id
        ]

    submit = _task_of(engine, instance_id, "u1")
    engine.task.complete(submit.id, actor="u1")
    first = children()
    assert len(first) == 2 and all(c.state == "running" for c in first)

    revived = engine.task.withdraw(submit.id, actor="u1")

    after_withdraw = children()
    assert [c.state for c in after_withdraw] == ["cancelled", "cancelled"]  # 全部取消
    assert (revived.activity_code, revived.assignee) == ("submit", "u1")
    assert _open_assignees(engine, instance_id) == ["u1"]

    engine.task.complete(revived.id, actor="u1")
    old_ids = {c.id for c in first}
    recreated = [c for c in children() if c.id not in old_ids]
    assert len(recreated) == 2 and all(c.state == "running" for c in recreated)  # 重办重起
    assert engine.runtime.get_instance(instance_id).state == "running"


def test_transfer_in_parallel_countersign_replaces_seat_and_all_votes_count() -> None:
    """并行会签（全票）里转办一席：新人顶替，三票齐了才通过。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_transfer_all")
        .start()
        .user_task(
            "cs", assignees=["'v1'", "'v2'", "'v3'"], multi_instance=MultiInstance(mode="parallel")
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_transfer_all", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    engine.task.transfer(v1_task.id, to_user="u_d", actor="v1")

    assert _open_assignees(engine, instance_id) == ["u_d", "v2", "v3"]
    engine.task.complete(_task_of(engine, instance_id, "v2").id, actor="v2")
    engine.task.complete(_task_of(engine, instance_id, "v3").id, actor="v3")
    assert engine.runtime.get_instance(instance_id).state == "running"  # 全票出口还差一票
    assert _open_assignees(engine, instance_id) == ["u_d"]

    engine.task.complete(_task_of(engine, instance_id, "u_d").id, actor="u_d")
    assert engine.runtime.get_instance(instance_id).state == "completed"
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    assert (token.item_count, token.approve_count) == (3, 3)


def test_consult_in_sequential_countersign_holds_current_seat_and_rotation_continues() -> None:
    """串行会签里当前席位发起咨询：只挂起这一席；交回后办结，轮转照常交给下一位。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_consult_seq")
        .start()
        .user_task(
            "cs", assignees=["'u1'", "'u2'"], multi_instance=MultiInstance(mode="sequential")
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_consult_seq", start_user="u0")
    u1_task = _task_of(engine, instance_id, "u1")
    consult = engine.task.consult(u1_task.id, ["u_c"], actor="u1")[0]

    assert _task_of(engine, instance_id, "u1").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(u1_task.id, actor="u1")

    engine.task.complete_consult(consult.id, actor="u_c")
    engine.task.complete(u1_task.id, actor="u1")
    assert _open_assignees(engine, instance_id) == ["u2"]  # 轮转不受咨询影响


def test_assist_in_threshold_countersign_does_not_block_or_add_votes() -> None:
    """阈值会签里发起协办：主任务不被挂起；协办不加票——两票照常达阈值。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_assist_threshold")
        .start()
        .user_task(
            "cs",
            assignees=["'v1'", "'v2'", "'v3'"],
            multi_instance=MultiInstance(mode="parallel", approve_exit="task.approve_count >= 2"),
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_assist_threshold", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    engine.task.assist(v1_task.id, ["u_h"], actor="v1")
    assert "complete" in _task_of(engine, instance_id, "v1").available_actions  # 不阻塞

    engine.task.complete(v1_task.id, actor="v1")
    engine.task.complete(_task_of(engine, instance_id, "v2").id, actor="v2")

    assert engine.runtime.get_instance(instance_id).state == "completed"  # 两票达阈值
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    assert (token.item_count, token.approve_count) == (3, 2)  # 协办没加票、没加应办数


def test_reject_cancels_running_mi_subprocess_children_and_returns_to_initiator() -> None:
    """驳回 × 多实例子流程：驳回把在跑的子实例全部取消，并退回发起人重办。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_reject_mi_child")
        .start()
        .user_task("w", assignee="'u_w'")
        .end()
        .connect("start", "w")
        .connect("w", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("sm_reject_mi")
        .start()
        .user_task("a", assignee="'u1'")
        .call_activity(
            "each", process_code="sm_reject_mi_child", multi_instance={"items": ["assets"]}
        )
        .user_task("join", assignee="'u_j'", advance_policy="all")
        .end()
        .connect("start", "a")
        .connect("start", "each")
        .connect("a", "join")
        .connect("each", "join")
        .connect("join", "end")
        .build(variables=[ProcessVariable(name="assets", type="list")])
    )
    instance_id = engine.runtime.start_process(
        "sm_reject_mi",
        start_user="u0",
        variables={"assets": [{"code": "x"}, {"code": "y"}]},
    )

    def children():
        return [
            row
            for row in engine.history.instances(include_simulated=True)
            if row.parent_id == instance_id
        ]

    assert [c.state for c in children()] == ["running", "running"]
    a_task = _task_of(engine, instance_id, "u1")
    engine.task.reject(a_task.id, actor="u1")

    assert [c.state for c in children()] == ["cancelled", "cancelled"]  # 全部取消
    assert _open_assignees(engine, instance_id) == ["u0"]  # 退回发起人重办
    open_task = engine.task.list_tasks(instance_id=instance_id)[0]
    assert open_task.activity_code == "start"


def test_transfer_inside_call_subprocess_works_like_any_task() -> None:
    """子实例里的任务照常转办：新人接手办完，父实例随之完成。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_sub_t_child")
        .start()
        .user_task("w", assignee="'u_w'")
        .end()
        .connect("start", "w")
        .connect("w", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("sm_sub_t_parent")
        .start()
        .call_activity("sub", process_code="sm_sub_t_child")
        .end()
        .connect("start", "sub")
        .connect("sub", "end")
        .build()
    )
    parent = engine.runtime.start_process("sm_sub_t_parent", start_user="u0")
    child_task = engine.task.list_tasks()[0]
    assert (child_task.activity_code, child_task.assignee) == ("w", "u_w")

    moved = engine.task.transfer(child_task.id, to_user="u_x", actor="u_w")

    assert sorted(t.assignee for t in engine.task.list_tasks()) == ["u_x"]
    engine.task.complete(moved.id, actor="u_x")
    assert engine.runtime.get_instance(parent).state == "completed"


def test_add_countersigner_inside_call_subprocess_adds_a_required_seat() -> None:
    """子实例里加签：加进来的人也占一票，必须都办完子实例才结束。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_sub_a_child")
        .start()
        .user_task("w", assignees=["'u1'"])
        .end()
        .connect("start", "w")
        .connect("w", "end")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("sm_sub_a_parent")
        .start()
        .call_activity("sub", process_code="sm_sub_a_child")
        .end()
        .connect("start", "sub")
        .connect("sub", "end")
        .build()
    )
    parent = engine.runtime.start_process("sm_sub_a_parent", start_user="u0")
    task = engine.task.list_tasks()[0]
    engine.task.add_countersigner(task.id, ["u2"], actor="u1")

    assert sorted(t.assignee for t in engine.task.list_tasks()) == ["u1", "u2"]
    engine.task.complete(
        next(t for t in engine.task.list_tasks() if t.assignee == "u1").id, actor="u1"
    )
    assert sorted(t.assignee for t in engine.task.list_tasks()) == ["u2"]  # 加签的人还要办
    engine.task.complete(
        next(t for t in engine.task.list_tasks() if t.assignee == "u2").id, actor="u2"
    )
    assert engine.runtime.get_instance(parent).state == "completed"


def test_consult_in_threshold_countersign_holds_only_that_seat() -> None:
    """阈值会签里发起咨询：只挂起发起人的那一席；其他人的票照常计入，达阈值即完成。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_consult_threshold")
        .start()
        .user_task(
            "cs",
            assignees=["'v1'", "'v2'", "'v3'"],
            multi_instance=MultiInstance(mode="parallel", approve_exit="task.approve_count >= 2"),
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_consult_threshold", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    consult = engine.task.consult(v1_task.id, ["u_c"], actor="v1")

    assert _task_of(engine, instance_id, "v1").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(v1_task.id, actor="v1")
    engine.task.complete(_task_of(engine, instance_id, "v2").id, actor="v2")  # 别人的票照常
    assert engine.runtime.get_instance(instance_id).state == "running"

    engine.task.complete_consult(consult[0].id, actor="u_c")
    engine.task.complete(v1_task.id, actor="v1")
    assert engine.runtime.get_instance(instance_id).state == "completed"  # 两票达阈值


def test_assist_in_parallel_countersign_does_not_block_or_add_votes() -> None:
    """全票并行会签里发起协办：不阻塞主任务、不加票——三票齐了才通过。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("sm_assist_parallel")
        .start()
        .user_task(
            "cs", assignees=["'v1'", "'v2'", "'v3'"], multi_instance=MultiInstance(mode="parallel")
        )
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    instance_id = engine.runtime.start_process("sm_assist_parallel", start_user="u0")
    v1_task = _task_of(engine, instance_id, "v1")
    engine.task.assist(v1_task.id, ["u_h"], actor="v1")
    assert "complete" in _task_of(engine, instance_id, "v1").available_actions  # 不阻塞

    for who in ("v1", "v2", "v3"):
        engine.task.complete(_task_of(engine, instance_id, who).id, actor=who)

    assert engine.runtime.get_instance(instance_id).state == "completed"
    token = next(t for t in engine.history.tokens(instance_id) if t.activity_code == "cs")
    assert (token.item_count, token.approve_count) == (3, 3)  # 协办没加票、没加应办数
