"""拒绝矩阵：动作 × 任务种类 × 操作者（2027-01-01 方法论第一批·盘点）。

用途：把「动作（12 种任务动作）× 任务种类（7 种）× 操作者（办理人 / 局外人）」的全部格子
逐个登记处置，保证没有「还没探」的格子。三类处置：

- 允许：调用不得报错。其中「局外人能办别人的任务」是刻意的设计——引擎不做身份鉴权，历史行如实记
  `assignee` 与 `acted_by`，鉴权归宿主（`docs/integration.md`）。钉住它，防止有人顺手加上身份校验
  而破坏宿主约定；真正拦身份的是认领、撤回、传阅已读这几个动作。
- 必须被拒绝：断言抛出 `TaskNotAvailableError`、提示语非空，并且待办 / 已办 / 事件 / 变量 / 令牌 /
  传阅件一样都没变（拒绝不能留脏数据）。每个拒绝格子都记了拦它的是哪一类守卫。
- 规则未定：列进 `PENDING` 并写明原因，由人拍板；不允许悄悄留空。

暂停实例上的 12 个动作另有一张表：11 个必须被拒（提示语要说明「实例已暂停」），
传阅件标记已读目前放行、规则未定（见 PENDING）。

盘点结果（2027-01-01 逐格实跑并对照业务规则）：168 个格子全部有处置，未发现违反规则的拒绝或放行。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.node import MultiInstance
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError

OUTSIDER = "u_outsider"

ACTIONS = (
    "complete",
    "reject",
    "transfer",
    "assist",
    "consult",
    "complete_assist",
    "complete_consult",
    "add_countersigner",
    "claim",
    "unclaim",
    "withdraw",
    "mark_cc_read",
)
KINDS = ("assigned", "candidate", "cs_parallel", "assist", "consult", "cc", "processed")
ACTOR_ROLES = ("assignee", "outsider")

# 实际调用（参数固定：转办给人 u_next、协办/咨询/加签加一个固定的人）。
_CALLS = {
    "complete": lambda s, who: s.engine.task.complete(s.task_id, actor=who),
    "reject": lambda s, who: s.engine.task.reject(s.task_id, actor=who),
    "transfer": lambda s, who: s.engine.task.transfer(s.task_id, to_user="u_next", actor=who),
    "assist": lambda s, who: s.engine.task.assist(s.task_id, ["u_h2"], actor=who),
    "consult": lambda s, who: s.engine.task.consult(s.task_id, ["u_c2"], actor=who),
    "complete_assist": lambda s, who: s.engine.task.complete_assist(s.task_id, actor=who),
    "complete_consult": lambda s, who: s.engine.task.complete_consult(
        s.task_id, actor=who, opinion="agree"
    ),
    "add_countersigner": lambda s, who: s.engine.task.add_countersigner(
        s.task_id, ["u_cs"], actor=who
    ),
    "claim": lambda s, who: s.engine.task.claim(s.task_id, user=who),
    "unclaim": lambda s, who: s.engine.task.unclaim(s.task_id, user=who),
    "withdraw": lambda s, who: s.engine.task.withdraw(s.task_id, actor=who),
    "mark_cc_read": lambda s, who: s.engine.task.mark_cc_read(s.task_id, user=who),
}


@dataclass
class Scene:
    engine: ProcessEngine
    instance_id: str
    task_id: str
    actor: str


def _task_of(engine: ProcessEngine, instance_id: str, assignee: str | None = None):
    tasks = engine.task.list_tasks(instance_id=instance_id)
    if assignee is None:
        return tasks[0]
    return next(t for t in tasks if t.assignee == assignee)


def _serial_engine() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mx_serial")
        .start()
        .user_task("a", assignee="'u1'")
        .user_task("b", assignee="'u2'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    return engine, engine.runtime.start_process("mx_serial", start_user="u0")


def _candidate_engine() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mx_cand")
        .start()
        .user_task("pick", candidate_users=["'u_bob'"])
        .end()
        .connect("start", "pick")
        .connect("pick", "end")
        .build()
    )
    return engine, engine.runtime.start_process("mx_cand", start_user="u0")


def _countersign_engine() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mx_cs")
        .start()
        .user_task("cs", assignees=["'v1'", "'v2'"], multi_instance=MultiInstance(mode="parallel"))
        .end()
        .connect("start", "cs")
        .connect("cs", "end")
        .build()
    )
    return engine, engine.runtime.start_process("mx_cs", start_user="u0")


def _cc_engine() -> tuple[ProcessEngine, str]:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("mx_cc")
        .start()
        .cc_task("notice", recipients=["'u_cc'"])
        .user_task("after", assignee="'u1'")
        .end()
        .connect("start", "notice")
        .connect("notice", "after")
        .connect("after", "end")
        .build()
    )
    return engine, engine.runtime.start_process("mx_cc", start_user="u0")


def _scene(kind: str) -> Scene:
    """造出该任务种类的一份现场：被操作对象 + 合理操作者。"""
    if kind == "assigned":
        engine, iid = _serial_engine()
        return Scene(engine, iid, _task_of(engine, iid, "u1").id, "u1")
    if kind == "candidate":
        engine, iid = _candidate_engine()
        return Scene(engine, iid, _task_of(engine, iid).id, "u_bob")
    if kind == "cs_parallel":
        engine, iid = _countersign_engine()
        return Scene(engine, iid, _task_of(engine, iid, "v1").id, "v1")
    if kind == "assist":
        engine, iid = _serial_engine()
        main = _task_of(engine, iid, "u1")
        assist = engine.task.assist(main.id, ["u_h"], actor="u1")[0]
        return Scene(engine, iid, assist.id, "u_h")
    if kind == "consult":
        engine, iid = _serial_engine()
        main = _task_of(engine, iid, "u1")
        consult = engine.task.consult(main.id, ["u_c"], actor="u1")[0]
        return Scene(engine, iid, consult.id, "u_c")
    if kind == "cc":
        engine, iid = _cc_engine()
        return Scene(engine, iid, engine.task.list_cc_tasks(recipient="u_cc")[0].id, "u_cc")
    if kind == "processed":
        engine, iid = _serial_engine()
        task = _task_of(engine, iid, "u1")
        engine.task.complete(task.id, actor="u1")
        return Scene(engine, iid, task.id, "u1")
    raise AssertionError(f"未知任务种类：{kind}")


def _snapshot(scene: Scene) -> dict[str, object]:
    """业务可见面的完整快照：拒绝之后必须原样不变。"""
    engine, iid = scene.engine, scene.instance_id
    return {
        "tasks": sorted(
            (t.id, t.activity_code, t.assignee, t.state)
            for t in engine.task.list_tasks(instance_id=iid)
        ),
        "history": sorted(
            (h.task_id, h.activity_code, h.assignee, h.outcome, h.acted_by)
            for h in engine.history.task_history(iid)
        ),
        "events": sorted((e.event_name, e.id) for e in engine.history.events(iid)),
        "variables": dict(engine.runtime.variables_of(iid)),
        "tokens": sorted(
            (
                t.id,
                t.token_no,
                t.activity_code,
                t.state,
                t.item_count,
                t.approve_count,
                t.disapprove_count,
                t.reject_flag,
                t.approval_exit or "",
            )
            for t in engine.history.tokens(iid)
        ),
        "cc": sorted(
            (c.id, c.recipient, c.is_read) for c in engine.task.list_cc_tasks(instance_id=iid)
        ),
        "instance_state": engine.runtime.get_instance(iid).state,
    }


# —— 允许的格子（业务规则：这些操作在这个任务种类、这个操作者下必须放行）——

_NO_AUTHN_ACTIONS = ("complete", "reject", "transfer", "assist", "consult", "add_countersigner")

ALLOW: set[tuple[str, str, str]] = set()
for _action in _NO_AUTHN_ACTIONS:
    for _kind in ("assigned", "cs_parallel"):
        ALLOW.add((_action, _kind, "assignee"))
        ALLOW.add((_action, _kind, "outsider"))
ALLOW |= {
    ("complete_assist", "assist", "assignee"),
    ("complete_assist", "assist", "outsider"),
    ("complete_consult", "consult", "assignee"),
    ("complete_consult", "consult", "outsider"),
    ("mark_cc_read", "cc", "assignee"),
    ("withdraw", "processed", "assignee"),
}
for _kind in ("assigned", "cs_parallel", "assist", "consult", "candidate"):
    ALLOW.add(("claim", _kind, "assignee"))

PENDING: dict[tuple[str, str, str], str] = {
    # 目前 168 个格子都已有规则；以后若有格子「规则未定」，登记在这里并写明原因和待谁拍板。
}


def _reject_category(action: str, kind: str, actor_role: str) -> str | None:
    """拒绝格子由哪一类守卫拦住；允许格返回 None，未登记返回 '未登记'。"""
    if (action, kind, actor_role) in ALLOW:
        return None
    if action == "claim":
        if kind == "candidate":
            return "身份守卫：不是候选人"
        if kind == "processed":
            return "状态守卫：任务已处理"
        if kind == "cc":
            return "种类守卫：不是审批任务"
        return "身份守卫：已被他人认领"
    if action == "unclaim":
        if kind == "candidate":
            return "状态守卫：还没认领"
        if kind in ("assigned", "cs_parallel", "assist", "consult"):
            return "状态守卫：直接指派，无候选池"
        return "状态守卫：任务已处理或不是任务"
    if action == "withdraw":
        if actor_role == "outsider":
            return "身份守卫：仅本人可撤"
        if kind == "cc":
            return "种类守卫：不是审批已办行"
        if kind == "processed":
            return "状态守卫：没有可撤的已办行"
        return "状态守卫：没有可撤的已办行"
    if action == "mark_cc_read":
        if kind == "cc":
            return "身份守卫：不是收件人"
        return "种类守卫：不是传阅件"
    if action == "complete_assist":
        return "种类守卫：不是协办任务"
    if action == "complete_consult":
        return "种类守卫：不是咨询任务"
    if kind == "candidate":
        return "状态守卫：候选任务须先认领"
    if kind in ("assist", "consult", "cc"):
        return "种类守卫：不是审批任务"
    if kind == "processed":
        return "状态守卫：任务已处理"
    return "未登记"


MATRIX_CELLS = [
    (action, kind, role) for action in ACTIONS for kind in KINDS for role in ACTOR_ROLES
]


@pytest.mark.parametrize(("action", "kind", "role"), MATRIX_CELLS, ids=lambda v: str(v))
def test_matrix_cell(action: str, kind: str, role: str) -> None:
    """每个格子的处置：允许则放行；拒绝则报错、说明原因、且一样都不许变。"""
    scene = _scene(kind)
    who = scene.actor if role == "assignee" else OUTSIDER
    before = _snapshot(scene)
    if (action, kind, role) in ALLOW:
        _CALLS[action](scene, who)
        return
    with pytest.raises(TaskNotAvailableError) as excinfo:
        _CALLS[action](scene, who)
    assert str(excinfo.value).strip(), "拒绝必须说明原因"
    assert _snapshot(scene) == before, "拒绝不许留下任何改动"


@pytest.mark.parametrize(("action", "kind", "role"), MATRIX_CELLS, ids=lambda v: str(v))
def test_matrix_cell_is_classified(action: str, kind: str, role: str) -> None:
    """矩阵完整性：每个格子都必须登记为允许、拒绝（带守卫类别）或待拍板，不许留空。"""
    if (action, kind, role) in ALLOW:
        return
    if (action, kind, role) in PENDING:
        return
    assert _reject_category(action, kind, role) not in (None, "未登记"), (
        f"矩阵格子没有处置：{action} × {kind} × {role}"
    )


# —— 暂停实例上的 12 个动作 ——

_PAUSED_KIND = {
    "complete": "assigned",
    "reject": "assigned",
    "transfer": "assigned",
    "assist": "assigned",
    "consult": "assigned",
    "add_countersigner": "assigned",
    "claim": "candidate",
    "unclaim": "claimed_candidate",
    "withdraw": "processed",
    "complete_assist": "assist",
    "complete_consult": "consult",
    "mark_cc_read": "cc",
}


def _paused_scene(action: str) -> Scene:
    """暂停实例的现场：先造出动作对应的自然任务，再暂停。"""
    kind = _PAUSED_KIND[action]
    if kind == "claimed_candidate":
        engine, iid = _candidate_engine()
        tid = _task_of(engine, iid).id
        engine.task.claim(tid, user="u_bob")
        scene = Scene(engine, iid, tid, "u_bob")
    else:
        scene = _scene(kind)
    scene.engine.runtime.pause_process(scene.instance_id, actor="admin")
    return scene


@pytest.mark.parametrize("action", [a for a in ACTIONS if a != "mark_cc_read"], ids=lambda v: v)
def test_paused_instance_rejects_action_with_reason(action: str) -> None:
    """实例暂停期间，除了传阅标记已读之外的每个动作都必须被拒，并说明「实例已暂停」。"""
    scene = _paused_scene(action)
    before = _snapshot(scene)
    with pytest.raises(TaskNotAvailableError, match="暂停") as excinfo:
        _CALLS[action](scene, scene.actor)
    assert str(excinfo.value).strip()
    assert _snapshot(scene) == before


def test_paused_instance_cc_read_is_pending_decision() -> None:
    """规则未定：暂停实例上传阅件仍可标记已读（现状放行）。

    手册没有说传阅件的「已读」是否属于被暂停挡住的动作。这里不钉住任何一边：
    现状是放行，是否要拦由产品拍板；拍板后把这条换成对应的断言并更新 PENDING。
    """
    scene = _paused_scene("mark_cc_read")
    _CALLS["mark_cc_read"](scene, scene.actor)  # 现状：放行
    assert scene.engine.task.list_cc_tasks(recipient="u_cc")[0].is_read is True
