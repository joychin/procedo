"""内置节点类型：与自定义类型走同一注册机制（dogfooding，边界 G4）。

内置 kind：start/end/user_task/service_task/call_activity/cc_task/branch/wait/assign
（wait 定义在 wait_node.py，本文件挂 300 行红线拆出）。

用户词汇（对齐现代工作流产品，无「网关」）：
- 条件分支（branch）：出边挂条件，route_mode 决定匹配方式；
- 同时进行：任意节点多条无条件出边即并行，无需专门节点；
- 开始条件（advance_policy）：多条入边 any/all；汇聚语义在目标节点上；
- 出错处理（on_error）：service_task/call_activity 出错时 continue（忽略继续）
  或 route（走出错连线 trigger=error）——缺省 fail（挂起+故障单）。
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from procedo.definitions.call_instance import CallInstanceConfig
from procedo.definitions.node import (
    FlowNode,
    MultiInstance,
    RetryPolicy,
    TaskDeadline,
    TimeoutPolicy,
)
from procedo.definitions.wait_node import (
    KIND_WAIT,
    WaitMessage,
    WaitSpec,
    WaitTimeout,
    register_wait_node,
)

if TYPE_CHECKING:
    from procedo.runtime.registry import NodeRegistry

__all__ = [
    "KIND_ASSIGN",
    "KIND_BRANCH",
    "KIND_CALL_ACTIVITY",
    "KIND_CC_TASK",
    "KIND_END",
    "KIND_SERVICE_TASK",
    "KIND_START",
    "KIND_USER_TASK",
    "KIND_WAIT",
    "AssignSpec",
    "BranchSpec",
    "CallActivitySpec",
    "CcTaskSpec",
    "EndSpec",
    "OnError",
    "RouteMode",
    "ServiceTaskSpec",
    "StartSpec",
    "UserTaskSpec",
    "WaitMessage",
    "WaitSpec",
    "WaitTimeout",
    "register_builtin_nodes",
]

KIND_START: Literal["start"] = "start"
KIND_END: Literal["end"] = "end"
KIND_USER_TASK: Literal["user_task"] = "user_task"
KIND_SERVICE_TASK: Literal["service_task"] = "service_task"
KIND_CALL_ACTIVITY: Literal["call_activity"] = "call_activity"
KIND_CC_TASK: Literal["cc_task"] = "cc_task"
KIND_BRANCH: Literal["branch"] = "branch"
KIND_ASSIGN: Literal["assign"] = "assign"

# 出错处置：fail＝缺省，技术故障整笔回滚+挂起+故障单；continue＝节点出错段回滚后
# 照常完结、走普通出边（节点等于没做成）；route＝走出错连线（trigger=error）。
OnError = Literal["fail", "continue", "route"]


class RouteMode(StrEnum):
    """条件分支的匹配方式（分支侧语义；汇聚侧见 FlowNode.advance_policy）。

    - FIRST_MATCH 命中即走：按出边顺序取第一条条件为真者；全不中走默认边。
    - ALL_MATCH 命中的都走：条件为真的边全部激活（行业原生语义）；皆空走默认边。
    """

    FIRST_MATCH = "first_match"
    ALL_MATCH = "all_match"


class StartSpec(FlowNode):
    kind: Literal["start"] = KIND_START


class EndSpec(FlowNode):
    """结束节点：进入即完成实例。

    业务结果三元组进结果信封 ``FlowResult``（落实例 result 列）：``outcome``
    是**业务**成败（流程照常落 completed——与引擎级 failed 状态分开：业务
    被拒不该触发运维告警）；``response_code``/``response_message`` 覆盖流程级
    默认响应码/描述（字面量；空＝用默认：success→"0"/"success"、
    failure→"1"/"failure"）。多个结束节点各自表达不同业务出口。
    """

    kind: Literal["end"] = KIND_END
    outcome: Literal["success", "failure"] = "success"
    response_code: str = ""
    response_message: str = ""


class BranchSpec(FlowNode):
    """条件分支：纯路由锚点（无副作用），出边挂条件。

    存在价值：决策落点（审计日志）、静态校验锚点、AI 安全操作对象。
    并行分流不需要本节点——多条无条件出边即同时进行。
    """

    kind: Literal["branch"] = KIND_BRANCH
    route_mode: RouteMode = RouteMode.FIRST_MATCH


class UserTaskSpec(FlowNode):
    """人工审批节点。四个取人字段每项为 CEL 表达式（位点统一）：
    字面人写 ``'u_a'``，发起人为保留标识符 ``initiator``，取人函数如
    ``manager_of(initiator)``（词汇经 EngineConfig.expression_functions 注册）。

    候选槽（candidate_users/candidate_groups）额外接受组与混合集：返回 ``groups``
    时**保留引用不展开**（认领时按目录判归属——明天入组的人能认领明天的待办），
    返回 ``mixed`` 时人落候选名单、组引用落名单（运行期同一列表混存）。
    """

    kind: Literal["user_task"] = KIND_USER_TASK
    assignee: str | None = None
    assignees: list[str] = Field(default_factory=list)
    candidate_users: list[str] = Field(
        default_factory=list,
        description="候选公式：如 'u_a' 或 users_with_role('finance')（求值出的人可认领）",
    )
    candidate_groups: list[str] = Field(
        default_factory=list,
        description="候选组公式：如 'role:finance' 或 'org:d_eng'（认领时按目录判归属）",
    )
    multi_instance: MultiInstance | None = None
    reject_target: str | None = None
    # —— 参与者策略：命中者自动通过（auto_pass 历史并计入同意数）——
    auto_pass_originator: bool = False
    auto_pass_previous: bool = False
    auto_pass_participated: bool = False
    # 发起人席位移交：发起人在名单里时，这一席交给其上级（换人，不是跳过）；
    # 与 auto_pass_originator 互斥（设计期拦）；只动指派名单，候选槽不走
    originator_to_manager: bool = False
    no_participant_policy: str = "raise"  # raise / to_admins
    # 任务优先级 0–100（小→大＝低→高，spec C.5）：wfv 待办中心的排序/筛选维度
    priority: int = Field(default=50, ge=0, le=100)
    timeout: TimeoutPolicy | None = None
    # 超时动作列表（多级预警/改派/升级/自动通过·驳回），
    # 同节点上限 8 条（validator 把关）；旧 timeout 为其退化形态
    deadlines: list[TaskDeadline] = Field(default_factory=list)


class ServiceTaskSpec(FlowNode):
    """系统节点：执行 HandlerRegistry 中注册的动作。

    出错处理（可选）：``on_error`` 决定动作/声明式 on_enter 钩子抛技术故障时的
    处置——continue 忽略并照常完结；route 走出错连线；``error_mappings`` 在处置
    时刻求值写入实例变量（``error.code`` / ``error.message`` 可用）。缺省 fail。
    当场重试（可选）：``retry`` 让动作失败时在同一命令内原地重试若干次（每次尝试
    包存档点，失败尝试不留痕），全部失败才走上面的出错处理。
    """

    kind: Literal["service_task"] = KIND_SERVICE_TASK
    action: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    on_error: OnError = "fail"
    error_mappings: dict[str, str] = Field(default_factory=dict)
    retry: RetryPolicy | None = None


class CallActivitySpec(FlowNode):
    """子流程调用：process_code 指向被调定义；数据映射 M5。

    父等不等 / 子是否绑父树（BPM 引擎 reusable sub-process 两属性模型）：
    ``wait_for_completion``（缺省 true＝父令牌等全部子实例结算才推进，输出映射
    此时回写父变量；false＝发起即走、不回传）；``independent``（缺省 false＝绑树，
    父被终止 / 取消 / 撤回时子一并结算；true＝子不参与父级联，跑完无人收口、靠
    parent 指针可查）。四组合三种合法：不等 + 绑树非法——父会很快走完并把刚发起的
    子实例一并取消（validator_subprocess 拦）。归属永不断链：子实例恒写 parent 指针。

    出错处理覆盖**子流程在启动命令内失败**（含子流程首节点即失败整笔回滚）
    ——处置后子实例不留痕、父节点按 continue/route 走；子流程进入人工等待后
    再出故障属故障单域（子挂起、父等待，管理员 resolve）。
    """

    kind: Literal["call_activity"] = KIND_CALL_ACTIVITY
    process_code: str = ""
    binding: Literal["latest", "deployment"] = "latest"  # deployment=部署时须已发布
    # 多实例：按人（subjects）/ 按数据（items）展开，输出按 index 聚合
    multi_instance: CallInstanceConfig | None = None
    wait_for_completion: bool = True
    independent: bool = False
    input_mappings: dict[str, str] = Field(default_factory=dict)
    output_mappings: dict[str, str] = Field(default_factory=dict)
    on_error: OnError = "fail"
    error_mappings: dict[str, str] = Field(default_factory=dict)


class AssignSpec(FlowNode):
    """变量赋值节点：进入即把 ``mappings``（变量名 → CEL 值表达式）逐条求值写入
    实例变量，随即完成（不等外部、不建待办）。

    求值上下文＝实例变量 + initiator/instance/now + node()/prev_task；裸标识符
    缺键得 None（同映射语义），其余求值错＝技术故障；写入过节点输出边界
    （保留词拒收 + input 契约）。公式应是**派生计算**（由当前变量推目标变量）——
    撤回重走会重算，自增类公式会重复生效。
    """

    kind: Literal["assign"] = KIND_ASSIGN
    mappings: dict[str, str] = Field(default_factory=dict)


class CcTaskSpec(FlowNode):
    """传阅节点：recipients 每项为 CEL 表达式（字面人 'u_a' / initiator / 取人函数）。"""

    kind: Literal["cc_task"] = KIND_CC_TASK
    recipients: list[str] = Field(default_factory=list)
    # 传阅恒按 any 推进（对齐传阅类强制 ANY 的行业惯例），多入边不等待
    advance_policy: Literal["any", "all"] | None = "any"


def register_builtin_nodes(registry: NodeRegistry) -> None:
    """把全部内置类型注册进注册表（与自定义类型同一入口）。

    ``ui`` 为设计器展示元数据，集中在 :mod:`procedo.definitions.builtin_ui`
    （纯数据模块，本文件守 300 行红线）；字段含义见该模块 docstring。
    """
    from procedo.definitions.builtin_ui import BUILTIN_UI

    for kind, spec_cls in (
        (KIND_START, StartSpec),
        (KIND_END, EndSpec),
        (KIND_BRANCH, BranchSpec),
        (KIND_USER_TASK, UserTaskSpec),
        (KIND_SERVICE_TASK, ServiceTaskSpec),
        (KIND_CALL_ACTIVITY, CallActivitySpec),
        (KIND_CC_TASK, CcTaskSpec),
        (KIND_ASSIGN, AssignSpec),
    ):
        registry.register(kind, spec_cls, ui=BUILTIN_UI[kind])
    register_wait_node(registry)
