"""route_outgoing 统一装配契约（来源：behavior.py 契约评审整改批次 S2）。

推翻的错误机制：基类/分支/等待各自手抄求值装配导致 wait 快照是否入快照、
audit=False 是否仍落决策行、extra_variables 是否污染实例变量出现漂移。
"""

from __future__ import annotations

from procedo.definitions.builder import FlowBuilder
from procedo.definitions.definition import ProcessVariable
from procedo.engine.flow.routing import route_outgoing
from procedo.engine.pipeline.context import RuntimeNodeContext
from procedo.engine.pipeline.engine import ProcessEngine
from procedo.persistence.orm import ProcessInstanceRow, TokenRow


def test_route_outgoing_extra_variables_and_audit_switch() -> None:
    engine = ProcessEngine()
    definition = (
        FlowBuilder("route_conv")
        .start()
        .user_task("u", assignee="'u1'")
        .user_task("t_after", assignee="'u2'")
        .end()
        .connect("start", "u")
        .flow("u", "t_after", condition="extra_tag == 'matched'")
        .flow("u", "end", default=True)
        .connect("t_after", "end")
        .build(variables=[ProcessVariable(name="extra_tag", type="string")])
    )
    engine.repository.deploy(definition)
    iid = engine.runtime.start_process("route_conv", start_user="u0")
    task = next(t for t in engine.task.list_tasks(instance_id=iid) if t.activity_code == "u")

    from procedo.engine.pipeline.ops import CommandContext

    def _command(cctx: CommandContext) -> tuple[list[str], list[str]]:
        session = cctx.session
        kernel = engine.kernel_for(cctx)
        instance = session.get(ProcessInstanceRow, iid)
        token = session.get(TokenRow, task.token_id)
        node = definition.node("u")
        assert instance is not None and token is not None and node is not None
        ctx = RuntimeNodeContext(kernel, session, instance, node, token)
        s1 = route_outgoing(ctx, extra_variables={"extra_tag": "matched"}, audit=False)
        assert "extra_tag" not in instance.variables
        s2 = route_outgoing(ctx, extra_variables={"extra_tag": "elapsed"}, audit=True)
        assert "extra_tag" not in instance.variables
        return [f.target for f in s1], [f.target for f in s2]

    targets1, targets2 = engine.execute(_command)
    assert targets1 == ["t_after"]
    assert targets2 == ["end"]
    rows = [r for r in engine.history.route_decisions(iid) if r.source_activity == "u"]
    assert len(rows) == 1
    assert rows[0].snapshot["now"] is not None and len(rows[0].edges) == 1
    with engine.session_factory() as session:
        instance = session.get(ProcessInstanceRow, iid)
        assert instance is not None and "extra_tag" not in instance.variables
