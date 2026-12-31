"""HTTP 错误映射单一来源：ProcedoError → 状态码 / 统一错误体。

REST /v2（``examples/rest`` 参考实现）与 hostkit（``contrib/hostkit``）共用同一张表——两处
各写一份必然漂移（参考实现曾把全部 ``ProcedoError`` 一律映射 409，与 SKILL 错误表
按类型分型不一致）。行为与错误体形状不变：REST 错误映射快照
（``tests/test_rest_error_mapping.py``）与路由表快照钉住。

只依赖 ``procedo.api`` 公开门面（投影/插件纪律，见 tests/test_projection_surface.py）。
"""

from __future__ import annotations

from typing import Any

from procedo.api import (
    ConditionError,
    DefinitionError,
    DuplicateStartError,
    InvalidDefinition,
    JobStateError,
    NotFoundError,
    ProcedoError,
    TaskNotAvailableError,
)

__all__ = [
    "error_payload",
    "http_status_for",
    "issue_payload",
    "problem_body",
    "status_of",
]

# isinstance 链优先；类名兜底表覆盖未在 procedo.api 导出的错误家族
# （不为错误映射扩公开面）。RestRequestError / RestConflictError 自身声明
# status，按类名兜底是双保险。
_STATUS_BY_NAME: dict[str, int] = {
    "InputContractError": 422,  # 变量写入校验拒绝（修前漏网全 500）
    "DefinitionConflictError": 409,  # 并发部署撞 (code, major, revision)——重试即幂等
    "LockConflictError": 409,
    "ParticipantCountMismatchError": 422,
    "ParticipantLimitError": 422,
    "FormulaError": 422,
    "RestRequestError": 422,
    "RestConflictError": 409,
}


def status_of(exc: ProcedoError) -> int:
    """ProcedoError → HTTP 状态码。"""
    declared = getattr(exc, "status", None)
    if isinstance(declared, int):
        return declared
    if isinstance(exc, NotFoundError):
        return 404
    if isinstance(exc, (TaskNotAvailableError, DuplicateStartError, JobStateError)):
        return 409
    if isinstance(exc, (DefinitionError, ConditionError)):
        return 422
    return _STATUS_BY_NAME.get(type(exc).__name__, 500)


def issue_payload(exc: InvalidDefinition) -> dict[str, Any]:
    """设计期校验失败 → 422 details（issues 逐条带规则编码与定位）。"""
    return {
        "issues": [
            {
                "level": str(issue.level),
                "rule": issue.rule,
                "message": issue.message,
                "node": issue.node,
                "flow": issue.flow,
            }
            for issue in exc.issues
        ]
    }


def error_payload(exc: ProcedoError) -> dict[str, Any]:
    """统一错误体 {"error": {code, message, details}}。"""
    details: dict[str, Any] = {}
    if isinstance(exc, InvalidDefinition):
        details.update(issue_payload(exc))
    return {"error": {"code": type(exc).__name__, "message": str(exc), "details": details}}


def http_status_for(exc: ProcedoError) -> int:
    """hostkit 面别名——与 ``status_of`` 同一实现，不做第二套映射。"""
    return status_of(exc)


def problem_body(exc: ProcedoError) -> dict[str, Any]:
    """hostkit 面别名——与 ``error_payload`` 同一实现。"""
    return error_payload(exc)
