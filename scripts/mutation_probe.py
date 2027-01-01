"""业务规则变异探针（按《引擎测试方法论》第四步：把规则改坏，看测试红不红）。

每条变异 = 在实现里故意违反一条已拍板的业务规则，然后跑测试：有测试变红 = 规则被钉住；
全绿 = 没有测试守这条规则（或靠别处防线、或反例写错，见方法论第 4 步逐条判读）。

只在「从 git 导出的临时副本」里改代码，绝不碰当前工作区。
用法（用仓库虚拟环境的 Python 跑）：
  .venv/bin/python scripts/mutation_probe.py list            # 列出全部变异
  .venv/bin/python scripts/mutation_probe.py verify          # 静态检查：每条变异还能定位到代码
  .venv/bin/python scripts/mutation_probe.py run M05 AD3     # 逐条改坏、跑全量测试、还原
  .venv/bin/python scripts/mutation_probe.py run M05 -- tests/semantics/test_x.py
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PRISTINE = "__pristine__"

TR = "procedo/engine/withdraw/task_rework.py"
WS = "procedo/engine/withdraw/withdraw_support.py"
SR = "procedo/tasks/serial_roster.py"

# id -> (业务规则, 文件, 旧串（必须恰出现一次）, 新串)
MUTANTS: dict[str, tuple[str, str, str, str]] = {
    "M01": (
        "D1 只有本人能撤自己的票",
        TR,
        "        if person_key(history.acted_by) != person_key(actor):\n"
        '            raise TaskNotAvailableError(f"仅本人可撤回本人的办理：actor={actor}")\n',
        "        _MUTANT_M01 = person_key  # MUTANT：任何人可撤任何人的票\n",
    ),
    "M02": (
        "D1/D8 只能撤回同意票（驳回票不可撤）",
        TR,
        '        if history.outcome != "agree":\n'
        "            raise TaskNotAvailableError(\n"
        '                f"仅可撤回本人同意的审批表决，当前结果 {history.outcome} 不可撤回：{task_id}"\n'
        "            )\n",
        "        _MUTANT_M02 = history.outcome  # MUTANT：驳回票也能撤\n",
    ),
    "M03": (
        "§5.1 只能撤回审批类已办行（协办意见等不可撤）",
        TR,
        '        if history.task_type != "approval":\n'
        '            raise TaskNotAvailableError(f"仅可撤回本人表决的审批任务，任务类型不符：{task_id}")\n',
        "        _MUTANT_M03 = history.task_type  # MUTANT：非审批类已办行也能撤\n",
    ),
    "M04": (
        "§5.1 实例必须处于运行中（已完结实例不可撤）",
        TR,
        "        if instance.state != InstanceState.RUNNING.value:\n"
        '            raise TaskNotAvailableError(f"实例已终态（{instance.state}），不可撤回")\n',
        "        _MUTANT_M04 = instance.state  # MUTANT：已完结实例也能撤\n",
    ),
    "M05": (
        "§6.3 撤回不丢失变量（下游已写入的变量值应保留）",
        TR,
        "        ctx.touch(instance)\n"
        "        session.flush()  # 乐观锁先行抢占，避免并发撤回同票双双通过检查\n",
        "        ctx.touch(instance)\n"
        "        instance.variables = {}  # MUTANT：撤回把实例变量清空\n"
        "        session.flush()  # 乐观锁先行抢占，避免并发撤回同票双双通过检查\n",
    ),
    "M06": (
        "D3 原表决行不得改写（只追加 withdrawn 行）",
        WS,
        "    row = _Row(\n        id=kernel.next_history_id(),\n",
        '    history.outcome = "withdrawn"  # MUTANT：直接改写原表决行\n'
        "    row = _Row(\n        id=kernel.next_history_id(),\n",
    ),
    "M07": (
        "T5 撤回只影响下游，并行兄弟分支不受牵连",
        TR,
        "            if t.activity_code in basin\n            and (\n",
        "            if t.activity_code != node.code  # MUTANT：下游盆外的并行兄弟也一并处理\n"
        "            and (\n",
    ),
    "M08": (
        "§6.5 一票只能撤一次",
        TR,
        "        assert_vote_not_withdrawn(session, history.task_id)\n",
        "        _MUTANT_M08 = assert_vote_not_withdrawn  # MUTANT：同一票可反复撤\n",
    ),
    "M09": (
        "D6 串行会签撤回：本人之后的重办，之前已办的人不重来",
        SR,
        "    return list(roster[index:])\n",
        "    return list(roster)  # MUTANT：整条串行名单从头重办\n",
    ),
    "M10": (
        "D2 已完结的下游节点也要收到撤销通知",
        TR,
        "                or (t.state == TokenState.FINISHED.value and t.token_no > original_token.token_no)\n",
        "                or False  # MUTANT：已完结的下游不再通知\n",
    ),
    "M11": (
        "§5.1 跨轮旧票不可撤（已被后续轮次取代的票）",
        WS,
        "    live = (\n"
        "        live_rebuilt_token(session, instance_id, original_token.activity_code)\n",
        "    return None  # MUTANT：跨轮旧票也可撤（守卫失效）\n"
        "    live = (\n"
        "        live_rebuilt_token(session, instance_id, original_token.activity_code)\n",
    ),
    "M12": (
        "D2 撤回时活跃的下游任务必须被取消",
        TR,
        '                kernel.cancel_token(session, token_row, actor=actor, cause="withdraw")\n',
        "                pass  # MUTANT：活跃下游不取消\n",
    ),
    "M13": (
        "D7 撤回后旧等待订阅必须作废",
        TR,
        "        supersede_subscriptions_of_tokens(session, [t.id for t in affected] + [original_token.id])\n",
        "        pass  # MUTANT：旧等待订阅不作废\n",
    ),
    # ---- 第二轮：方法论通用性试跑（节点 / 计算 / service 各两条）----
    "N1": (
        "节点·子流程节点配「不等」时父流程发起即走",
        "procedo/engine/subprocess/subprocess_support.py",
        "    if not spec.wait_for_completion:\n        return True\n",
        "    if False:  # MUTANT：配了「不等」也照样等子流程结算\n        return True\n",
    ),
    "N2": (
        "节点·等待节点同一消息只消费一次（重复投递幂等回放）",
        "procedo/engine/services/message_query.py",
        "        if stamped is not None:\n"
        "            return _receipt_of(ctx, stamped, duplicate=True)  # 已消费：幂等回放\n",
        "        if False and stamped is not None:  # MUTANT：重复 message_id 也二次消费\n"
        "            return _receipt_of(ctx, stamped, duplicate=True)  # 已消费：幂等回放\n",
    ),
    "C1": (
        "计算·会签全票出口：全部应办人同意才通过",
        "procedo/tasks/countersign.py",
        "        return done >= item_count\n",
        "        return done >= max(1, item_count - 1)  # MUTANT：差一个人同意也算全票通过\n",
    ),
    "C2": (
        "计算·连线条件里的时刻用引擎时钟（不是墙上时间）",
        "procedo/engine/flow/routing.py",
        "        ctx.instance, ctx.variables, session=ctx.session, now=ctx.kernel.config.now()\n",
        "        ctx.instance, ctx.variables, session=ctx.session  # MUTANT：条件里的 now 改用墙钟\n",
    ),
    "S1": (
        "service·重试时每次失败尝试的半截写入全部回滚",
        "procedo/tasks/service_retry.py",
        "        mark = CommandMark.capture(ctx.kernel)\n"
        "        try:\n"
        "            with savepoint(ctx.session):\n"
        "                handler(_fresh_context(ctx), spec.params)\n"
        "            return\n"
        "        except Exception as exc:\n"
        "            mark.restore(ctx.kernel)\n",
        "        try:\n"
        "            handler(_fresh_context(ctx), spec.params)  # MUTANT：失败尝试的半截写入不回滚\n"
        "            return\n"
        "        except Exception as exc:\n",
    ),
    "S2": (
        "service·重试耗尽后保留处理器抛出的错误类型与错误码",
        "procedo/tasks/service_retry.py",
        "                if isinstance(exc, EngineExecutionError):\n"
        "                    _annotate(exc, retried)\n"
        "                    raise  # 同一个对象抛回去：类型 / code / traceback 原样\n"
        "                raise _wrap(spec, exc, retried) from exc\n",
        "                raise _wrap(spec, exc, retried) from exc  # MUTANT：耗尽后一律包成裸引擎错误，错误码丢失\n",
    ),
    # ---- 第三轮：「静默多做了」方向（引擎缺陷的主要形态）----
    "D1": (
        "撤回·一次撤回只发一条撤回成功事件",
        TR,
        "        kernel.record_event(\n            DomainEvent.TASK_WITHDRAWN,\n",
        "        for _ in range(2):  # MUTANT：撤回成功事件多发一次\n"
        "          kernel.record_event(\n            DomainEvent.TASK_WITHDRAWN,\n",
    ),
    "D2": (
        "撤回·并行会签完结后撤一票，同意数只减一（继承基数路径）",
        WS,
        "    rebuilt.approve_count = max(0, base.approve_count - 1)\n",
        "    rebuilt.approve_count = max(0, base.approve_count - 2)  # MUTANT：撤一票却减两票\n",
    ),
    "D3": (
        "撤回·节点未完结时撤一票，同意数只减一（同令牌路径）",
        "procedo/engine/withdraw/withdraw_strategies.py",
        "    token.approve_count = max(0, token.approve_count - 1)\n",
        "    token.approve_count = max(0, token.approve_count - 2)  # MUTANT：撤一票却减两票\n",
    ),
    # ---- 第四轮：操作面（按钮 / 时限）规则——用户直接看见的东西 ----
    "B1": (
        "按钮·已认领任务的待办上应有「转办」",
        "procedo/tasks/actions.py",
        '    "transfer",\n    "assist",\n',
        '    "assist",\n',
    ),
    "B2": (
        "按钮·候选池任务必须先认领，不能直接办结",
        "procedo/tasks/actions.py",
        '        actions: list[str] = ["claim"]  # 候选任务：先认领（complete 须 assignee 已固定）\n',
        '        actions: list[str] = ["claim", "complete"]  # MUTANT：候选任务不认领也能直接办结\n',
    ),
    "B3": (
        "按钮·咨询意见未交回时，主任务的待办不应照列「办结」等按钮",
        "procedo/tasks/actions.py",
        "    if consult_held:\n"
        "        return [a for a in actions if a not in _CONSULT_HELD_BLOCKED]\n"
        "    return actions\n",
        "    return actions  # MUTANT：咨询持有中按钮照列\n",
    ),
    "B4": (
        "时限·撤回重建的待办继承原任务时限",
        "procedo/engine/withdraw/withdraw_strategies.py",
        "    carry_deadline_jobs_of(session, request.history.task_id, request.instance.id, task)\n"
        "    return RebuildResult(task=task, token_id=token.id, vote_retracted=True)\n",
        "    pass  # MUTANT：撤回重建的待办不继承时限\n"
        "    return RebuildResult(task=task, token_id=token.id, vote_retracted=True)\n",
    ),
    # ---- 第五轮：其余动作族（认领 / 暂停 / 转办 / 驳回 / 加签 / 咨询）----
    "CL1": (
        "认领·候选池任务只有候选人才能认领",
        "procedo/engine/commands/task_actions.py",
        "            if not instance.simulated:\n                require_candidate(ctx.session, task_id, user, org)\n",
        "            if False:  # MUTANT：任何人都能认领候选池任务\n                require_candidate(ctx.session, task_id, user, org)\n",
    ),
    "CL2": (
        "认领·已被别人认领的任务不能再认领",
        "procedo/engine/commands/task_actions.py",
        "        if person_key(task.assignee) != person_key(user):  # 已被认领/直派\n"
        '            raise TaskNotAvailableError(f"任务已被 {task.assignee} 认领")\n',
        "        _MUTANT_CL2 = person_key  # MUTANT：已被认领的任务别人也能认领\n",
    ),
    "OP1": (
        "操作·实例暂停期间不能办理任务",
        "procedo/engine/commands/task_actions.py",
        "        if instance.state == InstanceState.PAUSED.value:\n"
        '            raise TaskNotAvailableError("实例已暂停，恢复后才可操作")\n',
        "        _MUTANT_OP1 = instance.state  # MUTANT：暂停的实例上照样能办任务\n",
    ),
    "TR1": (
        "转办·转办后原办理人的待办收走、进历史",
        "procedo/engine/commands/task_transfer.py",
        '        kernel.archive_task(ctx.session, task, outcome="transfer", comment=comment, actor=actor)\n'
        "        return self._task_info(new_task)\n",
        "        return self._task_info(new_task)  # MUTANT：转办后原办理人的待办不收走\n",
    ),
    "TR2": (
        "时限·转办后的新待办带原时限",
        "procedo/engine/commands/task_transfer.py",
        "            ctx, task, assignee=to_user, operator=actor, root=task.root_task_id or task.id\n"
        "        )\n"
        "        carry_deadline_jobs(ctx.session, task, new_task)\n",
        "            ctx, task, assignee=to_user, operator=actor, root=task.root_task_id or task.id\n"
        "        )\n"
        "        pass  # MUTANT：转办后的新待办不带原时限\n",
    ),
    "TR3": (
        "转办·串行会签里转办，席位名单同步换人",
        "procedo/engine/commands/task_transfer.py",
        "        sync_transfer_serial_seat(ctx.session, task.token_id, task.assignee, to_user)\n",
        "        pass  # MUTANT：串行会签转办后席位名单不换人\n",
    ),
    "RJ1": (
        "驳回·驳回后并行兄弟分支不再继续",
        "procedo/tasks/reject_flow.py",
        "            if other.id != token.id:\n"
        '                kernel.cancel_token(ctx.session, other, cause="reject", actor=actor)\n',
        "            if False:  # MUTANT：驳回后并行兄弟分支继续跑\n"
        '                kernel.cancel_token(ctx.session, other, cause="reject", actor=actor)\n',
    ),
    "RJ2": (
        "驳回·驳回后的重办任务是「被驳回后重办」，不是普通新任务",
        "procedo/tasks/reject_flow.py",
        "            source_activity_code=node.code,\n            reject_flag=True,\n            manual_participants=manual,\n",
        "            source_activity_code=node.code,\n            reject_flag=False,  # MUTANT：驳回后的重办任务变成普通新任务\n            manual_participants=manual,\n",
    ),
    "RJ3": (
        "驳回·没给目标时退回来源节点",
        "procedo/tasks/reject_flow.py",
        "        reject_target = (\n"
        "            target or (spec.reject_target if spec else None) or token.source_activity_code\n"
        "        )\n",
        "        reject_target = target or (spec.reject_target if spec else None)  # MUTANT：驳回不回退到来源节点\n",
    ),
    "AD1": (
        "加签·加签后应办人数随之增加",
        "procedo/engine/commands/task_countersign_add.py",
        "        token.item_count = base_seats + len(denominator_extras)\n",
        "        token.item_count = base_seats  # MUTANT：加签不改应办人数\n",
    ),
    "AD3": (
        "加签·串行会签里加签，席位名单同步补人",
        "procedo/engine/commands/task_countersign_add.py",
        "        append_serial_seats(token, list(dict.fromkeys(new_users)))\n",
        "        pass  # MUTANT：串行会签加签后席位名单不补\n",
    ),
    "CS1": (
        "咨询·咨询意见没交回时主任务不能办理",
        "procedo/engine/commands/task_consult.py",
        "    if open_consult:\n"
        '        raise TaskNotAvailableError(f"咨询中：咨询意见未全部交回（主任务暂不可操作）：{task.id}")\n',
        "    if False and open_consult:  # MUTANT：咨询没交回也能办主任务\n"
        '        raise TaskNotAvailableError(f"咨询中：咨询意见未全部交回（主任务暂不可操作）：{task.id}")\n',
    ),
    "C3": (
        "咨询·咨询只挂起发起咨询的那张待办，同节点其他会签人不受影响",
        "procedo/engine/commands/task_consult.py",
        "                TaskRow.instance_id == task.instance_id,\n"
        "                TaskRow.root_task_id == root,\n",
        "                TaskRow.instance_id == task.instance_id,\n"
        "                # MUTANT：咨询挂起同实例所有任务，不分发起人\n",
    ),
    "CC1": (
        "传阅·实例暂停期间不能标记传阅件已读",
        "procedo/engine/commands/task_cc.py",
        "            if instance.state == InstanceState.PAUSED.value:\n"
        '                raise TaskNotAvailableError("实例已暂停，恢复后才可标记传阅件已读")\n',
        "            # MUTANT：暂停实例上照样能标记传阅件已读\n",
    ),
    "MI1": (
        "撤回·按数据展开的多实例子流程，撤回要取消全部在跑的子实例",
        "procedo/engine/records/children.py",
        "    for child in children:\n"
        "        # 子树的令牌/后代/故障单由级联件统一收口（cause 后缀不触发本函数递归）\n",
        "    for child in children[:1]:  # MUTANT：只结算第一个子实例\n"
        "        # 子树的令牌/后代/故障单由级联件统一收口（cause 后缀不触发本函数递归）\n",
    ),
    "RE1": (
        "会签·驳回在会签里算不同意票，达到不同意出口（缺省全员不同意）才整节点退回",
        "procedo/tasks/reject_flow.py",
        '        expr = mi.disapprove_exit if mi is not None else "task.disapprove_count >= 1"\n',
        '        expr = "task.disapprove_count >= 1"  # MUTANT：会签驳回也按一票否决\n',
    ),
    "AS1": (
        "协办·协办不阻塞主任务（只有咨询才挂起）",
        "procedo/engine/commands/task_consult.py",
        '                TaskRow.task_type == "consult",\n                TaskRow.state == "ready",\n',
        '                TaskRow.task_type.in_(["consult", "assist"]),  # MUTANT：协办也当咨询挂起\n'
        '                TaskRow.state == "ready",\n',
    ),
    "WA1": (
        "等待·实例取消 / 收尾时关闭等待订阅",
        "procedo/tasks/wait.py",
        "        ctx.session.execute(\n"
        "            delete(MessageSubscriptionRow).where(\n"
        "                MessageSubscriptionRow.instance_id == ctx.instance.id,\n"
        "                MessageSubscriptionRow.node_id == ctx.node.code,\n"
        '                MessageSubscriptionRow.state == "open",\n'
        "            )\n"
        "        )\n",
        "        pass  # MUTANT：收尾时不关等待订阅\n",
    ),
    # ---- 对抗探索 2027-01-01：入口防线补强 ----
    "F1": (
        "转办·空目标必须在入口被拒（不能造出无人能认领的待办）",
        "procedo/engine/commands/task_transfer.py",
        '        require_people([to_user], "转办目标")\n',
        "        pass  # MUTANT：空目标不校验\n",
    ),
    "F2": (
        "咨询·咨询未交回只挂起主任务，协办交回不受影响",
        "procedo/engine/commands/task_consult.py",
        '    if task.task_type in ("consult", "assist"):\n'
        "        # 意见类任务不受他人咨询持有影响：咨询只软挂起主任务；\n"
        "        # 协办交回（complete_assist）与咨询意见交回同属「交回意见」，不该被主任务的咨询拦住。\n"
        "        return\n",
        '    if task.task_type == "consult":\n        return\n',
    ),
    "F3": (
        "转办·同一轮同一节点一人只能占一席（不能并给本节点在办或已投票的人）",
        "procedo/engine/commands/task_transfer.py",
        '                raise TaskNotAvailableError(f"目标人已在该节点有在办任务：{to_user}")\n',
        "                pass  # MUTANT：允许把席位并给本节点在办的人\n",
    ),
    "F4": (
        "时限·超时自动通过换棒后，下一棒重新起一份时限窗口",
        "procedo/tasks/user_task.py",
        "            carried = carry_deadline_jobs_of(ctx.session, task_id, ctx.instance.id, next_task)\n"
        "            if not carried:\n"
        "                # 超时自动通过（auto_approve）触发的换棒：触发换棒的定时 Job 已归档，\n"
        "                # 没有可承接的旧 Job——节点级 SLA 属于节点等待，给下一棒重新起一份时限窗口。\n"
        "                schedule_deadline_jobs(ctx, spec, next_task.id)\n",
        "            carry_deadline_jobs_of(ctx.session, task_id, ctx.instance.id, next_task)\n",
    ),
    "F5": (
        "驳回·驳回目标不存在抛领域异常（不是裸断言）",
        "procedo/tasks/reject_flow.py",
        '        if target_node is None:\n            raise RejectTargetMissing(f"驳回目标节点不存在：{reject_target}")\n',
        '        assert target_node is not None, f"驳回目标节点不存在：{reject_target}"\n',
    ),
    "F6": (
        "按钮·直派任务不列必然被拒的「取消认领」",
        "procedo/tasks/actions.py",
        "        if has_candidates is False:\n"
        '            actions = [a for a in actions if a != "unclaim"]\n',
        "        pass  # MUTANT：直派任务照列 unclaim\n",
    ),
    "F7": (
        "暂停·恢复时待办上显示的到期时刻跟着定时任务一起顺延",
        "procedo/engine/flow/instance_lifecycle.py",
        "            if paused_minutes:\n"
        "                for task in ctx.session.scalars(\n"
        "                    select(TaskRow).where(\n"
        "                        TaskRow.instance_id == instance_id,\n"
        "                        TaskRow.due_at.is_not(None),\n"
        "                    )\n"
        "                ):\n"
        "                    if task.due_at is not None:\n"
        "                        task.due_at = task.due_at + timedelta(minutes=paused_minutes)\n",
        "            pass  # MUTANT：恢复时不动待办 due_at\n",
    ),
    "F8": (
        "会签·否决条件进入节点即成立时按驳回退回（不是照常往下走）",
        "procedo/engine/pipeline/kernel_flow.py",
        '    if token.approval_exit == "reject" and kernel.behavior_of(node).reject_exit_via_target:\n'
        "        # 否决侧出口（进入节点即满足否决条件时走到这里）：与驳回动作同一条回退路径——\n"
        "        # 并行兄弟令牌归零、激活驳回目标（reject_flag=True）。行为能力标志区分节点。\n"
        "        from procedo.tasks.reject_exit import activate_reject_exit\n"
        "\n"
        "        activate_reject_exit(kernel, session, instance, node, token)\n"
        "        return\n",
        "    pass  # MUTANT：否决侧出口照旧走正常出线\n",
    ),
    # ---- 结构矩阵边缘格补齐批 2027-01-01（方法论第二批）----
    "F9": (
        "咨询·挂起按链根圈定（有人在咨询≠所有任务都跟着挂起）",
        "procedo/engine/services/task_service.py",
        "                    consult_held=(row.root_task_id or row.id) in held_roots,\n",
        "                    consult_held=len(held_roots) > 0,  # MUTANT：有咨询在办就挂起所有任务\n",
    ),
    "F10": (
        "驳回·撤回重建待办上无驳回目标是干净领域拒绝（不是挂起+无节点定位故障单）",
        "procedo/tasks/reject_flow.py",
        "            raise TaskNotAvailableError(\n"
        '                f"任务 {task_id} 无可用驳回目标（节点未配置 reject_target 且令牌无来源节点），"\n'
        '                "不可驳回；可办结或转办"\n'
        "            )\n",
        '            raise RejectTargetMissing(f"任务 {task_id} 无可用驳回目标")  # MUTANT：整笔挂起\n',
    ),
    "F11": (
        "时限·call_activity 子实例的实例级时限照常物化（与直发同权）",
        "procedo/engine/subprocess/subprocess_support.py",
        "    materialize_instance_deadline(\n"
        "        ctx,\n"
        "        child,\n"
        "        definition.deadline,\n"
        "        simulated=child.simulated,\n"
        "        now=ctx.kernel.config.now,\n"
        "    )\n",
        "    pass  # MUTANT：子实例的实例级时限不物化（静默丢弃）\n",
    ),
    "F12": (
        "时限·按数据展开的每个 MI 子实例各自物化实例级时限",
        "procedo/engine/subprocess/subprocess_fanout.py",
        "    for child in children:\n"
        "        materialize_instance_deadline(\n"
        "            ctx,\n"
        "            child,\n"
        "            definition.deadline,\n"
        "            simulated=child.simulated,\n"
        "            now=ctx.kernel.config.now,\n"
        "        )\n",
        "    pass  # MUTANT：MI 子实例的实例级时限不物化（静默丢弃）\n",
    ),
}


def verify() -> list[str]:
    """静态检查：每条变异的旧串必须在对应文件里恰好出现一次（代码改了导致定位不到时报告出来）。"""
    problems: list[str] = []
    for mid, (rule, rel, old, _new) in MUTANTS.items():
        path = REPO_ROOT / rel
        if not path.exists():
            problems.append(f"{mid} 文件不存在：{rel}")
            continue
        count = path.read_text(encoding="utf-8").count(old)
        if count != 1:
            problems.append(f"{mid} 旧串出现 {count} 次（应为 1）：{rel} | {rule}")
    return problems


def _export_copy() -> pathlib.Path:
    """把 HEAD 导出到一个临时副本目录（真实工作区零接触）。"""
    work = pathlib.Path(tempfile.mkdtemp(prefix="procedo-mutant-"))
    archive = subprocess.run(
        ["git", "archive", "HEAD"], cwd=REPO_ROOT, capture_output=True, check=True
    )
    subprocess.run(["tar", "-x", "-C", str(work)], input=archive.stdout, check=True)
    return work


def _pristine_copy(work: pathlib.Path, rel: str) -> None:
    dst = work / PRISTINE / rel
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / rel, dst)


def apply(work: pathlib.Path, mid: str) -> None:
    _, rel, old, new = MUTANTS[mid]
    path = work / rel
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    assert count == 1, f"{mid}: 期望旧串恰出现一次，实际 {count} 次（{rel}）"
    _pristine_copy(work, rel)
    path.write_text(text.replace(old, new), encoding="utf-8")


def restore(work: pathlib.Path) -> None:
    pdir = work / PRISTINE
    if not pdir.exists():
        return
    for src in pdir.rglob("*.py"):
        shutil.copy2(src, work / src.relative_to(pdir))


def run(work: pathlib.Path, mid: str, test_paths: list[str] | None = None) -> dict[str, object]:
    apply(work, mid)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-m", "pytest", "-rfE", "--no-header", "-p", "no:cacheprovider"]
    cmd.extend(test_paths or [])
    try:
        t0 = time.time()
        proc = subprocess.run(
            # 项目 addopts 已带 -q；这里不能再加（-qq 会吞掉 passed/failed 汇总行）
            cmd,
            cwd=work,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        out = proc.stdout + proc.stderr
        elapsed = round(time.time() - t0)
    finally:
        restore(work)
    (work / f"__mutant_{mid}.log").write_text(out, encoding="utf-8")
    summaries = [ln.strip() for ln in out.splitlines() if re.search(r"\d+ (passed|failed)", ln)]
    failed = [
        line[len("FAILED ") :].split(" - ")[0].strip()
        for line in out.splitlines()
        if line.startswith("FAILED ")
    ]
    result: dict[str, object] = {
        "id": mid,
        "rule": MUTANTS[mid][0],
        "exit": proc.returncode,
        "elapsed_s": elapsed,
        "summary": summaries[-1] if summaries else "(无汇总行)",
        "failed": failed,
    }
    (work / f"__result_{mid}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="业务规则变异探针")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出全部变异")
    sub.add_parser("verify", help="静态检查每条变异还能定位到代码")
    p_run = sub.add_parser("run", help="逐条改坏、跑测试、还原")
    p_run.add_argument("ids", nargs="+", help="变异编号，或 all")
    p_run.add_argument("--tests", nargs="+", default=None, help="只跑指定测试路径（缺省跑全量）")
    p_run.add_argument("--work-dir", default=None, help="复用一个已导出的临时副本")
    args = parser.parse_args()

    if args.cmd == "list":
        for mid, (rule, rel, _old, _new) in MUTANTS.items():
            print(f"{mid:<5} {rule}  [{rel}]")
        return
    if args.cmd == "verify":
        problems = verify()
        for p in problems:
            print("FAIL", p)
        sys.exit(1 if problems else 0)
    if args.cmd == "run":
        ids = list(MUTANTS) if args.ids == ["all"] else args.ids
        for mid in ids:
            if mid not in MUTANTS:
                sys.exit(f"未知变异编号：{mid}")
        work = pathlib.Path(args.work_dir) if args.work_dir else _export_copy()
        if not (work / "procedo").is_dir():
            sys.exit(f"不是仓库副本：{work}")
        print(f"work={work}", flush=True)
        for mid in ids:
            run(work, mid, args.tests)
        return


if __name__ == "__main__":
    main()
