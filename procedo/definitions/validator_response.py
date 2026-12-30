"""流程响应契约与调用方式校验（validator 编排件的规则组四）。

三组规则（设计时两组 + 部署期一组）：

- ``invocation.sync.*``：``invocation="sync"`` 是**承诺**——流程必须能在启动命令内
  跑完（同步调用才拿得到结果）。含人工任务/等待节点即不可能，设计期 ERROR；
  子流程的可同步性设计期不可知（目标定义可能尚未发布），**部署期**核验
  （validator_deploy.check_sync_subprocesses：解析目标定义，逐层查到阻塞节点）。
- ``check_sync_subprocesses``（部署期，validator_deploy 调用）：解析 ``sync`` 流程调用的
  子流程定义，逐层核到阻塞节点——设计期拿不到目标定义，这一层查库；
- ``response.*``：``response.mappings`` 的表达式合法性/引用检查走全位点单轨
  （iter_expression_positions kind=response——空公式/过长/语法错/未声明变量/
  未注册函数/保留词位点，规则名 ``response.*``）；``response.data_schema`` 本身
  必须是合法 JSON Schema（运行期用它校验输出，坏 schema 是图纸缺陷）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from procedo.definitions.builtin import KIND_CALL_ACTIVITY, KIND_USER_TASK, KIND_WAIT

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.definition import ProcessDefinition

__all__ = [
    "BLOCKING_KINDS",
    "blocking_nodes",
    "check_response_contract",
    "check_sync_subprocesses",
]

IssueFn = Callable[..., None]

# 同步调用下无法在启动命令内跑完的节点：人工任务等办理、等待节点等消息/到时
BLOCKING_KINDS = frozenset({KIND_USER_TASK, KIND_WAIT})


def blocking_nodes(definition: ProcessDefinition) -> list[Any]:
    """流程里会让同步调用「跑不完」的节点（人工任务/等待）。"""
    return [node for node in definition.nodes if node.kind in BLOCKING_KINDS]


def check_response_contract(
    definition: ProcessDefinition,
    error: IssueFn,
    warning: IssueFn,
) -> None:
    """调用方式声明 × 响应契约（mappings 表达式位由 conditions/references 规则组覆盖）。"""
    if definition.invocation == "sync":
        for node in blocking_nodes(definition):
            error(
                "invocation.sync.blocking_node",
                f"流程声明 invocation=sync（承诺启动命令内跑完），但含 "
                f"{node.kind} 节点——人工任务/等待无法同步返回结果；"
                "去掉 sync 声明（改 auto）或移除该节点",
                node=node.code,
            )
        for node in definition.nodes:
            if node.kind == KIND_CALL_ACTIVITY:
                warning(
                    "invocation.sync.subprocess",
                    "同步流程调用子流程：子流程的可同步性在部署期核验"
                    "（目标须已发布且不含人工任务/等待）",
                    node=node.code,
                )
    response = definition.response
    if response is None or response.data_schema is None:
        return
    try:
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(response.data_schema)
    except Exception as exc:  # SchemaError（含非 dict 形状）
        error("response.schema.invalid", f"response.data_schema 不是合法 JSON Schema：{exc}")


def check_sync_subprocesses(definition: ProcessDefinition, session: Session, issue: Any) -> None:
    """invocation=sync 的流程：子流程必须可同步——已发布、不声明 async、
    不含人工任务/等待（逐层核到，环引用按 code 去重）。

    只看 content JSON 的结构（顶层 invocation + nodes[].kind），不经 pydantic
    装载——本层拿不到 registry，且判定只需要这两个字段。目标未发布 → WARNING
    （binding=latest 允许先父后子；strict 升 ERROR）。
    """
    import json

    from sqlalchemy import select

    from procedo.definitions.validator import IssueLevel  # 局部导入防环（validator 编排本模块）
    from procedo.persistence.orm import ProcessDefinitionRow

    def latest_content(code: str) -> dict[str, Any] | None:
        content = session.scalars(
            select(ProcessDefinitionRow.content)
            .where(ProcessDefinitionRow.code == code, ProcessDefinitionRow.status == "published")
            .order_by(ProcessDefinitionRow.major.desc(), ProcessDefinitionRow.revision.desc())
            .limit(1)
        ).first()
        if content is None:
            return None
        try:
            loaded = json.loads(content)
        except (TypeError, ValueError):
            return {}
        return loaded if isinstance(loaded, dict) else {}

    def verify(code: str, where: str, seen: set[str]) -> None:
        if code in seen:
            return
        seen.add(code)
        content = latest_content(code)
        if content is None:
            issue(
                IssueLevel.WARNING,
                "invocation.sync.subprocess_unpublished",
                f"同步流程调用的子流程 {code!r} 尚未发布，可同步性无法核验"
                "（先发子后发父；运行期解析最新 published）",
                where,
            )
            return
        if content.get("invocation") == "async":
            issue(
                IssueLevel.ERROR,
                "invocation.sync.subprocess_async",
                f"子流程 {code!r} 声明只接异步调用（invocation=async）——同步流程等不到它的结果",
                where,
            )
        nodes = [n for n in content.get("nodes", []) if isinstance(n, dict)]
        for node in nodes:
            if node.get("kind") in BLOCKING_KINDS:
                issue(
                    IssueLevel.ERROR,
                    "invocation.sync.subprocess_blocking",
                    f"子流程 {code!r} 含 {node.get('kind')} 节点 {node.get('code')!r}"
                    "——同步流程无法在启动命令内跑完",
                    where,
                )
        for node in nodes:
            target = node.get("process_code") if node.get("kind") == KIND_CALL_ACTIVITY else None
            if target:
                verify(str(target), where, seen)

    seen: set[str] = {definition.code}
    for node in definition.nodes:
        if node.kind == KIND_CALL_ACTIVITY:
            target = getattr(node, "process_code", "") or ""
            if target:
                verify(target, node.code, seen)
