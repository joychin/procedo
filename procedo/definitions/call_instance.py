"""多实例子流程配置。

Zeebe inputCollection/outputCollection 契约，两种展开来源二选一：

- ``subjects``（按人展开）：逐个解析取人表达式＝每人一个子实例，输入映射位注入 ``subject``；
- ``items``（按数据展开）：逐条求值 CEL 表达式（每个须返回数组，按书写顺序拼接）＝每条数据
  一个子流程，输入映射位注入 ``item``（当前这一条）与 ``index``（序号，从 0 起）——
  「清单长度不固定，但每一条都要走同一套步骤（可含审批/等待）」。

两种来源共用展开、汇聚、聚合机制：输出按 index 对齐聚合（未写 null 占位）；
空集合＝节点立即完成（等价 skip）；completion 只做「提前收工」，不做失败机制。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["CallInstanceConfig"]


class CallInstanceConfig(BaseModel):
    """call_activity.multi_instance。"""

    model_config = ConfigDict(extra="forbid")

    # 按人展开：取人表达式（CEL，复用 resolver：查无传播/上限护栏）；每人一个子实例
    subjects: list[str] = Field(default_factory=list)
    # 按数据展开：CEL 表达式列表，每个须返回数组，按书写顺序拼接；数据不去重
    items: list[str] = Field(default_factory=list)
    # "all"（缺省＝全员结算）| CEL 布尔公式（注入 child_total/child_completed/child_failed）
    completion: str = "all"
    # collect＝index 对齐聚合 list（缺省）/ merge＝逐子覆写（仅限单子，validator 拦 MI+merge）
    output_mode: str = "collect"

    @property
    def by_data(self) -> bool:
        """展开来源是数据（``items`` 非空）；validator 保证与 ``subjects`` 恰配其一。"""
        return bool(self.items)
