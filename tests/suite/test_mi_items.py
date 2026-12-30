"""按数据展开的多实例子流程黑盒走查：离职交接逐项资产确认。

图纸：父（start → 每项资产开一个子流程 → 传阅通知发起人 → end）；
子（start → 保管人确认 → end）。公共面-only（黑盒边界）。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable
from tests.suite.features import covers
from tests.suite.invariants import assert_no_dangling

_ASSETS = [
    {"code": "laptop", "keeper": "u_k1"},
    {"code": "badge", "keeper": "u_k2"},
    {"code": "card", "keeper": "u_k3"},
]


@covers("subprocess.mi_items")
def test_asset_handover_runs_one_subprocess_per_item() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("suite_handover_child")
        .start()
        .user_task("confirm", assignee="asset.keeper")
        .end()
        .connect("start", "confirm")
        .connect("confirm", "end")
        .build(
            variables=[
                ProcessVariable(name="asset", type="object"),
                ProcessVariable(name="seq", type="number"),
            ]
        )
    )
    engine.repository.deploy(
        FlowBuilder("suite_handover", "离职资产交接")
        .start()
        .call_activity(
            "each_asset",
            name="逐项资产确认",
            process_code="suite_handover_child",
            multi_instance={"items": ["assets"]},
            input_mappings={"asset": "item", "seq": "index"},
            output_mappings={"receipts": "asset.code"},
        )
        .cc_task("notify", recipients=["initiator"])
        .end()
        .connect("start", "each_asset")
        .connect("each_asset", "notify")
        .connect("notify", "end")
        .build(
            variables=[
                ProcessVariable(name="assets", type="list", label="名下资产"),
                ProcessVariable(name="receipts", type="list"),
            ]
        )
    )
    instance_id = engine.runtime.start_process(
        "suite_handover", start_user="u_leaver", variables={"assets": _ASSETS}
    )
    # 每项一条独立待办，指派给该项的保管人
    ready = engine.task.list_tasks(state="ready")
    assert sorted(t.assignee for t in ready) == ["u_k1", "u_k2", "u_k3"]
    for keeper in ("u_k1", "u_k2", "u_k3"):
        (task,) = [t for t in ready if t.assignee == keeper]
        engine.task.complete(task.id, actor=keeper)

    assert engine.runtime.get_instance(instance_id).state == "completed"
    assert engine.runtime.variables_of(instance_id)["receipts"] == ["laptop", "badge", "card"]
    assert len(engine.task.list_cc_tasks(recipient="u_leaver")) == 1
    assert_no_dangling(engine)
    engine.close()
