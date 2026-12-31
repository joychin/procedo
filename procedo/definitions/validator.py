"""设计时校验器（编排器）：结构 / 可达性 / 条件分支 / 开始条件 / 参与者 / kind 注册。

校验本身不抛异常：返回 ``list[ValidateIssue]``，由调用方（CLI/发布服务）决定渲染与拦截；
存在 ERROR 级问题时禁止发布（``assert_valid``）。入参不是 ProcessDefinition 时抛
``InvalidDefinitionData`` 指路（详见 ``validate_definition``）。
规则实现拆至 validator_rules.py（结构类）、validator_conditions.py（条件/语义类）、
validator_references.py（变量引用细查）、validator_graph.py（图级 lint）、
validator_response.py（调用方式声明 × 流程响应契约）与 validator_error_handling.py
（on_error × 出错连线配对、赋值节点），入口函数与 issue 类型不变。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from procedo.definitions.validator_conditions import (
    check_condition_legality,
    check_node_semantics,
    check_start_on_message,
)
from procedo.definitions.validator_deadlines import check_deadlines
from procedo.definitions.validator_error_handling import check_error_handling
from procedo.definitions.validator_graph import check_graph_lints
from procedo.definitions.validator_references import check_variable_references
from procedo.definitions.validator_response import check_response_contract
from procedo.definitions.validator_rules import (
    check_advance_policy,
    check_branch_rules,
    check_node_fields,
    check_structure,
    check_variables_and_org,
    check_wait_nodes,
)
from procedo.definitions.validator_subprocess import check_call_activity
from procedo.errors import DefinitionError

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition
    from procedo.runtime.registry import NodeRegistry
    from procedo.spi.ports import ExpressionFunctions

__all__ = [
    "InvalidDefinition",
    "IssueLevel",
    "ValidateIssue",
    "assert_valid",
    "validate_definition",
]


class IssueLevel(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class ValidateIssue:
    """一条校验结果：level + 规则编码 + 定位（节点/连线）+ 说明。"""

    level: IssueLevel
    rule: str
    message: str
    node: str | None = None
    flow: str | None = None

    def __str__(self) -> str:
        where = f" 节点 {self.node}" if self.node else ""
        where += f" 连线 {self.flow}" if self.flow else ""
        return f"[{self.level.value}] {self.rule}{where}: {self.message}"


class InvalidDefinition(DefinitionError):
    """定义存在 ERROR 级校验问题。"""

    def __init__(self, issues: list[ValidateIssue]) -> None:
        self.issues = issues
        detail = "\n".join(f"  {issue}" for issue in issues)
        super().__init__(f"流程定义校验未通过（{len(issues)} 个错误）：\n{detail}")


def validate_definition(
    definition: ProcessDefinition,
    registry: NodeRegistry,
    *,
    org_configured: bool | None = None,
    expression_functions: ExpressionFunctions | None = None,
) -> list[ValidateIssue]:
    """执行全部设计时校验，返回问题列表（ERROR + WARNING）。

    入参形状守卫：``definition`` 必须是 ``ProcessDefinition``（``load_definition`` /
    ``load_definition_file`` 的返回值）。收到 dict 等其它类型时抛
    ``InvalidDefinitionData`` 指路——不把规则层深处的裸 ``AttributeError`` 漏给调用方。

    Args:
        org_configured: 调用方是否知道组织目录已配置。
            None＝未知（跳过组主体检查）；False＝确知未配置——图纸使用
            role:/org: 组主体时给 WARNING（不拦发布，后果＝组待办无人能认领）。
        expression_functions: CEL 自定义函数注册表。
            None＝未配置——公式调用的非内建函数仅 WARNING（无法静态核对）；
            提供时未注册/参数个数不符为 ERROR。
    """
    from procedo.definitions.definition import InvalidDefinitionData, ProcessDefinition

    if not isinstance(definition, ProcessDefinition):
        raise InvalidDefinitionData(
            "validate_definition 期望 ProcessDefinition（load_definition / load_definition_file "
            f"的返回值），收到 {type(definition).__name__}——若是 JSON 规格请先 "
            "load_definition(spec, registry)；若已有 ProcessDefinition 请直接传对象，"
            "不要先 model_dump()"
        )

    issues: list[ValidateIssue] = []

    def error(rule: str, message: str, **where: str) -> None:
        issues.append(ValidateIssue(IssueLevel.ERROR, rule, message, **where))

    def warning(rule: str, message: str, **where: str) -> None:
        issues.append(ValidateIssue(IssueLevel.WARNING, rule, message, **where))

    check_variables_and_org(definition, error, warning, org_configured=org_configured)
    check_structure(definition, registry, error, warning)
    check_node_fields(definition, registry, warning)
    check_graph_lints(definition, warning)
    check_branch_rules(definition, error, warning)
    check_error_handling(definition, error, warning)
    check_call_activity(definition, error, warning)
    check_advance_policy(definition, warning)
    check_deadlines(definition, error, warning)
    check_node_semantics(definition, error, warning)
    check_wait_nodes(definition, error)
    check_condition_legality(definition, error, warning)
    check_variable_references(definition, error, warning, expression_functions=expression_functions)
    check_start_on_message(definition, error, warning, expression_functions=expression_functions)
    check_response_contract(definition, error, warning)

    return issues


def assert_valid(definition: ProcessDefinition, registry: NodeRegistry) -> None:
    """存在 ERROR 级问题时抛 InvalidDefinition（发布前调用）。"""
    issues = [
        issue
        for issue in validate_definition(definition, registry)
        if issue.level == IssueLevel.ERROR
    ]
    if issues:
        raise InvalidDefinition(issues)
