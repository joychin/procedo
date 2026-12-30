"""变量赋值节点行为：进入即按 mappings 求值写入实例变量，随即完成。

「简单计算也要写 Python」的摩擦消除件——金额换算/拼接单号/按变量推导标志位
不再需要注册 handler。求值上下文与子流程映射同款（实例变量 +
initiator/instance/now + node()/prev_task）；写入过节点输出边界（保留词拒收 +
input 契约，不合格＝业务失败不产生故障单），并以 ``node_assign`` 写方落变量血缘。
"""

from __future__ import annotations

from procedo.definitions.builtin import AssignSpec
from procedo.engine.context import RuntimeNodeContext
from procedo.runtime.behavior import NodeBehavior, NodeContext

__all__ = ["AssignBehavior"]


class AssignBehavior(NodeBehavior):
    """变量赋值：纯变量派生、无对外副作用。"""

    # 重走只按当前变量重算（穿透型）：公式应是派生计算——自增类公式
    # （x = x + 1）撤回重做会重复生效，图纸质量问题是设计期可见的语义
    replay_safe = True

    def on_enter(self, ctx: NodeContext) -> None:
        assert isinstance(ctx, RuntimeNodeContext)
        spec = self.spec
        assert isinstance(spec, AssignSpec)
        if not spec.mappings:
            return
        from procedo.definitions.contract import check_variable_write, input_schema_of
        from procedo.engine.command_tail import variable_write_source
        from procedo.engine.mapping_values import WRITE_SOURCE_ASSIGN, evaluate_mappings
        from procedo.expr.context import expression_context, expression_functions_of
        from procedo.tasks.facts import attach_node, instance_facts, prev_task_snapshot

        instance = ctx.instance
        config = getattr(getattr(ctx.kernel, "engine", None), "config", None)
        variables = expression_context(
            instance.variables or {},
            start_user=instance.start_user,
            instance=instance_facts(instance),
            now=ctx.kernel.config.now(),
            prev_task=prev_task_snapshot(ctx.session, instance.id),
        )
        values = evaluate_mappings(
            f"变量赋值节点 {spec.code} mappings",
            spec.mappings,
            variables=variables,
            functions=attach_node(expression_functions_of(config), ctx.session, instance.id),
        )
        check_variable_write(
            values,
            {**ctx.variables, **values},
            input_schema_of(instance),
            boundary="node_output",
        )
        with variable_write_source(getattr(ctx.kernel, "command_ctx", None), WRITE_SOURCE_ASSIGN):
            ctx.variables.update(values)  # 直接引用实例行字典：MutableDict 追踪持久化
