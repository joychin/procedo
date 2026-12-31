"""子流程同步 / 异步收口（2027-01-01，同步异步收口批 1）。

来源：方案 docs_research/同步异步实施方案-2026-12-31.md §2（拍板记录第 5 条 + 第二轮
复核 + 第三轮确认）。call_activity 采用 BPM 引擎 reusable sub-process 的两属性模型：
``wait_for_completion``（父令牌等不等子结算）× ``independent``（父被终止 / 取消 /
撤回时子是否一并取消）。四组合三种合法：等 + 绑树（缺省＝现行行为）、等 + 独立、
不等 + 独立；不等 + 绑树非法。

钉死：设计期五条规则与旧键 ``is_synchronous`` 拒绝（true / false 一律、未写不报）、
执行语义（不等＝父立即路由、子跑完只落事件；MI + 不等 N 个子仍全部创建激活）、
归属永不断链、``independent`` 列创建时定格、级联各路径 ×（绑树照砍 / 独立不砍）、
MI 提前收工的独立子防御、整笔重放不产生孤儿独立子。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm.exc import StaleDataError

from procedo.api import (
    EngineConfig,
    FlowBuilder,
    InvalidDefinition,
    ProcessEngine,
    create_registry,
    validate_definition,
)
from procedo.definitions.definition import dump_definition, load_definition
from procedo.engine.pipeline.engine import ProcessEngine as Engine
from procedo.persistence.orm import ProcessInstanceRow, TokenRow


class FakeClock:
    def __init__(self) -> None:
        self.value = datetime(2026, 1, 1, 9, 0, 0)

    def __call__(self) -> datetime:
        return self.value

    def advance_minutes(self, minutes: int) -> None:
        self.value += timedelta(minutes=minutes)


# —— 夹具 ——


def _child_human() -> FlowBuilder:
    """子流程：进来就停在人工任务上（父侧可观察「子未结算」）。"""
    return (
        FlowBuilder("sa_child")
        .start()
        .user_task("c_work", "子内办理", assignee="'uc'")
        .end("c_end")
        .connect("start", "c_work")
        .connect("c_work", "c_end")
    )


def _child_auto() -> FlowBuilder:
    """子流程：纯自动，启动命令内即跑完（激活期同步完结，走 resume_parent 嵌套路径）。"""
    return FlowBuilder("sa_auto_child").start().end().connect("start", "end")


def _parent(code: str, child: str = "sa_child", **fields: Any) -> FlowBuilder:
    return (
        FlowBuilder(code)
        .start()
        .call_activity("call", "调子流程", process_code=child, **fields)
        .end("p_end", "父结束")
        .connect("start", "call")
        .connect("call", "p_end")
    )


def _rows(engine: Engine, parent_id: str) -> list[ProcessInstanceRow]:
    with engine.session_factory() as session:
        return list(
            session.query(ProcessInstanceRow)
            .filter(ProcessInstanceRow.parent_id == parent_id)
            .order_by(ProcessInstanceRow.started_at, ProcessInstanceRow.id)
            .all()
        )


def _row(engine: Engine, instance_id: str) -> ProcessInstanceRow | None:
    with engine.session_factory() as session:
        return session.get(ProcessInstanceRow, instance_id)


def _token(engine: Engine, iid: str, code: str) -> TokenRow:
    with engine.session_factory() as session:
        return next(
            t
            for t in session.query(TokenRow).filter(TokenRow.instance_id == iid).all()
            if t.activity_code == code
        )


def _child_states(engine: Engine, parent_id: str) -> list[str]:
    return [row.state for row in _rows(engine, parent_id)]


def _task(engine: Engine, iid: str, code: str) -> Any:
    return next(t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == code)


def _rules(definition: Any) -> set[str]:
    return {issue.rule for issue in validate_definition(definition, create_registry())}


# —— 校验（设计期 ERROR，拦发布）——


def test_four_combinations_three_legal():
    """四组合三种合法：等+绑树（缺省）/ 等+独立 / 不等+独立 零告警；不等+绑树 ERROR。"""
    assert _rules(_parent("p_wait_bound").build(create_registry())) == set()
    assert _rules(_parent("p_wait_indep", independent=True).build(create_registry())) == set()
    nowait = _parent("p_nowait_indep", wait_for_completion=False, independent=True).build(
        create_registry()
    )
    assert _rules(nowait) == set()
    assert _rules(
        _parent("p_nowait_bound", wait_for_completion=False).build(create_registry())
    ) == {"call_activity.detached_bound"}


def test_output_mappings_require_wait():
    """不等却写输出映射：没有结果回传，不能静默丢弃。"""
    rules = _rules(
        _parent(
            "p_out", wait_for_completion=False, independent=True, output_mappings={"got": "1"}
        ).build(create_registry())
    )
    assert "call_activity.output_without_wait" in rules


def test_mi_completion_requires_wait():
    """不等却配 MI 提前收工：父不等时阈值无意义；MI + 不等 + completion=all 合法
    （按 BPM 引擎 保留：发起即走的展开）。"""
    early = _parent(
        "p_mi_wait",
        wait_for_completion=False,
        independent=True,
        multi_instance={"items": ["[1, 2]"], "completion": "child_completed >= 1"},
    ).build(create_registry())
    assert "call_activity.mi_completion_without_wait" in _rules(early)
    ok = _parent(
        "p_mi_ok", wait_for_completion=False, independent=True, multi_instance={"items": ["[1, 2]"]}
    ).build(create_registry())
    assert _rules(ok) == set()


def test_mi_completion_conflicts_with_independent():
    """独立 + MI 提前收工（已拍板 ERROR）：提前收工会砍掉用户显式要求独立的子实例。"""
    rules = _rules(
        _parent(
            "p_mi_indep",
            independent=True,
            multi_instance={"items": ["[1, 2]"], "completion": "child_completed >= 1"},
        ).build(create_registry())
    )
    assert "call_activity.mi_completion_with_independent" in rules


def test_legacy_is_synchronous_rejected_whatever_the_value():
    """旧键拒绝：true / false 一律 ERROR；未写该键的节点不报（钉住 model_extra 检测写法
    ——getattr 对 false 落袋的值会漏报、对未写的节点会误报）。"""
    for value in (True, False):
        rules = _rules(_parent("p_legacy", is_synchronous=value).build(create_registry()))
        assert "call_activity.legacy_is_synchronous" in rules, value
    assert "call_activity.legacy_is_synchronous" not in _rules(
        _parent("p_clean").build(create_registry())
    )


def test_deploy_rejects_detached_bound_and_legacy_key():
    """发布被拒：不等 + 绑树、旧键都过不了 assert_deployable。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        with pytest.raises(InvalidDefinition, match="detached_bound"):
            engine.repository.deploy(_parent("p_nb", wait_for_completion=False).build())
        with pytest.raises(InvalidDefinition, match="legacy_is_synchronous"):
            engine.repository.deploy(_parent("p_old", is_synchronous=True).build())
    finally:
        engine.close()


def test_pre_deploy_issues_report_legacy_key_once():
    """发布前预演 = 设计时 + 部署期：部署期的旧键双保险与设计期是同一条规则，
    预演里不能重复出现两遍。"""
    engine = ProcessEngine()
    try:
        issues = engine.repository.pre_deploy_issues(_parent("p_dup", is_synchronous=False).build())
        legacy = [i for i in issues if i.rule == "call_activity.legacy_is_synchronous"]
        assert len(legacy) == 1 and str(legacy[0].level) == "error"
    finally:
        engine.close()


def test_deploy_time_check_rejects_legacy_key_as_error_even_unstrict():
    """部署期双保险：直接跑 check_deploy_references（缺省非 strict、其余规则只 WARNING）
    旧键仍须是 ERROR——不能走 issue(default=WARNING) 的缺省路径。"""
    from procedo.definitions.validator import IssueLevel
    from procedo.definitions.validator_deploy import check_deploy_references

    engine = ProcessEngine()
    try:
        issues = engine.execute(
            lambda ctx: check_deploy_references(
                _parent("p_dep", "nope", is_synchronous=True).build(),
                session=ctx.session,
                handlers=(),
            )
        )
        levels = {i.rule: i.level for i in issues}
        assert levels["call_activity.legacy_is_synchronous"] == IssueLevel.ERROR
        # 其余部署期规则的缺省级别不变（目标未发布：binding=latest → WARNING）
        assert levels["call_activity.target_unpublished"] == IssueLevel.WARNING
    finally:
        engine.close()


# —— 执行语义 ——


def test_nowait_parent_routes_immediately_and_child_keeps_running():
    """不等 + 独立：父令牌立即完成并路由、父实例可先 completed；子继续跑，
    子跑完只落 sub_process_completed 事件，不打扰已完结的父。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(
            _parent("p_fw", wait_for_completion=False, independent=True).build()
        )
        iid = engine.runtime.start_process("p_fw", start_user="u0")
        assert engine.runtime.get_instance(iid).state == "completed"
        children = _rows(engine, iid)
        assert [c.state for c in children] == ["running"]
        child = children[0]
        assert child.parent_id == iid and child.parent_token_id is not None  # 归属不断链
        engine.task.complete(_task(engine, child.id, "c_work").id, actor="uc")
        assert engine.runtime.get_instance(child.id).state == "completed"
        assert engine.runtime.get_instance(iid).state == "completed"
        assert "sub_process_completed" in [
            e.event_name for e in engine.history.events(iid, limit=None)
        ]
    finally:
        engine.close()


def test_nowait_child_output_never_reaches_parent():
    """不等＝发起即走、不回传：子流程里写出的变量不会进父实例。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(
            _parent("p_fw2", wait_for_completion=False, independent=True).build()
        )
        iid = engine.runtime.start_process("p_fw2", start_user="u0")
        child = _rows(engine, iid)[0]
        engine.task.complete(_task(engine, child.id, "c_work").id, actor="uc", variables={"got": 1})
        assert "got" not in engine.runtime.variables_of(iid)
    finally:
        engine.close()


@pytest.mark.parametrize(
    "action,expected", [("terminate_process", "terminated"), ("cancel_process", "cancelled")]
)
def test_wait_independent_child_survives_parent_terminal(action: str, expected: str):
    """等 + 独立：父终止 / 取消后子存活，归属仍可查，子自己能办完；级联清单为空。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(_parent("p_wi", independent=True).build())
        iid = engine.runtime.start_process("p_wi", start_user="u0")
        child = _rows(engine, iid)[0]
        assert engine.runtime.get_instance(iid).state == "running"

        getattr(engine.runtime, action)(iid, actor="admin", reason="父没了")
        assert engine.runtime.get_instance(iid).state == expected
        assert engine.runtime.get_instance(child.id).state == "running"
        assert _row(engine, child.id).parent_id == iid  # 父指针仍在
        engine.task.complete(_task(engine, child.id, "c_work").id, actor="uc")
        assert engine.runtime.get_instance(child.id).state == "completed"
        cascaded = [
            e.payload.get("cascaded_instances")
            for e in engine.history.events(iid, limit=None)
            if e.event_name in ("process_terminated", "process_cancelled")
        ]
        assert cascaded == [[]]  # 独立子没被砍
    finally:
        engine.close()


def test_wait_bound_child_still_cascades_on_terminate():
    """等 + 绑树（缺省）＝现行行为回归：父终止，子一并 terminated、子侧待办撤销。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(_parent("p_wb").build())
        iid = engine.runtime.start_process("p_wb", start_user="u0")
        assert engine.runtime.get_instance(iid).state == "running"
        engine.runtime.terminate_process(iid, actor="admin", reason="砍树")
        assert _child_states(engine, iid) == ["terminated"]
        assert engine.task.list_tasks(instance_id=_rows(engine, iid)[0].id) == []
    finally:
        engine.close()


def test_mi_nowait_creates_and_activates_all_children():
    """MI + 不等（钉子）：父先 completed，N 个子实例仍全部被创建并激活——
    子同步完结经 resume_parent 嵌套触发父完结时，fan-out 的余下兄弟不得丢。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_auto().build())
        engine.repository.deploy(
            _parent(
                "p_mi_fw",
                "sa_auto_child",
                wait_for_completion=False,
                independent=True,
                multi_instance={"items": ["[1, 2, 3]"]},
            ).build()
        )
        iid = engine.runtime.start_process("p_mi_fw", start_user="u0")
        assert engine.runtime.get_instance(iid).state == "completed"
        children = _rows(engine, iid)
        assert [c.state for c in children] == ["completed"] * 3
        assert sorted(c.parent_index for c in children) == [0, 1, 2]
        assert all(c.independent for c in children)
    finally:
        engine.close()

    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(
            _parent(
                "p_mi_fw2",
                wait_for_completion=False,
                independent=True,
                multi_instance={"items": ["[1, 2]"]},
            ).build()
        )
        iid = engine.runtime.start_process("p_mi_fw2", start_user="u0")
        assert engine.runtime.get_instance(iid).state == "completed"
        assert _child_states(engine, iid) == ["running", "running"]
        assert len(engine.task.list_tasks(assignee="uc")) == 2
    finally:
        engine.close()


def test_simulation_of_nowait_child_matches_runtime():
    """模拟试跑与真实运行同语义：不等 + 独立的父试跑即 completed，子实例照建。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        spec = dump_definition(
            _parent("p_sim", wait_for_completion=False, independent=True).build(create_registry())
        )
        report = engine.runtime.simulate("p_sim", spec=spec, start_user="sim")
        iid = next(
            r.id
            for r in engine.history.instances(include_simulated=True)
            if r.definition_code == "p_sim"
        )
        assert engine.runtime.get_instance(iid).state == "completed"
        assert _child_states(engine, iid) == ["running"]
        assert report.final_state == "completed"
    finally:
        engine.close()


# —— independent 列：创建时定格 ——


def test_independent_column_set_at_creation_and_frozen():
    """子实例行 independent 与 spec 一致；非子实例恒 False；父定义改版不影响已存在的子。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(_parent("p_col", independent=True).build())
        iid = engine.runtime.start_process("p_col", start_user="u0")
        old_child = _rows(engine, iid)[0]
        assert old_child.independent is True
        assert _row(engine, iid).independent is False  # 非子实例恒 False

        engine.repository.deploy(_parent("p_col", independent=False).build())  # 改版为绑树
        iid2 = engine.runtime.start_process("p_col", start_user="u0")
        assert _rows(engine, iid2)[0].independent is False
        assert _row(engine, old_child.id).independent is True  # 创建时定格
    finally:
        engine.close()


# —— 级联矩阵：绑树照砍 / 独立不砍 ——

_PATHS = [
    "withdraw",
    "reject",
    "racing",
    "instance_completed",
    "admin_cancel_node",
    "admin_move",
    "incident_skip",
    "admin_finish",
    "terminate",
    "cancel_process",
    "deadline_cancel",
    "deadline_terminate",
]
# 各路径下「绑树子」应落的终态
_BOUND_END = {
    "terminate": "terminated",
    "deadline_terminate": "terminated",
}
_PARALLEL = {"racing", "reject", "instance_completed"}


def _matrix_engine(path: str) -> tuple[Engine, FakeClock | None]:
    """时限路径用假钟引擎（到点要 tick），其余默认引擎。"""
    if path.startswith("deadline_"):
        clock = FakeClock()
        return ProcessEngine(EngineConfig(now=clock)), clock
    return ProcessEngine(), None


def _setup(engine: Engine, path: str, independent: bool) -> tuple[str, str | None]:
    """搭好父流程并发起到「call 令牌在等、子实例 running」。

    返回 (父实例 id, 撤回路径要用的 submit 任务 id)——撤回作用于已完成任务，
    其行已入历史表，必须在完成前记下 id。
    """
    fields = {"independent": True} if independent else {}
    code = f"m_{path}"
    engine.repository.deploy(_child_human().build())
    submit_id: str | None = None
    if path in _PARALLEL:
        # submit → 并行 [call → 终点] & [快道/审批 → 终点]；完成 submit 即同时起两臂。
        # instance_completed 让快道通向另一个终点：实例完成时 call 令牌仍在等，
        # 由结束节点的 instance_completed 收尾（与竞速收尾区分）。
        arm = "review" if path == "reject" else "fast"
        arm_end = "end_b" if path == "instance_completed" else "p_end"
        parent = (
            FlowBuilder(code)
            .start()
            .user_task("submit", assignee="'u_m'")
            .branch("split", route_mode="all_match")
            .call_activity("call", process_code="sa_child", **fields)
            .end("p_end")
        )
        if arm == "review":
            parent = parent.user_task("review", assignee="'u_r'", reject_target="submit")
        else:
            parent = parent.user_task("fast", assignee="'u_f'")
        if arm_end == "end_b":
            parent = parent.end("end_b")
        parent = (
            parent.connect("start", "submit")
            .connect("submit", "split")
            .connect("split", "call")
            .connect("split", arm)
            .connect("call", "p_end")
            .connect(arm, arm_end)
            .build()
        )
    elif path == "withdraw":
        parent = (
            FlowBuilder(code)
            .start()
            .user_task("submit", assignee="'u_m'")
            .call_activity("call", process_code="sa_child", **fields)
            .end()
            .connect("start", "submit")
            .connect("submit", "call")
            .connect("call", "end")
            .build()
        )
    else:
        parent = _parent(code, **fields).build()
        if path.startswith("deadline_"):
            parent.deadline = {"after_minutes": 30, "strategy": path.split("_", 1)[1]}
    engine.repository.deploy(parent)
    iid = engine.runtime.start_process(code, start_user="u0")
    if path in _PARALLEL or path == "withdraw":
        submit_id = _task(engine, iid, "submit").id
        engine.task.complete(submit_id, actor="u_m")
    assert _child_states(engine, iid) == ["running"]  # 前置：子确实在跑
    return iid, submit_id


def _trigger(
    engine: Engine, iid: str, path: str, clock: FakeClock | None, submit_id: str | None
) -> None:
    if path == "withdraw":
        assert submit_id is not None
        engine.task.withdraw(submit_id, actor="u_m")
    elif path == "racing":
        engine.task.complete(_task(engine, iid, "fast").id, actor="u_f")
    elif path == "reject":
        engine.task.reject(_task(engine, iid, "review").id, actor="u_r")
    elif path == "instance_completed":
        engine.task.complete(_task(engine, iid, "fast").id, actor="u_f")
    elif path == "admin_cancel_node":
        engine.task.cancel_node(iid, "call", actor="admin")
    elif path == "admin_move":
        engine.runtime.move_token(_token(engine, iid, "call").id, "p_end", actor="admin")
    elif path == "incident_skip":
        # 跳过手术对令牌的取消走 cancel_token 咽喉（cause=incident:skip）——直接经同一
        # 咽喉触发，隔离被测对象（级联过滤）；手术编排本身住 incident_skip，另有测试
        def _command(ctx: Any) -> None:
            token = ctx.session.get(TokenRow, _token(engine, iid, "call").id)
            engine.kernel_for(ctx).cancel_token(
                ctx.session, token, cause="incident:skip", actor="admin"
            )

        engine.execute(_command)
    elif path == "admin_finish":
        engine.task.finish_instance(iid, actor="admin")
    elif path == "terminate":
        engine.runtime.terminate_process(iid, actor="admin", reason="砍树")
    elif path == "cancel_process":
        engine.runtime.cancel_process(iid, actor="admin", reason="作废")
    elif path.startswith("deadline_"):
        assert clock is not None
        clock.advance_minutes(31)
        engine.jobs.tick()
    else:
        raise AssertionError(f"未知路径 {path}")


@pytest.mark.parametrize("independent", [False, True], ids=["bound", "independent"])
@pytest.mark.parametrize("path", _PATHS)
def test_cascade_matrix(path: str, independent: bool):
    """每条级联路径：绑树子被结算（待办撤销）、独立子照跑（待办仍在）。"""
    engine, clock = _matrix_engine(path)
    try:
        iid, submit_id = _setup(engine, path, independent)
        _trigger(engine, iid, path, clock, submit_id)
        expected = "running" if independent else _BOUND_END.get(path, "cancelled")
        assert _child_states(engine, iid) == [expected], (path, independent)
        child = _rows(engine, iid)[0]
        tasks = engine.task.list_tasks(instance_id=child.id)
        assert bool(tasks) is independent, (path, independent, tasks)
        if independent:
            assert _row(engine, child.id).parent_id == iid  # 归属仍可查
    finally:
        engine.close()


def test_independent_subtree_detaches_from_grandparent_terminate():
    """独立子自己的后代归它自己的生命周期：父终止时不进 frontier，孙一并存活。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(_parent("sa_middle", "sa_child").build())  # middle → child
        engine.repository.deploy(_parent("sa_top", "sa_middle", independent=True).build())
        iid = engine.runtime.start_process("sa_top", start_user="u0")
        middle = _rows(engine, iid)[0]
        grand = _rows(engine, middle.id)[0]
        engine.runtime.terminate_process(iid, actor="admin", reason="砍树")
        assert engine.runtime.get_instance(iid).state == "terminated"
        assert engine.runtime.get_instance(middle.id).state == "running"
        assert engine.runtime.get_instance(grand.id).state == "running"
    finally:
        engine.close()


def test_mi_early_finish_keeps_independent_children_in_simulation():
    """草稿直通试跑不跑校验：「独立 + 阈值」的草稿在试跑里也不得砍掉独立子
    （_terminate_running_children 的独立子防御——规则 4 之外的第二道）。"""
    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_auto().build())
        parent = _parent(
            "sim_mi",
            "sa_auto_child",
            independent=True,
            multi_instance={"items": ["[1, 2, 3]"], "completion": "child_completed >= 1"},
        ).build(create_registry())
        assert "call_activity.mi_completion_with_independent" in _rules(parent)  # 发布会被拦
        engine.runtime.simulate("sim_mi", spec=dump_definition(parent), start_user="sim")
        iid = next(
            r.id
            for r in engine.history.instances(include_simulated=True)
            if r.definition_code == "sim_mi"
        )
        assert _child_states(engine, iid) == ["completed"] * 3  # 无一被提前收工砍掉
    finally:
        engine.close()


def test_replay_after_lock_conflict_leaves_no_orphan_independent_children():
    """整笔重跑（乐观锁冲突 → execute_command 新事务重跑）不产生孤儿独立子实例：
    第一次尝试建出的子行随事务回滚，第二次尝试恰好再建一个。"""
    import procedo.engine.pipeline.ops as ops

    engine = ProcessEngine()
    try:
        engine.repository.deploy(_child_human().build())
        engine.repository.deploy(
            _parent("p_rp", wait_for_completion=False, independent=True).build()
        )
        calls = {"n": 0}
        real = ops.sync_variable_index

        def flaky(ctx: Any) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise StaleDataError("UPDATE expected 1 row; 0 matched")
            real(ctx)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(ops, "sync_variable_index", flaky)
            iid = engine.runtime.start_process("p_rp", start_user="u0")
        assert calls["n"] == 2
        assert len(_rows(engine, iid)) == 1
    finally:
        engine.close()


def test_loaded_spec_keeps_legacy_key_in_extra_bag():
    """JSON 装载路径同样把旧键落扩展袋（校验器据此拒绝）——不经 FlowBuilder 也成立。"""
    spec = dump_definition(_parent("p_json").build(create_registry()))
    spec["nodes"][1]["is_synchronous"] = False
    loaded = load_definition(spec, create_registry())
    assert "call_activity.legacy_is_synchronous" in _rules(loaded)
