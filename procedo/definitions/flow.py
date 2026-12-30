"""连线（SequenceFlow）与路由条件模型。

条件单轨化：``condition`` 直接存 CEL 公式字符串
（expr/cel.py 求值；原结构化条件组 groups 已退役——零兼容，存量已迁移）。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from procedo.definitions.node import HandlerRef

__all__ = [
    "ERROR_TRIGGER",
    "MAX_FORMULA_LENGTH",
    "SequenceFlow",
]

MAX_FORMULA_LENGTH = 2048  # CEL 公式 2KB 上限

# 出错触发连线：源节点出错（on_error=route）时才参与路由——正常完成时不可见
ERROR_TRIGGER: Literal["error"] = "error"


class SequenceFlow(BaseModel):
    """流程图的边：source → target，可带 CEL 公式条件、默认标记与 on_take 钩子。

    ``trigger="error"`` 是出错连线：只在源节点出错并被接住时参与 ``first_match``
    路由——先按声明顺序求值条件出错连线的 ``condition``（可用 ``error.code`` /
    ``error.message``），命中即取第一条为真者；全部未命中时才走无条件兜底边
    （与无条件边的声明位置无关）。正常路由只见普通连线（``normal_outgoing``）。
    """

    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    name: str = ""
    is_default: bool = False
    condition: str | None = None
    on_take: HandlerRef | None = None
    trigger: Literal["error"] | None = None

    def is_error(self) -> bool:
        return self.trigger == ERROR_TRIGGER

    def flow_code(self) -> str:
        """连线编码：显式无编码时按 source→target 推导。"""
        return f"{self.source}->{self.target}"
