"""service 节点：重试 × 错误类型 × 出错策略（2027-01-01 方法论第一批·第四张表）。

把 service 节点的出错处理盘成一张判定表：重试怎么配、处理器抛什么错误、耗尽后走哪条策略，
逐个组合登记引用测试，并机械校验引用的测试文件真实存在（防止引用腐烂）。

盘点结论（2027-01-01）：14 个组合全部有测试守着，没有「还没探」的格子。
"""

from __future__ import annotations

from pathlib import Path

TESTS_DIR = Path(__file__).parent.parent

# (轴, 情形, 引用的测试；相对 tests/)
ROWS: list[tuple[str, str, str]] = [
    # —— 重试 ——
    ("重试", "未配置重试：只调一次", "semantics/test_service_task_retry.py"),
    ("重试", "第 1..N-1 次失败后成功：流程照常跑完", "semantics/test_service_task_retry.py"),
    ("重试", "重试期间同一事务：失败尝试的写入全部回滚", "semantics/test_service_task_retry.py"),
    ("重试", "退避不推进引擎时钟", "semantics/test_service_task_retry.py"),
    ("重试", "单次退避有上限", "semantics/test_service_task_retry.py"),
    ("重试", "模拟试跑不重试", "semantics/test_service_task_retry.py"),
    ("重试", "重试策略形状校验（非法配置拒绝）", "semantics/test_service_task_retry.py"),
    # —— 错误类型 ——
    (
        "错误类型",
        "耗尽 + 引擎错误族：保留类型与码，出错连线按码分流",
        "semantics/test_service_task_retry.py",
    ),
    (
        "错误类型",
        "耗尽 + 引擎错误族：error_mappings 按码回填变量",
        "semantics/test_service_task_retry.py",
    ),
    (
        "错误类型",
        "耗尽 + 普通异常：包成引擎错误并写明重试次数",
        "semantics/test_service_task_retry.py",
    ),
    # —— 出错策略 ——
    ("出错策略", "耗尽 + fail（默认）：挂起实例并开故障单", "semantics/test_service_task_retry.py"),
    (
        "出错策略",
        "耗尽 + continue：继续主流程，失败尝试写入一条不留",
        "semantics/test_service_task_retry.py",
    ),
    ("出错策略", "耗尽 + route：走出错连线", "semantics/test_service_task_retry.py"),
    (
        "出错策略",
        "出错连线优先级：条件线优先、无条件线兜底",
        "semantics/test_error_exit_priority.py",
    ),
    # —— 故障单处置 ——
    (
        "故障单",
        "resume / retry / skip / cancel / fail 五种处置",
        "semantics/test_incident_resolution.py",
    ),
    ("故障单", "终态实例上的故障单处置被拒", "semantics/test_incident_state_guards.py"),
]

UNTRIED: frozenset[str] = frozenset()


def test_service_policy_table_covers_every_axis() -> None:
    """三根轴（重试 / 错误类型 / 出错策略）都要有登记，外加故障单处置。"""
    axes = {axis for axis, _, _ in ROWS}
    assert axes == {"重试", "错误类型", "出错策略", "故障单"}
    assert len(ROWS) == 16
    assert len(UNTRIED) == 0, "还没探的组合变了：请同步更新本清单并说明"


def test_cited_test_files_exist() -> None:
    """表里引用的测试文件必须真实存在——防止改名后表还在引用旧文件。"""
    for _, _, ref in ROWS:
        path = TESTS_DIR / ref.split("::")[0]
        assert path.exists(), f"引用的测试文件不存在：{ref}"
