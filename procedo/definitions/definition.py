"""ProcessDefinition：流程定义（版本化，发布即不可变）+ JSON 编解码。

加载路径 ``load_definition`` 经 NodeRegistry 把每个节点解析为注册的 Spec 类，
未知 kind 抛 UnknownNodeKind（设计期拦截，G2）。
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SerializeAsAny, ValidationError

from procedo.definitions.flow import SequenceFlow
from procedo.definitions.node import FlowNode
from procedo.errors import DefinitionError
from procedo.runtime.registry import NodeRegistry

__all__ = [
    "DeadlineStrategy",
    "DefinitionStatus",
    "FlowResponse",
    "InstanceDeadline",
    "InvalidDefinitionData",
    "Invocation",
    "NodePosition",
    "ProcessDefinition",
    "ProcessVariable",
    "StartMessageDecl",
    "dump_definition",
    "load_definition",
    "load_definition_file",
]

# 调用方式声明：auto＝既能同步也能异步（同步请求下流程在启动命令内跑完即
# 返回结果，否则 202 交调用方轮询）；sync＝承诺可同步（设计期拦人工任务/等待，
# 子流程可同步性部署期核验）；async＝只接异步（同步请求 422）。
Invocation = Literal["auto", "sync", "async"]


class DefinitionStatus(StrEnum):
    """draft 取消——deploy 即 publish；retired 不接新实例。"""

    PUBLISHED = "published"
    RETIRED = "retired"


class NodePosition(BaseModel):
    """设计器画布坐标（纯展示数据，引擎不消费；semantic diff 应忽略）。"""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float


class ProcessVariable(BaseModel):
    """发起时的流程变量声明（设计器级元数据）。

    用途：设计器变量选择器的枚举来源、dry-run 取样默认值、
    校验器对条件/公式未知变量引用的预警。运行时变量以实际 payload 为准，
    声明不约束传参（多余或缺失的变量由引擎按条件求值行为处理）。
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    # object＝JSON 对象（按数据展开的子流程接收「当前这一条」时常用）
    type: Literal["string", "number", "boolean", "list", "object"] = "string"
    label: str = ""
    # dry-run 取样默认值；类型与 type 一致（list 为任意 JSON 数组）
    sample: Any = None
    # 可检索：仅 string/number/boolean 可标（校验器把关），
    # True 时变量值同步进 wf_variable_index
    searchable: bool = False


class DeadlineStrategy(StrEnum):
    """实例时限策略：Temporal Workflow Execution Timeout 同款语义。"""

    MARK = "mark"
    CANCEL = "cancel"
    TERMINATE = "terminate"


class InstanceDeadline(BaseModel):
    """实例级时限：整单最大存活时间（单对象，非列表；到点按 strategy 处置）。"""

    model_config = ConfigDict(extra="forbid")

    after_minutes: int = Field(gt=0)
    strategy: DeadlineStrategy = DeadlineStrategy.MARK


class StartMessageDecl(BaseModel):
    """消息启动声明：发布该名消息即发起实例。

    表达式均求值于**消息上下文**（``payload.*`` + ``now``，实例尚不存在）；
    correlation_key/start_user/business_key 结果须 string。启动订阅＝定义派生：
    published 即生效、retire 即失效，不落订阅表。
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    # 可选：载荷求值键==publish 携带 correlation_key 才命中（防串单）；空= name 命中即启动
    correlation_key: str = ""
    # 可选：载荷 → 启动变量（右侧表达式于消息上下文求值，过 input 契约 start 边界）
    input_mappings: dict[str, str] = Field(default_factory=dict)
    # 可选：发起人表达式；缺省合成 message:{name}
    start_user: str = ""
    # 可选：业务键表达式 → 实例 business_key
    business_key: str = ""


class FlowResponse(BaseModel):
    """流程响应契约：流程结束时返回给调用方的结果（同步调用 / 结果查询 / 事件）。

    结果信封 ``FlowResult{outcome, code, message, data}`` 在结束节点求值落库
    （``wf_process_instance.result``）：

    - ``mappings``：输出数据 ``data``——字段名 → CEL 值表达式，求值于实例上下文
      （变量 + initiator/instance/now + node()/prev_task 判断面词汇）；裸标识符
      缺键得 None（数据缺失≠求值错，同子流程映射），其余表达式求值错＝技术故障；
    - ``data_schema``：``data`` 的 JSON Schema（2020-12，可选）——有值时结果不合格即
      技术故障（图纸自己产出了不合约的输出），与 input 契约三边界同口径；
    - ``code`` / ``message``：流程级默认响应码与描述（**字面量**；动态值放 data）；
      结束节点可逐个覆盖（``EndSpec.response_code/response_message``）。
    """

    model_config = ConfigDict(extra="forbid")

    mappings: dict[str, str] = Field(default_factory=dict)
    data_schema: dict[str, Any] | None = None
    code: str = ""
    message: str = ""


class InvalidDefinitionData(DefinitionError):
    """定义数据不是合法的 JSON 对象。"""


class ProcessDefinition(BaseModel):
    """流程定义：nodes + flows 构成的有向图（JSON 单一事实源）。"""

    model_config = ConfigDict(extra="forbid")

    code: str
    name: str = ""
    # 版本＝code + major + revision；同 code 可对老 major 续发
    # revision（维护分支）。deploy 时由版本判定覆写，模型默认值仅占位。
    major: int = 1
    revision: int = 1
    status: DefinitionStatus = DefinitionStatus.PUBLISHED
    # input 契约（JSON Schema 2020-12）。None＝无契约；
    # 有值时发起/任务提交/节点输出三处边界按 schema 校验。
    input: dict[str, Any] | None = None
    # 实例级时限——发起时按 after_minutes 物化 deadline_at，
    # 到点 mark（打标继续跑）/cancel（作废）/terminate（终止）
    deadline: InstanceDeadline | None = None
    # 消息启动声明——启动订阅=定义派生（published 即生效）
    start_on_message: list[StartMessageDecl] = Field(default_factory=list)
    # 调用方式声明（auto/sync/async，见 Invocation）；缺省 auto＝同步请求下
    # 启动命令内跑完即返回结果，否则 202 交调用方轮询——存量流程零影响
    invocation: Invocation = "auto"
    # 流程响应契约（可选）：结束时求值 mappings → FlowResult 落实例 result 列
    response: FlowResponse | None = None
    # SerializeAsAny：节点按实例类型（Spec 子类）序列化，否则子类字段会在 dump 时丢失
    nodes: list[SerializeAsAny[FlowNode]] = Field(default_factory=list)
    flows: list[SequenceFlow] = Field(default_factory=list)
    # 流程变量声明（设计器元数据；见 ProcessVariable）
    variables: list[ProcessVariable] = Field(default_factory=list)
    # 设计器画布坐标（activity_code → {x,y}）；缺失时设计器自动布局
    layout: dict[str, NodePosition] = Field(default_factory=dict)

    def node(self, code: str) -> FlowNode | None:
        return next((n for n in self.nodes if n.code == code), None)

    def outgoing(self, code: str) -> list[SequenceFlow]:
        """全部出边（含出错连线——图遍历/可达性的视角：出错路径也是下游）。"""
        return [f for f in self.flows if f.source == code]

    def normal_outgoing(self, code: str) -> list[SequenceFlow]:
        """正常完成时的出边（排除出错连线——正常路由、预演、故障跳过的视角）。"""
        return [f for f in self.flows if f.source == code and not f.is_error()]

    def error_outgoing(self, code: str) -> list[SequenceFlow]:
        """出错连线（源节点 on_error=route 时条件优先求值，全未命中走无条件兜底）。"""
        return [f for f in self.flows if f.source == code and f.is_error()]

    def incoming(self, code: str) -> list[SequenceFlow]:
        return [f for f in self.flows if f.target == code]

    def start_node(self) -> FlowNode | None:
        return next((n for n in self.nodes if n.kind == "start"), None)


def dump_definition(definition: ProcessDefinition) -> dict[str, Any]:
    """序列化为可 JSON 化的 dict（与模板文件同构）。"""
    return definition.model_dump(mode="json")


def _resolve_node(raw: Any, registry: NodeRegistry) -> FlowNode:
    """节点装载：非对象与字段类型错归一 InvalidDefinitionData。

    pydantic ValidationError 是 ValueError 但不在 DefinitionError 族——裸抛
    会让 web/REST/MCP 三个传输面把「定义写错了」当 500（web 面单独兜过，
    REST/MCP 漏）。
    """
    if not isinstance(raw, dict):
        raise InvalidDefinitionData(f"节点必须是 JSON 对象，收到：{raw!r}")
    kind = str(raw.get("kind", ""))
    spec_cls = registry.spec_cls(kind)
    try:
        return spec_cls.model_validate(raw)
    except ValidationError as exc:
        raise InvalidDefinitionData(f"节点结构不合法（kind={kind}）：{exc}") from exc


def load_definition(data: dict[str, Any] | str, registry: NodeRegistry) -> ProcessDefinition:
    """从 dict 或 JSON 字符串加载定义：节点经注册表解析为对应 Spec 类。

    旧版兼容：``version`` 字段忽略；``status: draft`` 视同
    published（draft 已取消，编辑态在 git/设计器本地）。连线条件单轨 CEL——
    不做旧格式翻译（系统早期零兼容，存量已迁移）。
    """
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:  # pragma: no cover - 简单包装
            raise InvalidDefinitionData(f"JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise InvalidDefinitionData("定义数据必须是 JSON 对象")
    data = dict(data)
    data.pop("version", None)
    if data.get("status") == "draft":
        data["status"] = DefinitionStatus.PUBLISHED.value
    raw_nodes = data.get("nodes", [])
    if not isinstance(raw_nodes, list):
        raise InvalidDefinitionData("nodes 必须是数组")
    resolved_nodes = [_resolve_node(raw, registry) for raw in raw_nodes]
    try:
        return ProcessDefinition.model_validate({**data, "nodes": resolved_nodes})
    except ValidationError as exc:
        # 非法顶层键/形状错此前裸抛 pydantic 异常——web 层变 500 非 422
        raise InvalidDefinitionData(f"定义结构不合法：{exc}") from exc


def load_definition_file(path: str | Path, registry: NodeRegistry) -> ProcessDefinition:
    """从模板文件加载定义。"""
    text = Path(path).read_text(encoding="utf-8")
    return load_definition(text, registry)
