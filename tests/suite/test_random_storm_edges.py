"""按表引导的随机动作风暴（randomized，默认排除）：世界换成结构矩阵边缘格。

方法论第二批第 2 项——「随机风暴按表引导」（docs/product/testing-methodology.md）。
test_random_storm 的世界是会签 knot 与多级审批，结构矩阵的边缘结构（条件环回 /
并行分支 / 子流程 / 按数据展开的多实例子流程）从没进过风暴；这批把世界换成这四种，
随机动作面不变：complete / reject / transfer / assist / consult / 加签 / claim /
撤回 / 暂停 / 时钟推进任意组合，每步跑账本不变量，清场到终态 + 全库账本。
种子驱动，失败三段日志可复现；PROCEDO_RANDOM_ITER 控制迭代数（默认 30）。
"""

from __future__ import annotations

import os

import pytest

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessVariable
from procedo.engine.pipeline.engine import ProcessEngine
from tests.suite.invariants import TERMINAL_INSTANCE_STATES, assert_full_ledger
from tests.suite.storm import drain, run_storm

BASE_SEED = 20270101


def _deploy_edge_worlds(engine: ProcessEngine) -> None:
    """结构矩阵边缘格的四个风暴世界（define once，随夹具部署）。"""
    engine.repository.deploy(
        FlowBuilder("storm_loop", "风暴·条件环回")
        .start()
        .user_task("apply", "申请", assignee="'u_dev_wu'")
        .user_task("review", "复核", assignee="'u_dev_zheng'")
        .branch("gate", "环回闸门")
        .end("done", "结束")
        .connect("start", "apply")
        .connect("apply", "review")
        .connect("review", "gate")
        .flow("gate", "apply", condition='node("apply").runs < 3')
        .flow("gate", "done", default=True)
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("storm_parallel", "风暴·并行分支")
        .start()
        .branch("fork", "分流", route_mode="all_match")
        .user_task("arm_a", assignee="'u_dev_wu'")
        .user_task("arm_b", assignee="'u_dev_zheng'")
        .user_task("join", assignee="'u_dev_liu'", advance_policy="all")
        .end("done", "结束")
        .connect("start", "fork")
        .flow("fork", "arm_a", condition="true")
        .flow("fork", "arm_b", condition="true")
        .connect("arm_a", "join")
        .connect("arm_b", "join")
        .connect("join", "done")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("storm_call_child", "风暴·子流程")
        .start()
        .user_task("prepare", "准备", assignee="'u_dev_wu'")
        .user_task("confirm", "确认", assignee="'u_dev_zheng'")
        .end("done", "结束")
        .connect("start", "prepare")
        .connect("prepare", "confirm")
        .connect("confirm", "done")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("storm_call_parent", "风暴·父流程")
        .start()
        .call_activity("sub", "子流程", process_code="storm_call_child")
        .user_task("join", "汇签", assignee="'u_dev_liu'")
        .end("done", "结束")
        .connect("start", "sub")
        .connect("sub", "join")
        .connect("join", "done")
        .build()
    )
    engine.repository.deploy(
        FlowBuilder("storm_mi_child", "风暴·逐项确认")
        .start()
        .user_task("check", "核对", assignee="asset.keeper")
        .end("done", "结束")
        .connect("start", "check")
        .connect("check", "done")
        .build(variables=[ProcessVariable(name="asset", type="object")])
    )
    engine.repository.deploy(
        FlowBuilder("storm_mi_parent", "风暴·资产交接")
        .start()
        .call_activity(
            "each",
            "逐项确认",
            process_code="storm_mi_child",
            multi_instance={"items": ["assets"]},
            input_mappings={"asset": "item"},
        )
        .end("done", "结束")
        .connect("start", "each")
        .connect("each", "done")
        .build(variables=[ProcessVariable(name="assets", type="list")])
    )


WORLDS = [
    pytest.param("storm_loop", "u_start", {}, id="loop"),
    pytest.param("storm_parallel", "u_start", {}, id="parallel_branch"),
    pytest.param("storm_call_parent", "u_start", {}, id="call_subprocess"),
    pytest.param(
        "storm_mi_parent",
        "u_start",
        {
            "assets": [
                {"code": "laptop", "keeper": "u_dev_wu"},
                {"code": "badge", "keeper": "u_dev_zheng"},
                {"code": "card", "keeper": "u_cash"},
            ]
        },
        id="mi_subprocess",
    ),
]


def _iter_count() -> int:
    return int(os.environ.get("PROCEDO_RANDOM_ITER", "30"))


@pytest.mark.randomized
@pytest.mark.parametrize("world_code,start_user,variables", WORLDS)
def test_random_storm_on_structure_edge_worlds_converges(
    static_engine: ProcessEngine, world_code: str, start_user: str, variables: dict
) -> None:
    """任意风暴打在边缘结构上：随机相 → drain 清场 → 终态 + 全库账本。"""
    engine = static_engine
    _deploy_edge_worlds(engine)
    for offset in range(_iter_count()):
        seed = BASE_SEED + offset
        iid, _ = run_storm(
            engine,
            seed=seed,
            world_code=world_code,
            start_user=start_user,
            variables=dict(variables),
        )
        try:
            drain(engine, iid)
        except Exception as exc:
            raise AssertionError(
                f"清场失败 seed={seed} world={world_code} iid={iid}：{exc!r}"
            ) from exc
        assert engine.runtime.get_instance(iid).state in TERMINAL_INSTANCE_STATES, (
            f"seed={seed} 清场后未终态"
        )
    assert_full_ledger(engine)
