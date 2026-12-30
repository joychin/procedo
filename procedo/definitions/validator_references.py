"""变量引用与函数调用静态检查（validator 编排件的规则组三）。

保留词与位点白名单
表驱动自 expr.catalog，规则名不变。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from procedo.definitions.builtin import KIND_ASSIGN
from procedo.definitions.validator_positions import (
    RULE_PREFIX as _RULE_PREFIX,
)
from procedo.definitions.validator_positions import (
    iter_expression_positions,
    lookup_kind,
    mi_config,
)
from procedo.expr.catalog import (
    engine_functions,
    identifier_entries,
    reserved_identifiers,
)

if TYPE_CHECKING:
    from procedo.definitions.definition import ProcessDefinition
    from procedo.spi.ports import ExpressionFunctions

__all__ = ["check_variable_references"]

IssueFn = Callable[..., None]

# 求值上下文注入的保留标识符（expr.catalog 表驱动）：可引用，不可声明为流程变量。
RESERVED_IDENTIFIERS = reserved_identifiers()

# 各保留词的可用位点（expr.catalog 表驱动）：task.* 仅 reassign/exit 位提供
# （快照注入位）；initiator/now 全位点。
RESERVED_POSITIONS = {entry.name: entry.positions for entry in identifier_entries()}

# 多实例子流程按子注入的标识符 → 提供它的展开来源（catalog 只登记到 mapping_input 位，
# 「哪种展开来源才有值」在此补判：按人展开注入 subject，按数据展开注入 item / index）
_MI_SOURCE_OF = {"subject": "subjects", "item": "items", "index": "items"}
_MI_CHILD_WORDS = frozenset(_MI_SOURCE_OF)
_MI_WITHOUT_SOURCE_RULE = {
    "subject": "subject_without_mi",
    "item": "item_without_items",
    "index": "item_without_items",
}
_MI_WITHOUT_SOURCE = {
    "subject": "subject 仅按人展开（multi_instance.subjects）的子流程输入映射可用"
    "——普通子流程与按数据展开不注入；按数据展开请改用 item / index",
    "item": "item 仅按数据展开（multi_instance.items）的子流程输入映射可用"
    "——普通子流程与按人展开不注入；给 multi_instance 配 items 即可",
    "index": "index 仅按数据展开（multi_instance.items）的子流程输入映射可用"
    "——普通子流程与按人展开不注入；给 multi_instance 配 items 即可",
}


def _mi_source_of(definition: ProcessDefinition, node_code: str) -> str:
    """该节点多实例的展开来源：``subjects`` / ``items`` / 空串（非多实例或两者都没配）。"""
    node = definition.node(node_code)
    mi = mi_config(node) if node is not None else None
    if mi is None:
        return ""
    return "items" if mi.items else "subjects" if mi.subjects else ""


def _mapping_targets(definition: ProcessDefinition) -> list[tuple[str, str]]:
    """全部映射目标位 ``(位置标签, 目标名)``：节点输入/输出映射、变量赋值节点的
    赋值目标、出错处置的 error_mappings、消息启动输入映射。"""
    targets: list[tuple[str, str]] = []
    for node in definition.nodes:
        fields = ["input_mappings", "output_mappings", "error_mappings"]
        if node.kind == KIND_ASSIGN:
            fields.append("mappings")
        for field in fields:
            mappings = getattr(node, field, None)
            if isinstance(mappings, dict):
                targets.extend((f"{node.code}.{field}.{target}", target) for target in mappings)
    for decl in definition.start_on_message:
        prefix = f"start_on_message[{decl.name}].input_mappings"
        targets.extend((f"{prefix}.{target}", target) for target in decl.input_mappings)
    return targets


def check_variable_references(
    definition: ProcessDefinition,
    error: IssueFn,
    warning: IssueFn,
    *,
    expression_functions: ExpressionFunctions | None = None,
) -> None:
    """变量引用与函数调用（全位点单轨 CEL；空声明不再豁免）。

    - 保留字声明（expr.catalog：initiator/now/task）→ ERROR（求值上下文冲突），
      variables 段、input 契约 properties 与映射目标名同查（input 字段/映射目标
      同名会遮蔽引擎注入）；
    - 公式引用未声明变量 → ERROR（静态检查，K8s CRD 体验）——图纸零声明时
      同样检查：引用非保留标识符即 unknown ERROR（此前的「空声明整体跳过」
      让无 variables 段的图纸把引用错误全部推迟到运行期）；
      保留词按目录位点放行——``task.*`` 仅超时改派/会签出口位（快照注入位），
      其余位点引用即错；initiator/now 全位点；
    - 公式调用未注册函数：有注册表 → ERROR（含参数个数）；无注册表 → WARNING；
    - 取人/改派位根调用 returns 非 one_user/users → ERROR（谓词误用提前拦）。
    """
    declared = {v.name for v in definition.variables}
    # input 契约属性同样是变量声明：运行时
    # 白名单＝声明 ∪ input schema ∪ 既有键——设计期只看 variables 段会把
    # 纯契约驱动图纸误拦发布（口径分裂）；同为声明，保留词检查一并覆盖
    input_schema = definition.input if isinstance(definition.input, dict) else None
    declared |= set((input_schema or {}).get("properties") or {})
    for variable in definition.variables:
        if variable.name in RESERVED_IDENTIFIERS:
            error(
                "variables.reserved_name",
                f"{variable.name} 为求值保留标识符（"
                + "、".join(f"{entry.name}={entry.label}" for entry in identifier_entries())
                + "，由引擎注入），不可声明为流程变量",
                node=variable.name,
            )
    for prop in sorted((input_schema or {}).get("properties") or {}):
        if prop in RESERVED_IDENTIFIERS:
            error(
                "input.reserved_name",
                f"{prop} 为求值保留标识符（"
                + "、".join(f"{entry.name}={entry.label}" for entry in identifier_entries())
                + "，由引擎注入），不可作为 input 契约字段——同名会遮蔽引擎注入值",
                node=prop,
            )
    # 映射目标同样是变量声明位：子流程输入/输出映射、等待节点输出映射、
    # 变量赋值节点的赋值目标、出错处置的 error_mappings、消息启动的输入映射
    # ——目标名为保留词即写入时遮蔽引擎注入值
    for where, target in _mapping_targets(definition):
        if target in RESERVED_IDENTIFIERS:
            error(
                "mapping.reserved_name",
                f"{target} 为求值保留标识符（由引擎注入），不可作为映射目标"
                "——写入会遮蔽引擎注入值；请换一个变量名",
                node=where,
            )
    signatures: dict[str, tuple[int, str]] | None = None
    if expression_functions is not None:
        signatures = {
            name: (len(registered.signature.params), registered.signature.returns)
            for name, registered in expression_functions.functions().items()
        }

    from procedo.expr.cel import (
        CEL_BUILTIN_FUNCTIONS,
        FormulaError,
        collect_references,
        root_call,
    )

    # 取人位与候选槽的根调用 returns 白名单不同（槽位表）：
    # assignee/assignees/recipients/reassign 只吃 one_user/users；候选槽额外接受
    # groups/mixed（「混合集自动拆槽」是规范行为，不是误用）。
    subject_returns = {
        "subjects": frozenset({"one_user", "users"}),
        # reassign/escalate fire 时要求单个非空人（jobs/strategies._execute_handover）——
        # 设计期放行 users 曾必炸
        "reassign": frozenset({"one_user"}),
        # 候选槽：多接受组与混合集——「混合集自动拆槽」是规范行为
        "candidates": frozenset({"one_user", "users", "groups", "mixed"}),
    }
    for kind, where, expression, _node_code in iter_expression_positions(definition):
        rule = _RULE_PREFIX[kind]
        # 词汇位点目录按 subjects 登记：候选槽同义（不归一会在候选位误报词汇不可用）
        vocabulary_kind = lookup_kind(kind)
        try:
            idents, functions = collect_references(expression)
        except FormulaError:
            continue  # 语法问题已由 formula.invalid 报告
        if kind == "mapping_output":
            # 子上下文业务变量父定义不可知：仅豁免未声明变量检查。
            # 保留标识符是引擎注入契约、静态可知——位点检查照常
            # （此前连保留词位点检查一并跳过）
            idents = {name for name in idents if name in RESERVED_IDENTIFIERS}
        unknown: set[str] = set()
        for name in idents:
            if name in declared:
                continue
            if name in RESERVED_IDENTIFIERS:
                if vocabulary_kind in RESERVED_POSITIONS[name]:
                    if (
                        kind == "mapping_input"
                        and name in _MI_CHILD_WORDS
                        and _mi_source_of(definition, _node_code) != _MI_SOURCE_OF[name]
                    ):
                        # subject / item / index 按子注入，且只在对应展开来源的多实例
                        # 子流程输入映射里有值——其他形态引用裸词静默成 None、复合式
                        # 直接故障（目录按位放行掩盖了运行期坑）
                        error(
                            f"{rule}.{_MI_WITHOUT_SOURCE_RULE[name]}",
                            _MI_WITHOUT_SOURCE[name],
                            flow=where,
                        )
                    continue  # 该位点可用（task 窄位点方言 / prev_task 条件+取人位 / 全位点词）
                if kind == "mi_items" and name in _MI_CHILD_WORDS:
                    error(
                        f"{rule}.{name}_unavailable",
                        f"公式引用 {name}：它是展开之后按子注入的标识符"
                        "（输入映射里才有值），items 表达式在展开之前求值——这里只有整份数据",
                        flow=where,
                    )
                else:
                    allowed = "/".join(sorted(RESERVED_POSITIONS[name]))
                    error(
                        f"{rule}.{name}_unavailable",
                        f"公式引用 {name}.*：该标识符仅 {allowed} 位提供",
                        flow=where,
                    )
                continue
            unknown.add(name)
        if unknown:
            error(
                f"{rule}.variable.unknown",
                "公式引用了未声明的流程变量："
                f"{', '.join(sorted(unknown))}"
                f"（{', '.join(sorted(RESERVED_IDENTIFIERS))} 为内置标识符）",
                flow=where,
            )
        engine_fns = engine_functions()
        for name, arities in functions.items():
            if name in CEL_BUILTIN_FUNCTIONS:
                continue
            if name in engine_fns:  # 引擎注入函数（node 等）：目录对照位点与参数个数
                entry = engine_fns[name]
                if vocabulary_kind not in entry.positions:
                    error(
                        f"{rule}.function.position",
                        f"函数 {name}(...) 仅 {'/'.join(sorted(entry.positions))} 位点可用",
                        flow=where,
                    )
                elif any(arity != len(entry.params) for arity in arities):
                    error(
                        f"{rule}.function.arity",
                        f"函数 {name} 期望 {len(entry.params)} 个参数，"
                        f"调用处为 {'/'.join(str(a) for a in sorted(arities))} 个",
                        flow=where,
                    )
                continue
            if signatures is None:
                warning(
                    f"{rule}.function.unknown",
                    f"公式调用函数 {name}(...)：未配置表达式函数注册表"
                    "（EngineConfig.expression_functions），无法静态核对",
                    flow=where,
                )
            elif name not in signatures:
                error(
                    f"{rule}.function.unknown",
                    f"公式调用未注册的函数：{name}(...)（已注册：{', '.join(sorted(signatures))}）",
                    flow=where,
                )
            elif any(arity != signatures[name][0] for arity in arities):
                error(
                    f"{rule}.function.arity",
                    f"函数 {name} 期望 {signatures[name][0]} 个参数，"
                    f"调用处为 {'/'.join(str(a) for a in sorted(arities))} 个",
                    flow=where,
                )
        wanted = subject_returns.get(kind)
        if wanted is not None and signatures is not None:
            root = root_call(expression)
            if root is not None:
                name, _arity = root
                registered = signatures.get(name)
                if registered is not None and registered[1] not in wanted:
                    allowed = "、".join(sorted(wanted))
                    error(
                        f"{rule}.function.returns",
                        f"函数 {name}(...) 返回 {registered[1]}（谓词/标量），"
                        f"该位点须返回 {allowed} 词汇",
                        flow=where,
                    )
