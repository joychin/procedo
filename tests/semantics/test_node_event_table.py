"""节点 × 发生了什么（2027-01-01 方法论第一批·第三张表）。

9 种节点，各自会发生的事件逐格登记处置：有测试就引用测试文件（相对 tests/ 的路径），
没有就标「还没探」并列进 UNTRIED。目标是让「还没探」的格子可见、可数。

本表盘点结论（2027-01-01）：40 个事件点全部有测试守着；其中「等待节点 × 实例取消」是本次盘点
发现「还没探」后补上的（test_wait_node.py::test_cancel_process_closes_wait_subscription_and_job）。
"""

from __future__ import annotations

from pathlib import Path

TESTS_DIR = Path(__file__).parent.parent

NODES = (
    "start",
    "end",
    "user_task",
    "service_task",
    "call_activity",
    "cc_task",
    "branch",
    "assign",
    "wait",
)

# (节点, 发生了什么, 守它的测试文件；相对 tests/)
COVERED: list[tuple[str, str, str]] = [
    ("start", "进入（发起实例）", "pilot/test_pilot_leave.py"),
    ("start", "消息启动（定格防重、撤回不作废）", "semantics/test_message_start.py"),
    ("start", "驳回后重报（发起人收到重办任务）", "pilot/test_pilot_purchase.py"),
    ("end", "全部分支结束后实例才完成", "semantics/test_delta_batch2.py"),
    ("user_task", "进入（生成待办）", "pilot/test_pilot_leave.py"),
    ("user_task", "认领 / 取消认领", "semantics/test_candidate_claim.py"),
    ("user_task", "办结 / 驳回", "pilot/test_pilot_leave.py"),
    ("user_task", "超时预警 / 改派 / 自动通过", "semantics/test_deadlines.py"),
    ("user_task", "实例暂停时被拦", "semantics/test_pause_terminate.py"),
    ("user_task", "被上游撤回（通知 / 重跑）", "semantics/test_withdraw_replay_guard.py"),
    ("user_task", "被上游驳回（退回复办）", "semantics/test_branch_reject.py"),
    ("service_task", "进入调用 handler", "semantics/test_service_task_retry.py"),
    ("service_task", "失败挂起（故障单）", "semantics/test_incident_state_guards.py"),
    ("service_task", "出错分支（继续 / 改走）", "semantics/test_error_exit_priority.py"),
    ("service_task", "重试（次数 / 原子性 / 错误类型）", "semantics/test_service_task_retry.py"),
    ("service_task", "随级联取消", "semantics/test_terminate_cascade.py"),
    ("call_activity", "启动子实例", "suite/test_construct_subprocess.py"),
    ("call_activity", "等 / 不等子实例", "semantics/test_subprocess_sync_async.py"),
    ("call_activity", "子实例完成回填（输出映射）", "suite/test_construct_subprocess.py"),
    ("call_activity", "独立子实例不随父级联", "semantics/test_subprocess_sync_async.py"),
    ("call_activity", "取消级联子实例（撤回 / 驳回）", "semantics/test_withdraw_child_cascade.py"),
    ("cc_task", "进入发传阅件", "semantics/test_m3_task_ops.py"),
    ("cc_task", "收件人标记已读（暂停时也拦）", "semantics/test_refusal_matrix.py"),
    ("cc_task", "上游撤回后重跑再发", "semantics/test_withdraw_replay_guard.py"),
    ("branch", "条件选线 / 默认线", "suite/test_construct_branch.py"),
    ("branch", "并行 fork", "semantics/test_delta_batch2.py"),
    ("assign", "进入赋值", "semantics/test_assign_node.py"),
    ("wait", "进入订阅 / 消息匹配推进", "semantics/test_wait_node.py"),
    ("wait", "消息先到（缓冲，进入时即消费）", "semantics/test_wait_node.py"),
    ("wait", "重复消息只消费一次", "semantics/test_wait_node.py"),
    ("wait", "无订阅者不缓冲", "semantics/test_wait_node.py"),
    ("wait", "纯等待计时推进", "semantics/test_wait_node.py"),
    ("wait", "超时先到、迟到消息不复活", "semantics/test_wait_node.py"),
    ("wait", "消息先到、定时器跳过", "semantics/test_wait_node.py"),
    ("wait", "暂停冻结定时器 / 恢复补消费", "semantics/test_wait_node.py"),
    ("wait", "终止关闭订阅与定时器", "semantics/test_wait_node.py"),
    ("wait", "循环回到等待节点重新订阅", "semantics/test_wait_node.py"),
    ("wait", "上游撤回：旧订阅作废、新轮次可再收", "semantics/test_withdraw_replay_guard.py"),
    ("wait", "回调内容违反契约 → 故障单", "semantics/test_wait_node.py"),
    ("wait", "实例取消时订阅与定时任务作废", "semantics/test_wait_node.py"),
]

UNTRIED: frozenset[tuple[str, str]] = frozenset()


def test_node_event_table_covers_every_node() -> None:
    """9 种节点每种都至少有一个事件点登记在表里，不能整个节点缺表。"""
    listed = {node for node, _, _ in COVERED} | {node for node, _ in UNTRIED}
    assert listed == set(NODES)


def test_node_event_table_cells_are_unique_and_untried_is_deliberate() -> None:
    """同一格不能登记两次；「还没探」的集合要人改代码才能变。"""
    cells = [(node, aspect) for node, aspect, _ in COVERED]
    assert len(cells) == len(set(cells)), "同一格子登记了两次"
    assert len(COVERED) == 40
    assert len(UNTRIED) == 0, "还没探的事件点变了：请同步更新本清单并说明"


def test_node_event_table_cited_files_exist() -> None:
    """表里引用的测试文件必须真实存在——防止改名后表还在引用旧文件。"""
    for _, _, ref in COVERED:
        path = TESTS_DIR / ref.split("::")[0]
        assert path.exists(), f"引用的测试文件不存在：{ref}"
