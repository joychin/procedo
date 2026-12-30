"""撤回事件令牌字段契约与消息启动定格保护（来源：behavior-withdraw-redesign.md，2026-12-30）。

来源：P3 review（P3-1 / T14）。
- P3-1：`vote_retracted=True`（原地减票）时 `new_token_id` 仍为重建待办所在令牌 id（非 None），
  旧兼容键 `new_token` 才为 None；文档与代码统一按此口径，本条钉死防分裂。
- T14：`start_on_message` 的启动定格订阅（`node_id="(start)"`、`token_id=""`）不参与
  节点令牌维度的 `superseded` 作废；实例上发生撤回后，该 message_id 依旧防重不重复起实例。
"""

from __future__ import annotations

from sqlalchemy import select

from procedo.api import FlowBuilder, MultiInstance, ProcessEngine
from procedo.definitions.definition import StartMessageDecl
from procedo.persistence.orm import MessageSubscriptionRow


def test_task_withdrawn_in_place_token_ids() -> None:
    """P3-1：非串行原令牌仍存活时原地减票，new_token_id 等于原令牌 id，new_token 为 None。"""
    engine = ProcessEngine()
    engine.repository.deploy(
        FlowBuilder("wd_inplace_evt")
        .start()
        .user_task(
            "a",
            assignees=["'u_a'", "'u_c'"],
            multi_instance=MultiInstance(mode="parallel"),
        )
        .user_task("b", assignee="'u_b'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    iid = engine.runtime.start_process("wd_inplace_evt", start_user="u_s")
    task_a = engine.task.list_tasks(instance_id=iid, assignee="u_a")[0]
    engine.task.complete(task_a.id, actor="u_a")
    # 并行会签 2 人只办了 1 票，出口未达成，原令牌仍 UNFINISHED → 走原地减票分支
    rebuilt_task = engine.task.withdraw(task_a.id, actor="u_a")
    assert rebuilt_task.id  # 返回新的待办任务（仍挂原令牌）

    events = [e for e in engine.history.events(iid, limit=None) if e.event_name == "task_withdrawn"]
    assert len(events) == 1
    payload = events[0].payload
    assert payload["vote_retracted"] is True
    assert payload["new_token"] is None  # 旧兼容键：原地减票未新建令牌
    assert payload["new_token_id"] == payload["token_id"] == task_a.token_id
    assert payload["new_token_id"] is not None
    assert payload["new_task_id"] == rebuilt_task.id

    # 后续处理人所在令牌查得到这条重建待办，且原令牌票数只减一次
    with engine.session_factory() as session:
        from procedo.persistence.orm import TaskRow

        task_row = session.get(TaskRow, rebuilt_task.id)
        assert task_row is not None and task_row.token_id == task_a.token_id
    engine.close()


def test_message_start_subscription_not_superseded_by_withdraw() -> None:
    """T14：start-on-message 定格不被撤回作废，同一启动 message_id 不重复启动实例。"""
    engine = ProcessEngine()
    definition = (
        FlowBuilder("wd_msg_start")
        .start()
        .user_task("a", assignee="'u_a'")
        .user_task("b", assignee="'u_b'")
        .end()
        .connect("start", "a")
        .connect("a", "b")
        .connect("b", "end")
        .build()
    )
    definition.start_on_message = [StartMessageDecl(name="evt_in")]
    engine.repository.deploy(definition)

    assert engine.messages.publish_message("evt_in", message_id="m_start_1") is True
    instances = engine.runtime.list_instances()
    assert len(instances) == 1
    iid = instances[0].id

    with engine.session_factory() as session:
        start_subs = list(
            session.scalars(
                select(MessageSubscriptionRow).where(MessageSubscriptionRow.node_id == "(start)")
            )
        )
    assert len(start_subs) == 1
    assert start_subs[0].token_id == "" and start_subs[0].state == "matched"

    # 在该实例上办理 a 再撤回 a，触发订阅作废逻辑
    task_a = engine.task.list_tasks(instance_id=iid, assignee="u_a")[0]
    engine.task.complete(task_a.id, actor="u_a")
    engine.task.withdraw(task_a.id, actor="u_a")

    with engine.session_factory() as session:
        start_sub = session.get(MessageSubscriptionRow, start_subs[0].id)
        assert start_sub is not None
        assert start_sub.state == "matched"  # 未被置为 superseded

    # 同 message_id 再发启动消息：仍被定格防重，不再启动第二个实例
    again = engine.messages.publish_message("evt_in", message_id="m_start_1")
    assert again is False
    assert len(engine.runtime.list_instances()) == 1
    engine.close()
