"""调度扫描健壮性（gflow 对拍借鉴：逾期扫描的三处经验，取其二）。

来源：docs_research/gflow对拍分析-2026-12-26.md 借鉴清单。

- 排序次键：到期 Job 只按 run_at 排序时并列行次序不定——会签/并行任务的
  due 时刻相同是常态，同一份积压多次 tick 的执行序不可复现。补 id 次键。
- 单轮上限：积压（如实例解冻后一批定时同时到期）一轮全跑会让 tick 长时间
  占住调用方；``limit`` 封顶单轮，余量留给下一轮。CLI ``flowork tick --limit``
  是它的运维入口。

第三处「返回值带失败计数」不做：会改 ``tick`` 的公开返回类型，而失败面
已有 WARNING 日志（退避重试/进入 dead-letter 两路径对称接声）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from typer.testing import CliRunner

from flowork.api import EngineConfig, FlowBuilder, ProcessEngine
from flowork.cli.app import app
from flowork.persistence.orm import JobRow


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 26, 9, 0, 0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: int) -> None:
        self.now += timedelta(minutes=minutes)


def _engine_with_three_due_jobs():
    """三个并行任务各带一条 notify@10：三个到期时刻完全相同的 timer Job。"""
    clock = _Clock()
    engine = ProcessEngine(EngineConfig(now=clock))
    builder = FlowBuilder("scan").start()
    for code in "abc":
        builder = builder.user_task(
            code, assignee=f"'u_{code}'", deadlines=[{"action": "notify", "after_minutes": 10}]
        ).end(f"end_{code}")
    for code in "abc":
        builder = builder.flow("start", code).flow(code, f"end_{code}")
    engine.repository.deploy(builder.build())
    instance_id = engine.runtime.start_process("scan", start_user="u_s")
    return engine, clock, instance_id


def _scheduled(engine: ProcessEngine) -> int:
    with engine.session_factory() as session:
        stmt = select(func.count()).select_from(JobRow).where(JobRow.state == "scheduled")
        return int(session.scalar(stmt) or 0)


def _warned_order(engine: ProcessEngine, instance_id: str) -> list[str]:
    return [
        event.payload["activity_code"]
        for event in engine.history.events(instance_id)
        if event.event_name == "timeout_warned"
    ]


def test_due_jobs_with_equal_run_at_run_in_id_order():
    engine, clock, instance_id = _engine_with_three_due_jobs()
    # 把三个 Job 的 id 排成与插入序相反：只按 run_at 排序时次序随扫描计划而定，
    # (run_at, id) 次键下确定是 c → b → a
    code_of = {t.id: t.activity_code for t in engine.task.list_tasks(instance_id=instance_id)}
    forced = {"a": "f" * 32, "b": "e" * 32, "c": "d" * 32}
    with engine.session_factory() as session:
        jobs = session.scalars(select(JobRow).where(JobRow.instance_id == instance_id)).all()
        assert len(jobs) == 3
        for job in jobs:
            job.id = forced[code_of[job.payload["task_id"]]]
        session.commit()

    clock.advance(10)
    assert engine.jobs.tick() == 3
    assert _warned_order(engine, instance_id) == ["c", "b", "a"]


def test_tick_limit_caps_one_round_and_leaves_remainder():
    engine, clock, instance_id = _engine_with_three_due_jobs()
    clock.advance(10)

    assert engine.jobs.tick(limit=2) == 2
    assert _scheduled(engine) == 1
    assert engine.jobs.tick(limit=2) == 1  # 余量留给下一轮
    assert _scheduled(engine) == 0
    assert len(_warned_order(engine, instance_id)) == 3


def test_tick_limit_must_be_positive():
    engine, _clock, _instance_id = _engine_with_three_due_jobs()
    with pytest.raises(ValueError, match="limit"):
        engine.jobs.tick(limit=0)


def test_cli_tick_exposes_limit():
    result = CliRunner().invoke(app, ["tick", "--db", ":memory:", "--limit", "5"])
    assert result.exit_code == 0, result.output
    assert "0 个到期 Job" in result.output
