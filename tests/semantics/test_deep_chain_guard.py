"""深直通链：推进迭代化后「长链可跑完」+ 残余递归兜底归一。

历史：推进曾为递归实现（``route → maybe_complete → finish_and_route →
complete_token_and_route`` 环，约 7 帧/节点），直通链 200 节点在 start_process
即裸 RecursionError——2026-10-13 收尾批在 ``_run_once`` 归一为技术故障（挂起+
故障单）。2026-12-31 专项把推进环迭代化（显式工作栈，``engine/pipeline/
route_work.py``）：调用栈深度与链长无关。本文件钉两件事：

- 长链可跑完（迭代化生效）——沿用旧爆栈用例的场景与收紧的栈上限，让
  「 reintroduce 逐帧递归」在 300 节点 × 上限 600 下必红（celpy 会把进程
  上限抬到 2500，收紧上限是确定性触发手段，不依赖加载顺序）；
- ``_run_once`` 的 RecursionError 兜底保留——残余递归（子流程深嵌套的激活
  帧、宿主自定义行为的违约递归）仍归一技术故障，不裸冒泡。
"""

from __future__ import annotations

import sys

import pytest
from sqlalchemy import select

from procedo.api import FlowBuilder, ProcessEngine
from procedo.engine.pipeline.kernel import EngineExecutionError
from procedo.persistence.orm import TokenRow


def _assert_all_tokens_finished(engine: ProcessEngine, iid: str, expected: int) -> None:
    """库内令牌总数与完结数精确对齐（不依赖 history.events 默认分页上限）。"""
    with engine.session_factory() as session:
        tokens = session.scalars(select(TokenRow).where(TokenRow.instance_id == iid)).all()
    assert len(tokens) == expected
    assert all(t.state == "finished" for t in tokens)


def _deep_chain(code: str, count: int):
    b = FlowBuilder(code, name="deep").start("s")
    prev = "s"
    for i in range(count):
        node = f"t{i}"
        b.service_task(node)
        b.connect(prev, node)
        prev = node
    b.end("e")
    b.connect(prev, "e")
    return b.build()


def test_deep_chain_completes_under_tight_limit():
    """300 节点直通链在收紧的栈上限（600）下完整跑完（迭代化生效）。

    判据敏感性：递归版每节点约 7 帧，300 节点 ≈ 2100 帧 > 600——推进环若
    退回逐帧递归，本用例在收紧上限下必爆；迭代版调用栈深度与链长无关，
    600 上限余量充足。
    """
    engine = ProcessEngine()
    engine.repository.deploy(_deep_chain("deepok300", 300))
    original = sys.getrecursionlimit()
    sys.setrecursionlimit(600)
    try:
        iid = engine.runtime.start_process("deepok300", start_user="u")
    finally:
        sys.setrecursionlimit(original)
    assert engine.runtime.get_instance(iid).state == "completed"
    # start(s) + count 个 service_task + end(e) 全部进入且完结（防跳过节点直达 end 假绿）
    _assert_all_tokens_finished(engine, iid, 300 + 2)
    assert engine.runtime.list_incidents() == []


def test_extremely_long_chain_completes():
    """千节点直通链（不动进程上限）：真实规模冒烟，深度与链长无关。"""
    engine = ProcessEngine()
    engine.repository.deploy(_deep_chain("deepok1k", 1000))
    iid = engine.runtime.start_process("deepok1k", start_user="u")
    assert engine.runtime.get_instance(iid).state == "completed"
    _assert_all_tokens_finished(engine, iid, 1000 + 2)


def test_recursion_error_fallback_normalized():
    """兜底保留：命令内残余递归溢出仍归一 EngineExecutionError + 故障单。

    推进环迭代化后路由不再爆栈；``_run_once`` 的 RecursionError 分支保留为
    最后防线（子流程深嵌套激活帧、宿主行为违约递归）。本用例以带实例写触
    的命令直接注入 RecursionError，钉住「归一 + 挂起 + 留痕」的兜底契约。
    """
    from procedo.persistence.orm import ProcessInstanceRow

    engine = ProcessEngine()
    b = FlowBuilder("deepfb", name="fallback").start("s")
    b.user_task("review", assignee="'u1'")
    b.connect("s", "review")
    b.end("e")
    b.connect("review", "e")
    engine.repository.deploy(b.build())
    iid = engine.runtime.start_process("deepfb", start_user="u")

    def _boom(ctx):
        row = ctx.session.get(ProcessInstanceRow, iid)
        ctx.touch(row)
        raise RecursionError("模拟残余递归溢出")

    with pytest.raises(EngineExecutionError, match="推进深度超限"):
        engine.execute(_boom)

    incidents = engine.runtime.list_incidents()
    assert incidents and "推进深度超限" in incidents[0]["message"]
    assert engine.runtime.get_instance(iid).state == "suspended"
