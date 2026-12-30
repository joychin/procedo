"""流程内出错处理黑盒走查：通知失败不卡主流程、支付失败走兜底分支。

图纸：start → notify(失败忽略) → approve → charge(失败走出错连线) → ok / fallback。
公共面-only（黑盒边界）。
"""

from __future__ import annotations

from typing import Any

from procedo.api import EngineExecutionError, FlowBuilder, NodeError, ProcessEngine, ProcessVariable
from tests.suite.features import covers


class _Gateway:
    """可控的支付网关：notify 标记失败；charge 按码失败。"""

    def __init__(self) -> None:
        self.notify_down = True
        self.charge_code = "GATEWAY_DOWN"

    def notify(self, ctx: Any, params: dict[str, Any]) -> None:
        ctx.variables.update({"notified": True})
        if self.notify_down:
            raise ConnectionError("邮件服务不可达")

    def charge(self, ctx: Any, params: dict[str, Any]) -> None:
        raise NodeError(self.charge_code, "支付网关超时")


def _deploy(engine: ProcessEngine, gateway: _Gateway) -> None:
    engine.register_handler("notify", gateway.notify)
    engine.register_handler("charge", gateway.charge)
    engine.repository.deploy(
        FlowBuilder("suite_error_branch", "带兜底的报销")
        .start()
        .service_task(
            "notify", action="notify", on_error="continue", error_mappings={"notify_failed": "true"}
        )
        .user_task("approve", assignee="'u_manager'")
        .service_task(
            "charge", action="charge", on_error="route", error_mappings={"pay_error": "error.code"}
        )
        .end("ok")
        .end("fallback", outcome="failure", response_code="PAY_LATER")
        .connect("start", "notify")
        .connect("notify", "approve")
        .connect("approve", "charge")
        .connect("charge", "ok")
        .flow("charge", "fallback", on_error=True, name="支付兜底")
        .build(
            variables=[
                ProcessVariable(name="notified", type="boolean"),
                ProcessVariable(name="notify_failed", type="boolean"),
                ProcessVariable(name="pay_error"),
            ]
        )
    )


def _approve(engine: ProcessEngine, instance_id: str) -> None:
    engine.task.complete(
        engine.task.list_tasks(instance_id=instance_id)[0].id, "u_manager", comment="同意"
    )


@covers("fault.on_error_continue", "fault.on_error_route")
def test_noncritical_failure_continues_and_payment_failure_takes_fallback() -> None:
    engine = ProcessEngine()
    _deploy(engine, _Gateway())
    instance_id = engine.runtime.start_process("suite_error_branch", start_user="u_zhang")

    # 通知失败被忽略：半截写入回滚、error_mappings 留痕、主流程照常停在审批
    assert engine.runtime.get_instance(instance_id).state == "running"
    variables = engine.runtime.variables_of(instance_id)
    assert "notified" not in variables and variables["notify_failed"] is True

    _approve(engine, instance_id)  # 审批通过 → 支付失败 → 走兜底终点

    assert engine.runtime.get_instance(instance_id).state == "completed"
    variables = engine.runtime.variables_of(instance_id)
    assert variables["pay_error"] == "GATEWAY_DOWN"
    assert engine.runtime.instance_result(instance_id).result is not None
    assert engine.runtime.instance_result(instance_id).result.code == "PAY_LATER"  # type: ignore[union-attr]
    assert engine.runtime.list_incidents() == []  # 两处失败都被接住：无故障单
    tokens = [token.activity_code for token in engine.history.tokens(instance_id)]
    assert tokens == ["start", "notify", "approve", "charge", "fallback"]
    decisions = [
        (d.source_activity, d.mode, d.selected) for d in engine.history.route_decisions(instance_id)
    ]
    assert ("notify", "on_error", []) in decisions
    assert ("charge", "on_error", ["charge->fallback"]) in decisions


@covers("fault.on_error_route")
def test_successful_payment_never_enters_fallback() -> None:
    engine = ProcessEngine()
    gateway = _Gateway()
    gateway.notify_down = False
    gateway.charge_code = ""
    engine.register_handler("notify", gateway.notify)
    engine.register_handler("charge", lambda ctx, params: ctx.variables.update({"paid": True}))
    engine.repository.deploy(
        FlowBuilder("suite_error_ok", "支付正常")
        .start()
        .service_task("notify", action="notify")
        .user_task("approve", assignee="'u_manager'")
        .service_task("charge", action="charge", on_error="route")
        .end("ok")
        .end("fallback", outcome="failure")
        .connect("start", "notify")
        .connect("notify", "approve")
        .connect("approve", "charge")
        .connect("charge", "ok")
        .flow("charge", "fallback", on_error=True)
        .build(
            variables=[
                ProcessVariable(name="notified", type="boolean"),
                ProcessVariable(name="paid", type="boolean"),
            ]
        )
    )
    instance_id = engine.runtime.start_process("suite_error_ok", start_user="u_zhang")
    _approve(engine, instance_id)

    assert engine.runtime.get_instance(instance_id).state == "completed"
    tokens = [token.activity_code for token in engine.history.tokens(instance_id)]
    assert tokens == ["start", "notify", "approve", "charge", "ok"]
    assert engine.runtime.instance_result(instance_id).result is not None
    assert engine.runtime.instance_result(instance_id).result.code != "PAY_LATER"  # type: ignore[union-attr]


@covers("fault.on_error_route")
def test_unmatched_error_flow_suspends_like_unhandled() -> None:
    """出错连线按码分流、没有兜底且码对不上＝未接住：照常挂起+故障单。"""
    engine = ProcessEngine()
    gateway = _Gateway()
    gateway.charge_code = "CARD_EXPIRED"  # 图纸只接 GATEWAY_DOWN
    engine.register_handler("charge", gateway.charge)
    engine.repository.deploy(
        FlowBuilder("suite_error_unmatched", "无兜底")
        .start()
        .user_task("approve", assignee="'u_manager'")
        .service_task("charge", action="charge", on_error="route")
        .end("ok")
        .end("retry")
        .connect("start", "approve")
        .connect("approve", "charge")
        .connect("charge", "ok")
        .flow("charge", "retry", on_error=True, condition='error.code == "GATEWAY_DOWN"')
        .build()
    )
    instance_id = engine.runtime.start_process("suite_error_unmatched", start_user="u_zhang")
    try:
        _approve(engine, instance_id)
        raise AssertionError("未接住的节点故障须上抛")
    except EngineExecutionError:
        pass
    assert engine.runtime.get_instance(instance_id).state == "suspended"
    assert engine.runtime.list_incidents(instance_id)[0]["activity_code"] == "charge"
