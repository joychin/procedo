"""定义校验面（RepositoryService 的校验方法 Mixin）。

设计时校验（validate）与部署期校验预演（validate_deploy_preview，编辑期前移）
都在这里：前者不落库，后者只读会话跑 L3+L4，同样不落库。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from procedo.definitions.definition import ProcessDefinition
from procedo.definitions.validator import (
    InvalidDefinition,
    IssueLevel,
    ValidateIssue,
    validate_definition,
)

if TYPE_CHECKING:
    from procedo.engine.pipeline.engine import ProcessEngine

__all__ = ["RepositoryValidationMixin"]


class RepositoryValidationMixin:
    """RepositoryService 的校验方法组（宿主类提供 _engine 属性）。"""

    _engine: ProcessEngine

    def validate(self, definition: ProcessDefinition) -> list[ValidateIssue]:
        """设计时校验（不落库；组主体×目录、CEL 函数注册表联动）。"""
        return self._design_time_issues(definition)

    def pre_deploy_issues(self, definition: ProcessDefinition) -> list[ValidateIssue]:
        """发布前全量校验（设计时 + 部署期 L3/L4，不落库）。

        REST「只校验不发布」端点与 deploy 响应 warnings 共用——与 deploy
        事务内两道校验同入参同严格度（目录配置/表达式函数注册表/
        strict_deploy_validation 全部联动），发布时会看到的判定一次看全。
        两层都报的同一条（部署期对个别规则做双保险，如子流程旧键拒绝）
        只保留一份，保持首次出现顺序。
        """
        merged = [*self.validate(definition), *self.validate_deploy_preview(definition)]
        return list(dict.fromkeys(merged))

    def assert_deployable(self, definition: ProcessDefinition) -> None:
        """deploy 前置：设计期 ERROR 即抛 InvalidDefinition——与 validate() 同入参。

        只传节点注册表时，未注册函数/参数个数不符退化为 WARNING 放行，运行期
        才挂起并留孤儿故障单（REST 与
        MCP 的 deploy 都曾把这类定义发布成功）。
        """
        blocking = [
            issue
            for issue in self._design_time_issues(definition)
            if issue.level == IssueLevel.ERROR
        ]
        if blocking:
            raise InvalidDefinition(blocking)

    def _design_time_issues(self, definition: ProcessDefinition) -> list[ValidateIssue]:
        """设计期校验的引擎联动入参单源（validate / deploy 共用，防两处漂移）。"""
        return validate_definition(
            definition,
            self._engine.config.node_registry,
            org_configured=self._engine.config.org is not None,
            expression_functions=self._engine.config.expression_functions,
        )

    def validate_deploy_preview(self, definition: ProcessDefinition) -> list[ValidateIssue]:
        """部署期校验预演（编辑期前移）：L3 引用完整性 + L4 目录实体存在性。

        只读、不落库；严格度随 ``EngineConfig.strict_deploy_validation``（缺省
        全部 WARNING——设计器把它们当「发布时会出现的提醒」呈现，不当错误拦编辑）。
        """

        def _command(ctx: Any) -> list[ValidateIssue]:
            from procedo.definitions.validator_deploy import check_deploy_references

            hook = getattr(self._engine.config.org, "subject_exists", None) or getattr(
                self._engine.config.org, "user_exists", None
            )
            issues = check_deploy_references(
                definition,
                session=ctx.session,
                handlers=self._engine.handlers.names(),
                subject_exists=hook if callable(hook) else None,
                strict=self._engine.config.strict_deploy_validation,
            )
            return list(issues)

        return self._engine.execute(_command)
