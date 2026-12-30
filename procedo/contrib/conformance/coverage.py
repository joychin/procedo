"""world 供给与覆盖守卫（§4.3 / §4.5）。

world 是套件自带的固定夹具：组织 + ``__conformance_*`` 流程族，不依赖宿主业务数据。
仓库根 ``conformance/`` 是包内 ``world/`` 的逐字节镜像（tests/test_conformance.py 守卫），
方便读者直接查看与 SKILL 路径表引用。
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from procedo.api import KNOWN_TASK_ACTIONS, ProcedoError, ProcessEngine

PACKAGED_WORLD_DIR = Path(__file__).resolve().parent / "world"


def resolve_world_dir(configured: str = "") -> Path:
    """配置的 world 目录（空＝包内自带 world）。"""
    path = Path(configured) if configured else PACKAGED_WORLD_DIR
    if not (path / "org.yaml").is_file() or not (path / "flows").is_dir():
        raise FileNotFoundError(f"world 目录不完整（需 org.yaml 与 flows/）：{path}")
    return path.resolve()


def verify_world_coverage(engine: ProcessEngine) -> dict[str, Any]:
    """world 覆盖守卫：为 10 个动作各造出可用任务、为两种冻结态造出待办。

    要求 engine 已加载 world 组织且已 deploy world 流程。返回
    ``{actions: {action: bool}, frozen: {state: bool}, missing: [...]}``；
    创建的实例在 finally 中清理，不污染库。
    """
    tracked: list[str] = []
    actions: dict[str, bool] = {}
    frozen: dict[str, bool] = {}
    try:
        # 1. 已认领单人任务可触发的 7 个动作（complete/reject/transfer/assist 等）
        simple = engine.runtime.start_process("__conformance_simple", start_user="u_zhang")
        tracked.append(simple)
        tasks = engine.task.list_tasks(instance_id=simple)
        available = set(tasks[0].available_actions) if tasks else set()
        for action in sorted(KNOWN_TASK_ACTIONS):
            if action == "claim":
                continue
            actions[action] = action in available

        # 2. claim / unclaim：池内 claim 可用；认领后 unclaim 可用
        pool = engine.runtime.start_process("__conformance_pool", start_user="u_zhang")
        tracked.append(pool)
        pool_tasks = engine.task.list_tasks(instance_id=pool)
        pool_task_id = pool_tasks[0].id
        actions["claim"] = bool(pool_tasks and "claim" in pool_tasks[0].available_actions)
        if actions["claim"]:
            engine.task.claim(pool_task_id, "u_fin1")
            claimed = engine.task.get_task(pool_task_id)
            # 认领后 unclaim 出现——证明 world 能造池认领任务
            actions["unclaim"] = claimed is not None and "unclaim" in claimed.available_actions

        # 3. complete_assist：发起协办后协办人拿到 task_type=assist 任务
        assist_host = engine.runtime.start_process("__conformance_simple", start_user="u_zhang")
        tracked.append(assist_host)
        (t1,) = engine.task.list_tasks(instance_id=assist_host)
        engine.task.assist(t1.id, ["u_ceo"], "u_bob", "请协办")
        assist_tasks = [
            t for t in engine.task.list_tasks(instance_id=assist_host) if t.task_type == "assist"
        ]
        actions["complete_assist"] = any(
            "complete_assist" in t.available_actions for t in assist_tasks
        )

        # 4. complete_consult：发起咨询后咨询对象拿到 task_type=consult 任务
        consult_host = engine.runtime.start_process("__conformance_simple", start_user="u_zhang")
        tracked.append(consult_host)
        (t2,) = engine.task.list_tasks(instance_id=consult_host)
        engine.task.consult(t2.id, ["u_ceo"], "u_bob", "请给意见")
        consult_tasks = [
            t for t in engine.task.list_tasks(instance_id=consult_host) if t.task_type == "consult"
        ]
        actions["complete_consult"] = any(
            "complete_consult" in t.available_actions for t in consult_tasks
        )

        # 5. paused 冻结态：pause 后 list_tasks 有该任务且 available_actions 为空
        paused_iid = engine.runtime.start_process("__conformance_simple", start_user="u_zhang")
        tracked.append(paused_iid)
        engine.runtime.pause_process(paused_iid, actor="conformance")
        paused_tasks = engine.task.list_tasks(instance_id=paused_iid)
        frozen["paused"] = (
            engine.runtime.get_instance(paused_iid).state == "paused"
            and bool(paused_tasks)
            and all(t.available_actions == [] for t in paused_tasks)
        )

        # 6. suspended 冻结态：连线公式除零触发 Incident → suspended，任务行仍在且动作为空
        susp_iid = engine.runtime.start_process("__conformance_gap", start_user="u_zhang")
        tracked.append(susp_iid)
        pre_tasks = engine.task.list_tasks(instance_id=susp_iid)
        with contextlib.suppress(ProcedoError):
            engine.task.complete(pre_tasks[0].id, "u_bob", comment="触发故障")
        susp_tasks = engine.task.list_tasks(instance_id=susp_iid)
        frozen["suspended"] = (
            engine.runtime.get_instance(susp_iid).state == "suspended"
            and bool(susp_tasks)
            and all(t.available_actions == [] for t in susp_tasks)
        )
    finally:
        for iid in tracked:
            try:
                state = engine.runtime.get_instance(iid).state
                if state not in ("completed", "terminated", "cancelled", "failed"):
                    engine.runtime.terminate_process(iid, actor="conformance")
                engine.task.remove_instance(iid, actor="conformance")
            except Exception:
                pass

    missing = [name for name, ok in {**actions, **frozen}.items() if not ok]
    return {"actions": actions, "frozen": frozen, "missing": sorted(missing)}
