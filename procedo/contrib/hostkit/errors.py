"""错误 → HTTP 映射：与 REST /v2 共用同一张表（``contrib/_http_errors``）。

此处只是 hostkit 面的再导出——**不做第二套映射**（两份表必然漂移，参考实现
「全部 ProcedoError 一律 409」就是这么来的）。
"""

from __future__ import annotations

from procedo.contrib._http_errors import (
    error_payload,
    http_status_for,
    problem_body,
    status_of,
)

__all__ = ["error_payload", "http_status_for", "problem_body", "status_of"]
