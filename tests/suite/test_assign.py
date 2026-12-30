"""变量赋值节点黑盒走查：报销流程里的「算额度」不再需要注册 handler。

图纸：start → assign(按金额算额度与超标标志) → 审批 → end。公共面-only（黑盒边界）。
"""

from __future__ import annotations

from procedo.api import FlowBuilder, ProcessEngine, ProcessVariable
from tests.suite.features import covers


@covers("node.assign")
def test_assign_node_derives_variables_before_approval() -> None:
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("suite_assign", "报销额度计算")
        .start()
        .assign(
            "quota",
            name="算额度",
            mappings={
                "limit": "5000",
                "over_limit": "amount > 5000",
                "summary": "'报销 ' + string(amount)",
            },
        )
        .user_task("approve", assignee="'u_manager'")
        .end()
        .connect("start", "quota")
        .connect("quota", "approve")
        .connect("approve", "end")
        .build(
            variables=[
                ProcessVariable(name="amount", type="number"),
                ProcessVariable(name="limit", type="number"),
                ProcessVariable(name="over_limit", type="boolean"),
                ProcessVariable(name="summary"),
            ]
        )
    )
    instance_id = engine.runtime.start_process(
        "suite_assign", start_user="u_zhang", variables={"amount": 9000}
    )
    variables = engine.runtime.variables_of(instance_id)

    assert engine.runtime.get_instance(instance_id).state == "running"  # 停在审批
    assert variables["limit"] == 5000 and variables["over_limit"] is True
    assert variables["summary"] == "报销 9000"
    assert {
        row.name
        for row in engine.runtime.variable_history(instance_id)
        if row.source == "node_assign"
    } == {
        "limit",
        "over_limit",
        "summary",
    }
