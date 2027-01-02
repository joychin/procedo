"""实例进度 → 只读节点装饰映射示例（framework 化批 4；宿主示例策略，非引擎语义）。

给「单据详情页嵌只读流程图」的宿主一个可拷改的映射器：把引擎令牌时间线翻译成
designer 的 ``nodeDecorations``（纯视觉：tone/角标/tooltip）。核心只画样式，
不推断业务进度。

映射规则（示例默认口径，宿主可按业务自行调整）：
- ``unfinished`` 令牌的 ``activity_code`` → ``tone='active'``；同一节点多条
  未完结令牌（并行/会签）→ 角标显示数量；
- 实例 ``state='suspended'`` → 未完结节点转 danger（故障待处置）；``paused``
  → 「已暂停」提示；
- **子流程**是独立子实例（内部节点不在父图节点集合里）：按 ``parent_id``
  找子实例，未完结子令牌计数后汇总成父图 ``call_activity`` 节点角标——
  汇总规则是宿主策略，不是引擎语义；
- 已完结令牌不逐个高亮（图会花）。

取数链路：进程内 ``engine.history.tokens(instance_id)``（/v2 无 tokens 端点，
纯 REST 宿主需要自己加小接口包这一调用）。给实例详情配图必须取实例钉住的
版本：``GET /v2/definitions/{code}?major=...&revision=...`` 或实例
``definition_snapshot``，不要拿最新发布版冒充。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

__all__ = ["node_decorations_for_instance"]

_TONE_ACTIVE = "active"
_TONE_DANGER = "danger"


def _join_tips(left: str | None, right: str) -> str:
    return f"{left}；{right}" if left else right


def node_decorations_for_instance(engine: Any, instance_id: str) -> dict[str, list[dict[str, Any]]]:
    """按实例令牌时间线产出 ``nodeDecorations``（code → 装饰清单）。

    只读面：不写库、不改实例；实例不存在抛 ``ProcedoError``（宿主路由层转 404）。
    """
    tokens = engine.history.tokens(instance_id)
    instance = engine.runtime.get_instance(instance_id)

    decorations: dict[str, list[dict[str, Any]]] = {}
    seen_codes: set[str] = set()
    for token in tokens:
        if token.state != "unfinished" or token.activity_code in seen_codes:
            continue
        seen_codes.add(token.activity_code)
        entry: dict[str, Any] = {"tone": _TONE_ACTIVE}
        # 会签/多实例是一令牌多任务：角标显示票数（已同意/总票数，如 2/3）
        if token.item_count and token.item_count > 1:
            entry["badge"] = f"{token.approve_count}/{token.item_count}"
            entry["tooltip"] = f"会签进行中：已同意 {token.approve_count}/{token.item_count}"
        if instance.state == "suspended":
            entry["tone"] = _TONE_DANGER
            entry["tooltip"] = _join_tips(entry.get("tooltip"), "实例已挂起（故障待处置）")
        elif instance.state == "paused":
            entry["tooltip"] = _join_tips(entry.get("tooltip"), "实例已暂停（时钟冻结）")
        decorations[token.activity_code] = [entry]

    # 子流程：独立子实例（parent_id 指向父实例）——未完结子令牌按
    # parent_token_id 汇总到父图 call_activity 节点（宿主示例策略）。
    # 子实例清单用裸 SQL 查（examples 不 import 内核 ORM 表对象；
    # 宿主生产实现可用自己的仓储层替代）
    with engine.session_factory() as session:
        children = session.execute(
            text("SELECT id, parent_token_id FROM wf_process_instance WHERE parent_id = :iid"),
            {"iid": instance_id},
        ).all()
    parent_token_code: dict[str, int] = {}
    for child_id, parent_token_id in children:
        for token in engine.history.tokens(child_id):
            if token.state == "unfinished":
                parent_token_code[parent_token_id] = parent_token_code.get(parent_token_id, 0) + 1
    for token_id, count in parent_token_code.items():
        parent_code = next((t.activity_code for t in tokens if t.id == token_id), None)
        if parent_code is None:
            continue
        decorations.setdefault(parent_code, []).append(
            {
                "tone": _TONE_ACTIVE,
                "badge": f"↳{count}",
                "tooltip": f"子流程内 {count} 个节点进行中",
            }
        )
    return decorations
