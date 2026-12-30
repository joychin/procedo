"""公共异常体系。

层级：ProcedoError →（DefinitionError | ConditionError | RuntimeError 家族）。
设计时错误携带定位信息（节点/连线编码），便于校验器与 CLI 汇报。
"""

from __future__ import annotations


class ProcedoError(Exception):
    """procedo 所有异常的基类。"""


class DefinitionError(ProcedoError):
    """流程定义相关错误（加载、解析、校验）。"""


class UnknownNodeKind(DefinitionError):
    """模板引用了未注册的节点 kind。"""

    def __init__(self, kind: str, known_kinds: tuple[str, ...] | None = None) -> None:
        self.kind = kind
        hint = f"，已注册：{', '.join(known_kinds)}" if known_kinds else ""
        super().__init__(f"未注册的节点类型 kind={kind!r}{hint}")


class UnknownHandler(ProcedoError):
    """HandlerRegistry 中不存在该处理器名。"""

    def __init__(self, handler: str, known_handlers: tuple[str, ...] | None = None) -> None:
        self.handler = handler
        hint = f"，已注册：{', '.join(known_handlers)}" if known_handlers else ""
        super().__init__(f"未注册的处理器 handler={handler!r}{hint}")


class ConditionError(ProcedoError):
    """条件求值错误（CEL 公式的语法/护栏/求值错，见 expr.cel.FormulaError）。"""


class NotFoundError(ProcedoError):
    """目标对象不存在。"""


class DefinitionNotPublishedError(NotFoundError):
    """流程定义未发布（或版本不存在）。"""


class InstanceNotFoundError(NotFoundError):
    """流程实例不存在。"""


class TaskNotAvailableError(ProcedoError):
    """任务不存在、已完成或不属于当前状态。"""


class InstanceStateError(ProcedoError):
    """实例/故障单当前状态不允许该操作（REST 映射 409 冲突语义）。

    例：孤儿故障单（首节点失败、实例未落库）走 skip；对 paused/终态实例
    resolve resume。修前这些路径抛裸 ProcedoError/assert 落 500（review T4）。
    """

    status = 409


class DefinitionConflictError(ProcedoError):
    """并发部署撞 (code, major, revision) 唯一索引——重试即幂等（内容相同返回
    identical_to verdict）。REST 映射 409（修前裸 IntegrityError → 未映射 500）。"""


class DuplicateStartError(ProcedoError):
    """启动幂等键冲突（reuse=reject 撞已有实例）。"""


class DefinitionRetiredError(DefinitionNotPublishedError):
    """定义已 retired，不接新实例。"""


class InvocationNotSupportedError(ProcedoError):
    """调用方式与流程声明不符（定义 ``invocation="async"`` 却请求同步调用）。

    REST 映射 422：请求与流程契约冲突，改请求（去掉 sync）或改定义即可修。
    """

    status = 422


class SimulationFaultError(ProcedoError):
    """模拟在启动阶段就撞上未处置的节点故障（典型：桩故障注入打到没声明
    ``on_error`` 的节点）。

    启动命令整笔回滚、模拟实例不落库（模拟实例不落故障单）——出不了报告，
    只能把事实报给调用方。REST 映射 422：改图纸（给出错处理）或改注入即可修。
    """

    status = 422
