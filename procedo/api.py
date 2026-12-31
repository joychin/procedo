"""procedo.api：内核唯一公开门面（稳定 API 面）。

宿主、投影（cli）与插件（contrib，含 web 传输面及未来的 rest/mcp）一律经本门面
使用内核，禁止 import 内部深路径——由 import-linter 反向契约强制
（pyproject [tool.importlinter]「投影/插件只准走公开面」）。

约束（对 AI 与外部宿主同样生效）：
- 内核模块重排（重构刀）只准重排内部件，本门面的路径与符号名冻结；
- 新增符号须同步 tests/test_api_surface.py 快照（快照红=显式扩面）；
- 删除或改名符号为破坏性变更，走 major 版本。

API_VERSION：门面契约版本。增符号=minor（同步
快照即可，当前 2.0）；删/改名=major。
插件以 REQUIRES_PROCEDO_API 声明依赖的门面版本，兼容性测试按整数元组比较。
历史注记：排练三符号（start_rehearsal 等）与 ScenarioStore 于 2026-10-16 加入、
2026-10-18 文件化批移除，同处预发布窗口、从未对外发布，故该删除不升 major。
"""

from typing import Final

from procedo.clock import utc_now
from procedo.definitions.builder import FlowBuilder
from procedo.definitions.builtin import RouteMode

# 会从公开方法逃逸的错误族（宿主按纪律只能 from procedo.api import——修前
# EngineExecutionError/InputContractError/LockConflictError（唯一「可重试」
# 信号）等不在门面，宿主只能捕基类再解析消息文本；REST 插件自己靠类名字符串表绕）。
from procedo.definitions.contract import InputContractError
from procedo.definitions.definition import (
    FlowResponse,
    InvalidDefinitionData,
    ProcessDefinition,
    ProcessVariable,
    load_definition,
    load_definition_file,
)
from procedo.definitions.dry_run import simulate_route
from procedo.definitions.mermaid import export_mermaid
from procedo.definitions.node import FlowNode, MultiInstance
from procedo.definitions.semantic_diff import semantic_diff
from procedo.definitions.validator import (
    InvalidDefinition,
    IssueLevel,
    ValidateIssue,
    validate_definition,
)

# 公开方法的返回模型（宿主标注返回类型不再需要深路径 import——
# 投影纪律声明深路径不稳定）。
from procedo.definitions.versioning import VersionVerdict
from procedo.engine.commands.variable_actions import VariableChangeInfo

# 目录持久化实现：DB 版目录此前仓内仅 tests 可达，宿主
from procedo.engine.pipeline.config import EngineConfig
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.engine.pipeline.errors import (
    EngineExecutionError,
    NodeError,
    NoParticipantError,
    ParticipantCountMismatchError,
    ParticipantLimitError,
)
from procedo.engine.pipeline.ops import LockConflictError
from procedo.engine.services.history_service import HistoryService, Page
from procedo.engine.services.history_trace import TraceEntry
from procedo.engine.services.job_service import JobClaim, JobService, JobStateError
from procedo.engine.services.message_service import MessageService
from procedo.engine.services.repository_service import RepositoryService
from procedo.engine.services.runtime_service import RuntimeService
from procedo.engine.services.task_service import TaskService

# 模拟/场景：控制面与运行器（设计器与 CLI 同源；投影面只准经本门面）
from procedo.engine.simulation.scenario import ScenarioReport, parse_scenario, run_scenario
from procedo.engine.simulation.simulation import SimulationReport
from procedo.engine.simulation.simulation_controls import (
    SimulationControls,
    parse_controls,
)
from procedo.engine.simulation.simulation_runner import drive_simulation
from procedo.engine.withdraw.withdraw_strategies import WithdrawRebuildStrategy
from procedo.errors import (
    ConditionError,
    DefinitionConflictError,
    DefinitionError,
    DefinitionNotPublishedError,
    DefinitionRetiredError,
    DuplicateStartError,
    InstanceNotFoundError,
    InstanceStateError,
    InvocationNotSupportedError,
    NotFoundError,
    ProcedoError,
    SimulationFaultError,
    TaskNotAvailableError,
    UnknownHandler,
    UnknownNodeKind,
)

# 事件消费帮手与事件名枚举：outbox
# 只写不消费的现状下，宿主消费侧的至少一次分发 + 按 id 幂等去重参考实现；
# DomainEvent＝引擎自发事件全集（「枚举即全集」，按枚举编程
# 的订阅方入口上公开面）。
from procedo.events.consumer import IdempotentSink, OutboxConsumer
from procedo.events.domain import DomainEvent
from procedo.expr.catalog import (
    FunctionEntry,
    engine_functions,
    identifier_entries,
    port_function_entries,
    reserved_identifiers,
)
from procedo.expr.cel import FormulaError, evaluate_formula_value
from procedo.expr.conditions import evaluate_condition
from procedo.expr.context import expression_functions_of
from procedo.participants.org_directory import (
    CoreOrgDirectory,
    OrgConfigError,
    OrgDirectoryLike,
    RichOrgDirectory,
)

# 目录协议与实现：CoreOrgDirectory＝EngineConfig.org 的类型（内核四方法
# 最小面）；RichOrgDirectory＝丰富面（词汇函数消费）；OrgDirectoryLike＝
# Rich 的兼容别名。StaticOrgDirectory＝yaml 静态实现类。
# spi.ports 的同名四方法死协议已删除（与 OrgDirectoryLike 重复且零消费）
# ——公开面不再有同名歧义。
from procedo.participants.org_directory import OrgDirectory as StaticOrgDirectory
from procedo.persistence.savepoint import savepoint
from procedo.persistence.session_scope import active_session_for
from procedo.runtime.behavior import (
    InMemoryNodeContext,
    NodeBehavior,
    NodeContext,
    RebuildStrategy,
    WithdrawReason,
    WithdrawRebuildPlan,
)
from procedo.runtime.lifecycle import InstanceState, TokenState
from procedo.runtime.registry import NodeRegistry, create_registry
from procedo.spi.ports import (
    ExpressionFunction,
    ExpressionFunctions,
    FunctionSignature,
)

# 演练/模拟共用的任务步骤机件：CLI 演练台与模拟驱动器共用一份词表与分派
# （find_pending_task 定位待办 + dispatch_task_action 十动作分派）。
from procedo.tasks.action_steps import (
    KNOWN_TASK_ACTIONS,
    dispatch_task_action,
    find_pending_task,
)
from procedo.tasks.models import (
    AnticipateResult,
    EventInfo,
    FlowResult,
    InstanceInfo,
    InstanceResult,
    RouteDecisionInfo,
    TaskCompleteResult,
    TaskHistoryInfo,
    TaskInfo,
    TokenInfo,
)

API_VERSION: Final = "2.0"

__all__ = [
    "API_VERSION",
    "KNOWN_TASK_ACTIONS",
    "AnticipateResult",
    "ConditionError",
    "CoreOrgDirectory",
    "DefinitionConflictError",
    "DefinitionError",
    "DefinitionNotPublishedError",
    "DefinitionRetiredError",
    "DomainEvent",
    "DuplicateStartError",
    "EngineConfig",
    "EngineExecutionError",
    "EventInfo",
    "ExpressionFunction",
    "ExpressionFunctions",
    "FlowBuilder",
    "FlowNode",
    "FlowResponse",
    "FlowResult",
    "FormulaError",
    "FunctionEntry",
    "FunctionSignature",
    "HistoryService",
    "IdempotentSink",
    "InMemoryNodeContext",
    "InputContractError",
    "InstanceInfo",
    "InstanceNotFoundError",
    "InstanceResult",
    "InstanceState",
    "InstanceStateError",
    "InvalidDefinition",
    "InvalidDefinitionData",
    "InvocationNotSupportedError",
    "IssueLevel",
    "JobClaim",
    "JobService",
    "JobStateError",
    "LockConflictError",
    "MessageService",
    "MultiInstance",
    "NoParticipantError",
    "NodeBehavior",
    "NodeContext",
    "NodeError",
    "NodeRegistry",
    "NotFoundError",
    "OrgConfigError",
    "OrgDirectoryLike",
    "OutboxConsumer",
    "Page",
    "ParticipantCountMismatchError",
    "ParticipantLimitError",
    "ProcedoError",
    "ProcessDefinition",
    "ProcessEngine",
    "ProcessVariable",
    "RebuildStrategy",
    "RepositoryService",
    "RichOrgDirectory",
    "RouteDecisionInfo",
    "RouteMode",
    "RuntimeService",
    "ScenarioReport",
    "SimulationControls",
    "SimulationFaultError",
    "SimulationReport",
    "StaticOrgDirectory",
    "TaskCompleteResult",
    "TaskHistoryInfo",
    "TaskInfo",
    "TaskNotAvailableError",
    "TaskService",
    "TokenInfo",
    "TokenState",
    "TraceEntry",
    "UnknownHandler",
    "UnknownNodeKind",
    "ValidateIssue",
    "VariableChangeInfo",
    "VersionVerdict",
    "WithdrawReason",
    "WithdrawRebuildPlan",
    "WithdrawRebuildStrategy",
    "active_session_for",
    "create_registry",
    "dispatch_task_action",
    "drive_simulation",
    "engine_functions",
    "evaluate_condition",
    "evaluate_formula_value",
    "export_mermaid",
    "expression_functions_of",
    "find_pending_task",
    "identifier_entries",
    "load_definition",
    "load_definition_file",
    "parse_controls",
    "parse_scenario",
    "port_function_entries",
    "reserved_identifiers",
    "run_scenario",
    "savepoint",
    "semantic_diff",
    "simulate_route",
    "utc_now",
    "validate_definition",
]
