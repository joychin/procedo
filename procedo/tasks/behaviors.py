"""内置节点行为：Start / End / UserTask / ServiceTask / CallActivity / CcTask。
（分支行为在 engine/branch.py、等待在 tasks/wait.py、变量赋值在 tasks/assign.py；
本文件不含任何 if kind 分支——每 kind 一个类。）
"""

from __future__ import annotations

from procedo.definitions.builtin import (
    AssignSpec,
    CallActivitySpec,
    CcTaskSpec,
    EndSpec,
    ServiceTaskSpec,
    StartSpec,
    UserTaskSpec,
    WaitSpec,
)
from procedo.engine.context import RuntimeNodeContext
from procedo.engine.kernel import EngineExecutionError
from procedo.errors import UnknownHandler
from procedo.runtime.behavior import (
    NodeBehavior,
    NodeContext,
    WithdrawRebuildPlan,
)
from procedo.runtime.registry import NodeRegistry
from procedo.tasks.assign import AssignBehavior
from procedo.tasks.user_task import UserTaskBehavior
from procedo.tasks.wait import WaitBehavior

__all__ = [
    "AssignBehavior",
    "CallActivityBehavior",
    "CcTaskBehavior",
    "EndBehavior",
    "ServiceTaskBehavior",
    "StartBehavior",
    "UserTaskBehavior",
    "WaitBehavior",
    "register_builtin_behaviors",
]


def register_builtin_behaviors(registry: NodeRegistry) -> None:
    """把内置行为接入注册表（与自定义行为同一入口）。"""
    from procedo.definitions.builtin import BranchSpec
    from procedo.engine.branch import BranchBehavior

    registry.register("start", StartSpec, StartBehavior, replace=True)
    registry.register("end", EndSpec, EndBehavior, replace=True)
    registry.register("user_task", UserTaskSpec, UserTaskBehavior, replace=True)
    registry.register("service_task", ServiceTaskSpec, ServiceTaskBehavior, replace=True)
    registry.register("call_activity", CallActivitySpec, CallActivityBehavior, replace=True)
    registry.register("cc_task", CcTaskSpec, CcTaskBehavior, replace=True)
    registry.register("branch", BranchSpec, BranchBehavior, replace=True)
    registry.register("wait", WaitSpec, WaitBehavior, replace=True)
    registry.register("assign", AssignSpec, AssignBehavior, replace=True)


class StartBehavior(NodeBehavior):
    """开始节点：进入即完成（无任务）。

    例外——驳回到发起（reject_target 指向 start）：为发起人生成
    "修改后重新提交"任务，完成后流程重新从 start 路由（变量可改，分支随之变化）。
    """

    replay_safe = True  # 重走只重新路由

    def plan_withdraw_rebuild(self, ctx: NodeContext, *, actor: str) -> WithdrawRebuildPlan:
        """发起人重报同意票撤回：按重报形态重入开始节点，重建「修改后重新提交」任务。"""
        return WithdrawRebuildPlan(reject_flag=True)

    def on_enter(self, ctx: NodeContext) -> None:
        assert isinstance(ctx, RuntimeNodeContext)
        if ctx.token is not None and ctx.token.reject_flag:
            ctx.token.item_count = 1
            ctx.token_updated()
            ctx.create_task(
                assignee=ctx.instance.start_user,
                name="修改后重新提交",
                context_payload={"hint": "申请被驳回，请修改后重新提交"},
            )

    def try_complete(self, ctx: NodeContext) -> bool:
        assert isinstance(ctx, RuntimeNodeContext)
        if ctx.token is not None and ctx.token.reject_flag:
            open_tasks = ctx.kernel.tasks(ctx.session, ctx.instance.id, token_id=ctx.token.id)
            return not open_tasks
        return True


class EndBehavior(NodeBehavior):
    """结束节点：进入即完成实例，其余在途令牌收尾取消。

    end 缺省 any：首支到达即完成。汇聚到本节点的竞速臂先按竞速语义收尾
    （标签与事件序不变；推进门完结段的同款收尾此后为空操作），走向别处的
    在途分支（通向另一个结束节点、分流后未汇聚的臂）再统一收尾——否则
    已完成的实例上留下未完令牌与永远办不了的待办。
    """

    replay_safe = True

    def on_enter(self, ctx: NodeContext) -> None:
        assert isinstance(ctx, RuntimeNodeContext)
        command_ctx = getattr(ctx.kernel, "command_ctx", None)
        actor = getattr(command_ctx, "write_actor", None) or "system"
        definition = ctx.kernel.definition_of(ctx.session, ctx.instance)
        # 结果信封先于收尾求值：本节点的 outcome/code/message 进 FlowResult
        # （complete_instance 对已有 result 不再覆盖；求值错＝技术故障，整笔回滚）
        from procedo.engine.flow_result import resolve_flow_result

        ctx.instance.result = resolve_flow_result(
            ctx.session,
            ctx.instance,
            definition,
            config=ctx.kernel.config,
            outcome=getattr(self.spec, "outcome", None) or "success",
            code=getattr(self.spec, "response_code", None) or "",
            message=getattr(self.spec, "response_message", None) or "",
        )
        ctx.kernel.cancel_racing_arms(ctx.session, ctx.instance, definition, ctx.node.code)
        ctx.kernel.cancel_inflight_tokens(
            ctx.session,
            ctx.instance,
            cause="instance_completed",
            actor=actor,
            keep_token=ctx.token,
        )
        ctx.complete_instance("completed")


class ServiceTaskBehavior(NodeBehavior):
    """系统节点：执行 HandlerRegistry 中注册的动作。"""

    performs_external_work = True  # 模拟试跑恒 stub

    def on_enter(self, ctx: NodeContext) -> None:
        assert isinstance(ctx, RuntimeNodeContext)
        spec = self.spec
        assert isinstance(spec, ServiceTaskSpec)
        if ctx.instance.simulated:  # stub（行业共识：模拟绝不执行外部副作用）
            from procedo.engine.simulation_controls import simulation_stub_of
            from procedo.engine.simulation_fault import simulation_fault

            engine = getattr(ctx.kernel, "engine", None)
            fault = simulation_fault(engine, ctx.instance.id, spec.code)
            if fault is not None:  # 桩故障注入：按真实 handler 抛错同路走 on_error
                raise fault
            stub = simulation_stub_of(engine, ctx.instance.id, spec.code)
            if stub:
                # 桩＝替身 handler：经与真实 handler 相同的写入口（ctx.variables
                # 直接引用实例行字典）注入——下游条件按真实语义求值
                ctx.variables.update(dict(stub))
            return
        if not spec.action:
            return
        try:
            handler = ctx.kernel.handlers.resolve(spec.action)
        except UnknownHandler as exc:
            # 未注册＝技术故障（挂起+故障单），与声明式钩子同语义——
            # 裸 UnknownHandler 冒泡会让命令只回滚不挂起、零故障单留痕
            raise EngineExecutionError(
                f"service_task {spec.code} 动作 {spec.action!r} 未注册：{exc}"
                "（部署期校验 service_task.handler_unknown 可提前发现）"
            ) from exc
        try:
            handler(ctx, spec.params)
        except EngineExecutionError:
            raise
        except Exception as exc:
            # 技术故障→故障单：原始异常包成引擎错误，命令管线挂起实例
            raise EngineExecutionError(
                f"service_task {spec.code} 动作 {spec.action!r} 执行失败：{exc}"
            ) from exc


class CallActivityBehavior(NodeBehavior):
    """子流程节点（完整数据映射在 M5；M1 占位：同步启动子实例并等待）。

    子实例已跑过＝对外事实（其内部动作不可撤销），不声明 replay_safe——
    下游已完结即拦撤回。
    """

    def on_enter(self, ctx: NodeContext) -> None:
        from procedo.engine.subprocess_support import start_sub_process

        assert isinstance(ctx, RuntimeNodeContext)
        spec = self.spec
        assert isinstance(spec, CallActivitySpec)
        if ctx.instance.simulated:  # 模拟故障注入：子流程「启动失败」，不建子实例
            from procedo.engine.simulation_fault import simulation_fault

            fault = simulation_fault(
                getattr(ctx.kernel, "engine", None), ctx.instance.id, spec.code
            )
            if fault is not None:
                raise fault
        start_sub_process(ctx, spec)

    def try_complete(self, ctx: NodeContext) -> bool:
        from procedo.engine.subprocess_support import sub_process_finished

        assert isinstance(ctx, RuntimeNodeContext)
        spec = self.spec
        assert isinstance(spec, CallActivitySpec)
        return sub_process_finished(ctx, spec)


class CcTaskBehavior(NodeBehavior):
    """传阅节点：进入即生成传阅件并完成（另提供已读接口）。

    replay_safe：传阅件是只追加的通知，撤回重做会再发一次、旧件保留（与
    驳回重报同一模型）；传阅紧跟被通报的那一步审批，拦则等于有传阅就
    撤不了——定案放行（穿透型）。
    """

    replay_safe = True

    def on_enter(self, ctx: NodeContext) -> None:
        from procedo.engine.cc_support import create_cc_items

        assert isinstance(ctx, RuntimeNodeContext)
        spec = self.spec
        assert isinstance(spec, CcTaskSpec)
        if not ctx.instance.simulated:  # 模拟不建传阅件
            create_cc_items(ctx, spec)
