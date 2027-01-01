"""结构矩阵边缘格补齐批：动作 × 流程结构（方法论第二批，2027-01-01）。

来源：`docs/product/testing-methodology.md` 附录 E 第 1 项——结构矩阵 56 格里
15 格标着「还没探」：转办 / 加签 / 协办 / 咨询 与 循环、并行分支、子流程、
多实例子流程的组合，外加驳回 × 循环。本文件逐格补规则测试，并把格子从
`test_structure_matrix.py::UNTRIED` 迁到 `_COVERED`。

每条规则一句话（措辞依据手册第 6 章与 kernel-v2 spec §5.1）：

- 转办只换**当前这一轮、这个节点**的一席：票随人走；兄弟臂、兄弟子实例、
  后续轮次都不动。
- 加签人各占一票，只进**当前这一轮、这个节点**的分母；兄弟臂、兄弟子实例、
  后续轮次都不动。
- 协办是独立任务、不阻塞不占票；主任务终态同事务收口，不跨轮、不跨实例残留。
- 咨询只挂起发起人那张待办；兄弟臂、兄弟子实例照常办；交回即解禁，不跨轮残留。
- 驳回退回来源节点重办一轮；复活名单取最近一轮，旧轮的人不重复进名单。

写法遵循方法论：断言只看七样用户可见面（待办、已办、变量、事件、路由、
到期时间、轮次）；每条至少一句「没发生什么」；操作后走到结束。
"""

from __future__ import annotations

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessVariable
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.errors import TaskNotAvailableError


@pytest.fixture
def engine() -> ProcessEngine:
    return ProcessEngine()


# —— 共用图纸 ——


def _parallel_branch(engine: ProcessEngine) -> str:
    """start → all_match 分流（两臂各一个待办）→ all 汇聚 → end。"""
    engine.repository.deploy(
        FlowBuilder("sm_parallel", "并行分支")
        .start()
        .branch("fork", "分流", route_mode="all_match")
        .user_task("arm_a", assignee="'u_dave'")
        .user_task("arm_b", assignee="'u_chen'")
        .user_task("join", assignee="'u_jo'", advance_policy="all")
        .end("done", "结束")
        .connect("start", "fork")
        .flow("fork", "arm_a", condition="true")
        .flow("fork", "arm_b", condition="true")
        .connect("arm_a", "join")
        .connect("arm_b", "join")
        .connect("join", "done")
        .build()
    )
    return "sm_parallel"


def _loop(engine: ProcessEngine) -> str:
    """start → apply（Dave）→ review（Chen）→ 环回闸门：apply 跑不到两轮就再来一遍。"""
    engine.repository.deploy(
        FlowBuilder("sm_loop", "条件环回")
        .start()
        .user_task("apply", "申请", assignee="'u_dave'")
        .user_task("review", "复核", assignee="'u_chen'")
        .branch("gate", "环回闸门")
        .end("done", "结束")
        .connect("start", "apply")
        .connect("apply", "review")
        .connect("review", "gate")
        .flow("gate", "apply", condition='node("apply").runs < 2')
        .flow("gate", "done", default=True)
        .build()
    )
    return "sm_loop"


def _call_subprocess(engine: ProcessEngine) -> str:
    """父：start → 子流程 → end；子：start → confirm（Dave）→ end。"""
    engine.repository.deploy(
        FlowBuilder("sm_call_child", "子流程")
        .start()
        .user_task("confirm", "确认", assignee="'u_dave'")
        .end("done", "结束")
        .connect("start", "confirm")
        .connect("confirm", "done")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("sm_call_parent", "父流程")
        .start()
        .call_activity("sub", "子流程", process_code="sm_call_child")
        .end("done", "结束")
        .connect("start", "sub")
        .connect("sub", "done")
        .build()
    )
    return "sm_call_parent"


def _mi_subprocess(engine: ProcessEngine) -> str:
    """父：按资产清单逐项开子流程；子：start → confirm（按资产保管人）→ end。"""
    engine.repository.deploy(
        FlowBuilder("sm_mi_child", "逐项确认")
        .start()
        .user_task("confirm", "确认", assignee="asset.keeper")
        .end("done", "结束")
        .connect("start", "confirm")
        .connect("confirm", "done")
        .build(variables=[ProcessVariable(name="asset", type="object")])
    )
    engine.repository.deploy(
        FlowBuilder("sm_mi_parent", "资产交接")
        .start()
        .call_activity(
            "each",
            "逐项确认",
            process_code="sm_mi_child",
            multi_instance={"items": ["assets"]},
            input_mappings={"asset": "item"},
        )
        .end("done", "结束")
        .connect("start", "each")
        .connect("each", "done")
        .build(variables=[ProcessVariable(name="assets", type="list")])
    )
    return "sm_mi_parent"


# —— 取数助手（只读七样可见面）——


def _ready(engine: ProcessEngine, instance_id: str, *, task_type: str = "approval") -> list:
    return [t for t in engine.task.list_tasks(instance_id=instance_id) if t.task_type == task_type]


def _one(engine: ProcessEngine, instance_id: str, assignee: str, *, task_type: str = "approval"):
    hits = [t for t in _ready(engine, instance_id, task_type=task_type) if t.assignee == assignee]
    assert len(hits) == 1, f"{assignee} 应恰好有一条 {task_type} 待办，实际 {len(hits)} 条"
    return hits[0]


def _assignees(engine: ProcessEngine, instance_id: str) -> list[str]:
    return sorted(t.assignee or "" for t in _ready(engine, instance_id))


def _children(engine: ProcessEngine, instance_id: str) -> list:
    return [
        row
        for row in engine.history.instances(include_simulated=True)
        if row.parent_id == instance_id
    ]


def _child_of(engine: ProcessEngine, instance_id: str, assignee: str) -> str:
    """按待办归属找出某个子实例（多子实例断言用）。"""
    hits = [
        row.id
        for row in _children(engine, instance_id)
        if any(t.assignee == assignee and t.task_type == "approval" for t in _ready(engine, row.id))
    ]
    assert len(hits) == 1, f"应恰好有一个子实例挂着 {assignee} 的待办，实际 {len(hits)} 个"
    return hits[0]


# —— 驳回 × 循环 ——


def test_reject_in_loop_second_round_returns_to_source_and_reruns(engine: ProcessEngine) -> None:
    """循环第二轮被驳回：退回来源节点再办一轮，前一轮的已办记录原样保留。"""
    code = _loop(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")  # 第 1 轮
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")  # 回到第 2 轮
    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    review = _one(engine, iid, "u_chen")

    engine.task.reject(review.id, actor="u_chen", comment="金额算错了")  # 第 2 轮被驳回

    # 该发生的：来源节点 apply 出现一条新待办（Dave 重办第 3 轮）
    assert _assignees(engine, iid) == ["u_dave"]
    assert _one(engine, iid, "u_dave").activity_code == "apply"
    # 不动的：第 1 轮的同意记录还在，驳回只追加在 review 名下
    review_rows = [row for row in engine.history.task_history(iid) if row.activity_code == "review"]
    assert [row.outcome for row in review_rows] == ["agree", "reject"]
    apply_rows = [row for row in engine.history.task_history(iid) if row.activity_code == "apply"]
    assert [row.outcome for row in apply_rows] == ["agree", "agree"]

    # 重办到底：第 3 轮 apply → review，环回条件已满两轮，走默认边到结束
    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"
    assert engine.task.list_tasks(instance_id=iid) == []
    rounds = [t for t in engine.history.tokens(iid) if t.activity_code == "apply"]
    assert len(rounds) == 3  # 第 1、2 轮 + 驳回重办的第 3 轮，不多不少


# —— 转办 × 并行分支 / 多实例子流程 / 循环 ——


def test_transfer_in_parallel_branch_leaves_sibling_arm_untouched(engine: ProcessEngine) -> None:
    """并行分支一条臂转办：只换这条臂的办理人，另一条臂的任务原样不动，汇聚照常放行。"""
    code = _parallel_branch(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    sibling_before = _one(engine, iid, "u_chen")

    engine.task.transfer(_one(engine, iid, "u_dave").id, to_user="u_mike", actor="u_dave")

    # 该发生的：这条臂换成 Mike 的待办
    assert _assignees(engine, iid) == ["u_chen", "u_mike"]
    # 不动的：兄弟臂还是原来那条待办（同 id 同办理人），Chen 没被通知也没被重派
    assert _one(engine, iid, "u_chen").id == sibling_before.id

    engine.task.complete(_one(engine, iid, "u_mike").id, actor="u_mike")
    # 不提前的：汇聚在两条臂都完成前不得出现待办
    assert _assignees(engine, iid) == ["u_chen"]
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    engine.task.complete(_one(engine, iid, "u_jo").id, actor="u_jo")

    assert engine.runtime.get_instance(iid).state == "completed"


def test_transfer_in_one_mi_child_leaves_other_children_untouched(engine: ProcessEngine) -> None:
    """多实例子流程里转办一个子实例的任务：其余子实例的办理人不动，父流程照常走完。"""
    code = _mi_subprocess(engine)
    iid = engine.runtime.start_process(
        code,
        start_user="u_start",
        variables={
            "assets": [
                {"code": "laptop", "keeper": "u_dave"},
                {"code": "badge", "keeper": "u_chen"},
            ]
        },
    )
    dave_child = _child_of(engine, iid, "u_dave")
    chen_child = _child_of(engine, iid, "u_chen")
    chen_task_before = _one(engine, chen_child, "u_chen")

    engine.task.transfer(_one(engine, dave_child, "u_dave").id, to_user="u_mike", actor="u_dave")

    # 该发生的：只有 Dave 那个子实例换人
    assert _assignees(engine, dave_child) == ["u_mike"]
    # 不动的：Chen 的子实例同一条待办没被重建、没被收走
    assert _ready(engine, chen_child) == [chen_task_before]
    assert _one(engine, chen_child, "u_chen").id == chen_task_before.id

    engine.task.complete(_one(engine, dave_child, "u_mike").id, actor="u_mike")
    assert engine.runtime.get_instance(iid).state == "running"  # 另一个子还没完
    engine.task.complete(_one(engine, chen_child, "u_chen").id, actor="u_chen")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert [c.state for c in _children(engine, iid)] == ["completed", "completed"]


def test_transfer_in_loop_does_not_carry_to_next_round(engine: ProcessEngine) -> None:
    """循环里第一轮把复核转给别人：转办只算这一轮，第二轮仍按定义派回 Chen。"""
    code = _loop(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.transfer(_one(engine, iid, "u_chen").id, to_user="u_mike", actor="u_chen")
    # 该发生的：Chen 的待办收走，这一轮只剩 Mike 的
    assert _assignees(engine, iid) == ["u_mike"]
    engine.task.complete(_one(engine, iid, "u_mike").id, actor="u_mike")  # 回到第 2 轮

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    # 该发生的：第二轮的复核任务派给定义里的 Chen
    second_round = _one(engine, iid, "u_chen")
    assert second_round.activity_code == "review"
    # 不动的：Mike 手上没有第二轮待办，转办没跨轮延续
    assert [t for t in _ready(engine, iid) if t.assignee == "u_mike"] == []

    engine.task.complete(second_round.id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"


# —— 加签 × 并行分支 / 多实例子流程 / 循环 ——


def test_add_countersigner_in_parallel_branch_only_grows_that_arm(engine: ProcessEngine) -> None:
    """并行分支一条臂加签：加签人只进这条臂的分母，另一条臂不动，汇聚等两条臂都齐。"""
    code = _parallel_branch(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    sibling_before = _one(engine, iid, "u_chen")

    engine.task.add_countersigner(_one(engine, iid, "u_dave").id, ["u_mike"], actor="u_dave")

    # 该发生的：这条臂多出 Mike 的一票
    assert _assignees(engine, iid) == ["u_chen", "u_dave", "u_mike"]
    # 不动的：另一条臂同一条待办，没被加签波及
    assert _one(engine, iid, "u_chen").id == sibling_before.id

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    # 加签人是必要票：他不办，这条臂不算齐
    assert "u_mike" in _assignees(engine, iid)
    engine.task.complete(_one(engine, iid, "u_mike").id, actor="u_mike")
    # 不提前的：另一条臂没办完，汇聚待办不得出现
    assert _assignees(engine, iid) == ["u_chen"]

    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    engine.task.complete(_one(engine, iid, "u_jo").id, actor="u_jo")
    assert engine.runtime.get_instance(iid).state == "completed"


def test_add_countersigner_in_one_mi_child_leaves_other_children_untouched(
    engine: ProcessEngine,
) -> None:
    """多实例子流程里加签一个子实例：其余子实例名单不动，各子办完父流程才结束。"""
    code = _mi_subprocess(engine)
    iid = engine.runtime.start_process(
        code,
        start_user="u_start",
        variables={
            "assets": [
                {"code": "laptop", "keeper": "u_dave"},
                {"code": "badge", "keeper": "u_chen"},
            ]
        },
    )
    dave_child = _child_of(engine, iid, "u_dave")
    chen_child = _child_of(engine, iid, "u_chen")

    engine.task.add_countersigner(_one(engine, dave_child, "u_dave").id, ["u_mike"], actor="u_dave")

    # 该发生的：Dave 的子实例多一票；不动的：Chen 的子实例还是一个人
    assert _assignees(engine, dave_child) == ["u_dave", "u_mike"]
    assert _assignees(engine, chen_child) == ["u_chen"]

    engine.task.complete(_one(engine, dave_child, "u_dave").id, actor="u_dave")
    assert _assignees(engine, dave_child) == ["u_mike"]  # 加签人是必要票
    engine.task.complete(_one(engine, dave_child, "u_mike").id, actor="u_mike")
    assert engine.runtime.get_instance(iid).state == "running"
    engine.task.complete(_one(engine, chen_child, "u_chen").id, actor="u_chen")

    assert engine.runtime.get_instance(iid).state == "completed"


def test_add_countersigner_in_loop_does_not_carry_to_next_round(engine: ProcessEngine) -> None:
    """循环第一轮加签：加签人只在第一轮占票，第二轮回到该节点按定义只派 Dave。"""
    code = _loop(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")

    engine.task.add_countersigner(_one(engine, iid, "u_dave").id, ["u_mike"], actor="u_dave")
    assert _assignees(engine, iid) == ["u_dave", "u_mike"]

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_mike").id, actor="u_mike")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")  # 进第 2 轮

    # 该发生的：第二轮 apply 只有 Dave；不动的：加签人没有第二轮待办
    assert _assignees(engine, iid) == ["u_dave"]
    assert _one(engine, iid, "u_dave").activity_code == "apply"

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"


# —— 协办 × 并行分支 / 子流程 / 多实例子流程 / 循环 ——


def test_assist_in_parallel_branch_does_not_block_and_is_cancelled_on_complete(
    engine: ProcessEngine,
) -> None:
    """并行分支一条臂上协办：协办独立、不卡这条臂也不动另一条臂；主任务办结时自动收口。"""
    code = _parallel_branch(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    sibling_before = _one(engine, iid, "u_chen")

    engine.task.assist(_one(engine, iid, "u_dave").id, ["u_helen"], actor="u_dave")

    # 该发生的：Helen 有一条协办待办；不动的：主任务照常可办、兄弟臂没变
    assert _one(engine, iid, "u_helen", task_type="assist").activity_code == "arm_a"
    assert "complete" in _one(engine, iid, "u_dave").available_actions
    assert _one(engine, iid, "u_chen").id == sibling_before.id

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")

    # 主任务办结：未交回的协办同事务收口，不是脏待办
    assert _ready(engine, iid, task_type="assist") == []
    assist_rows = [
        row
        for row in engine.history.task_history(iid)
        if row.task_type == "assist" and row.assignee == "u_helen"
    ]
    assert [row.outcome for row in assist_rows] == ["assist_cancel"]

    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    engine.task.complete(_one(engine, iid, "u_jo").id, actor="u_jo")
    assert engine.runtime.get_instance(iid).state == "completed"


def test_assist_in_call_subprocess_stays_inside_child_and_is_cancelled(
    engine: ProcessEngine,
) -> None:
    """子流程里的协办留在子实例、不泄漏到父流程；子任务办结时收口，父子一起走到结束。"""
    code = _call_subprocess(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    (child,) = _children(engine, iid)

    engine.task.assist(_one(engine, child.id, "u_dave").id, ["u_helen"], actor="u_dave")

    # 该发生的：协办任务挂在子实例；不动的：父流程没有多出待办
    assist = _one(engine, child.id, "u_helen", task_type="assist")
    assert assist.instance_id == child.id
    assert engine.task.list_tasks(instance_id=iid) == []

    engine.task.complete(_one(engine, child.id, "u_dave").id, actor="u_dave")

    assert _ready(engine, child.id, task_type="assist") == []
    assist_rows = [
        row
        for row in engine.history.task_history(child.id)
        if row.task_type == "assist" and row.assignee == "u_helen"
    ]
    assert [row.outcome for row in assist_rows] == ["assist_cancel"]
    assert engine.runtime.get_instance(child.id).state == "completed"
    assert engine.runtime.get_instance(iid).state == "completed"
    assert all(t.assignee != "u_helen" for t in engine.task.list_tasks())


def test_assist_in_one_mi_child_does_not_leak_to_siblings(engine: ProcessEngine) -> None:
    """多实例子流程里协办一个子实例：协办不落到兄弟子实例，主子任务办结时收口。"""
    code = _mi_subprocess(engine)
    iid = engine.runtime.start_process(
        code,
        start_user="u_start",
        variables={
            "assets": [
                {"code": "laptop", "keeper": "u_dave"},
                {"code": "badge", "keeper": "u_chen"},
            ]
        },
    )
    dave_child = _child_of(engine, iid, "u_dave")
    chen_child = _child_of(engine, iid, "u_chen")

    engine.task.assist(_one(engine, dave_child, "u_dave").id, ["u_helen"], actor="u_dave")

    # 该发生的：协办只在 Dave 的子实例；不动的：Chen 的子实例没有协办
    assert _ready(engine, dave_child, task_type="assist")[0].assignee == "u_helen"
    assert _ready(engine, chen_child, task_type="assist") == []

    engine.task.complete(_one(engine, dave_child, "u_dave").id, actor="u_dave")
    assert _ready(engine, dave_child, task_type="assist") == []  # 主任务办结即收口
    engine.task.complete(_one(engine, chen_child, "u_chen").id, actor="u_chen")

    assert engine.runtime.get_instance(iid).state == "completed"
    assert all(t.assignee != "u_helen" for t in engine.task.list_tasks())


def test_assist_in_loop_is_cancelled_when_round_ends(engine: ProcessEngine) -> None:
    """循环第一轮发起的协办随该轮主任务办结收口，第二轮不是脏待办。"""
    code = _loop(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")

    engine.task.assist(_one(engine, iid, "u_dave").id, ["u_helen"], actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")

    assert _ready(engine, iid, task_type="assist") == []
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")  # 进第 2 轮

    # 不动的：第二轮开局只有主任务，Helen 没有待办
    assert _assignees(engine, iid) == ["u_dave"]
    assert [t for t in engine.task.list_tasks(instance_id=iid) if t.assignee == "u_helen"] == []

    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"


# —— 咨询 × 并行分支 / 子流程 / 多实例子流程 / 循环 ——


def test_consult_in_parallel_branch_holds_only_that_arm(engine: ProcessEngine) -> None:
    """并行分支一条臂上咨询：只挂起这条臂，另一条臂照常办完；意见交回后汇聚放行。"""
    code = _parallel_branch(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    dave_task = _one(engine, iid, "u_dave")

    consult = engine.task.consult(dave_task.id, ["u_nina"], actor="u_dave")[0]

    # 该发生的：Dave 的待办被挂起；不动的：Chen 那条臂照常可办
    assert _one(engine, iid, "u_dave").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(dave_task.id, actor="u_dave")
    assert "complete" in _one(engine, iid, "u_chen").available_actions

    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    # 不提前的：Dave 那条臂还挂着，汇聚不得出现
    assert _assignees(engine, iid) == ["u_dave"]

    engine.task.complete_consult(consult.id, actor="u_nina")
    assert "complete" in _one(engine, iid, "u_dave").available_actions
    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_jo").id, actor="u_jo")

    assert engine.runtime.get_instance(iid).state == "completed"


def test_consult_in_call_subprocess_holds_child_not_parent(engine: ProcessEngine) -> None:
    """子流程里的咨询只挂起子实例的任务，父流程不会提前完成；交回办结后父子一起结束。"""
    code = _call_subprocess(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    (child,) = _children(engine, iid)
    dave_task = _one(engine, child.id, "u_dave")

    consult = engine.task.consult(dave_task.id, ["u_nina"], actor="u_dave")[0]

    # 该发生的：子任务被挂起；不动的：父流程还在跑、没有待办，也不提前完成
    assert _one(engine, child.id, "u_dave").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(dave_task.id, actor="u_dave")
    assert engine.runtime.get_instance(iid).state == "running"
    assert engine.task.list_tasks(instance_id=iid) == []
    assert consult.instance_id == child.id

    engine.task.complete_consult(consult.id, actor="u_nina")
    engine.task.complete(_one(engine, child.id, "u_dave").id, actor="u_dave")

    assert engine.runtime.get_instance(child.id).state == "completed"
    assert engine.runtime.get_instance(iid).state == "completed"


def test_consult_in_one_mi_child_does_not_hold_siblings(engine: ProcessEngine) -> None:
    """多实例子流程里咨询一个子实例：兄弟子实例照常办完，父流程等所有子结束。"""
    code = _mi_subprocess(engine)
    iid = engine.runtime.start_process(
        code,
        start_user="u_start",
        variables={
            "assets": [
                {"code": "laptop", "keeper": "u_dave"},
                {"code": "badge", "keeper": "u_chen"},
            ]
        },
    )
    dave_child = _child_of(engine, iid, "u_dave")
    chen_child = _child_of(engine, iid, "u_chen")
    dave_task = _one(engine, dave_child, "u_dave")

    consult = engine.task.consult(dave_task.id, ["u_nina"], actor="u_dave")[0]

    # 该发生的：Dave 的子任务被挂起；不动的：Chen 的子实例照常办完
    assert _one(engine, dave_child, "u_dave").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(dave_task.id, actor="u_dave")
    assert "complete" in _one(engine, chen_child, "u_chen").available_actions
    engine.task.complete(_one(engine, chen_child, "u_chen").id, actor="u_chen")
    assert engine.runtime.get_instance(chen_child).state == "completed"
    assert engine.runtime.get_instance(iid).state == "running"

    engine.task.complete_consult(consult.id, actor="u_nina")
    engine.task.complete(_one(engine, dave_child, "u_dave").id, actor="u_dave")

    assert engine.runtime.get_instance(dave_child).state == "completed"
    assert engine.runtime.get_instance(iid).state == "completed"


def test_consult_in_loop_is_not_replayed_in_next_round(engine: ProcessEngine) -> None:
    """循环第一轮的咨询交回后才办结；第二轮回到该节点不再被挂起、也不用重复交回。"""
    code = _loop(engine)
    iid = engine.runtime.start_process(code, start_user="u_start")
    dave_task = _one(engine, iid, "u_dave")

    consult = engine.task.consult(dave_task.id, ["u_nina"], actor="u_dave")[0]

    # 该发生的：主任务被挂起；不动的：咨询未交回时不能办结
    assert _one(engine, iid, "u_dave").available_actions == []
    with pytest.raises(TaskNotAvailableError, match="咨询"):
        engine.task.complete(dave_task.id, actor="u_dave")

    engine.task.complete_consult(consult.id, actor="u_nina")
    engine.task.complete(_one(engine, iid, "u_dave").id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")  # 进第 2 轮

    # 该发生的：第二轮主任务直接可办；不动的：没有遗留的咨询任务/意见待交回
    second = _one(engine, iid, "u_dave")
    assert "complete" in second.available_actions
    assert [t for t in engine.task.list_tasks(instance_id=iid) if t.assignee == "u_nina"] == []

    engine.task.complete(second.id, actor="u_dave")
    engine.task.complete(_one(engine, iid, "u_chen").id, actor="u_chen")
    assert engine.runtime.get_instance(iid).state == "completed"
