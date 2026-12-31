"""发起人席位移交（UserTaskSpec.originator_to_manager）。

发起人出现在审批名单里时，这一席交给其上级（目录 manager_of，单跳）——
自己不批自己，但审批链不因发起人在名单里而断掉。与 auto_pass_originator
（跳过＝计一票同意）的区别：本策略是**换人**，上级要真办这一票。

只动指派名单：候选槽不走参与者策略（与 auto_pass_* 同口径）；手动名单
（加签扩员/驳回复活的历史定格）在管线更早处直接返回，同样不受影响。

席位去向：上级查无、上级就是本人、或上级已在名单中（不给同一人建两席）
＝该席位撤销；名单因此全空时走既有「无参与者兜底」。取不到上级（未配置
组织目录，或目录只实现了核心面、没有 manager_of）却声明了本策略＝技术故障，
不静默放行成发起人自批。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from procedo.engine.pipeline.kernel import EngineExecutionError

if TYPE_CHECKING:
    from procedo.definitions.builtin import UserTaskSpec
    from procedo.participants.org_directory import CoreOrgDirectory

__all__ = ["hand_off_originator_seat"]


def hand_off_originator_seat(
    spec: UserTaskSpec,
    todo: list[str],
    org: CoreOrgDirectory | None,
    *,
    start_user: str,
) -> list[str]:
    """把待办名单里的发起人换成其上级（原位顶替，名单次序不变）。

    次序不变是刻意的：串行会签按名单顺序交棒，发起人排第几棒，上级就接第几棒。
    ``start_user`` 显式传入（而非经 ctx）：加签与创建必须共用同一名单管线。
    """
    originator = start_user
    if not spec.originator_to_manager or originator not in todo:
        return todo
    lookup = getattr(org, "manager_of", None)  # 丰富面方法：内核只依赖核心面协议
    if org is None or not callable(lookup):
        raise EngineExecutionError(
            f"审批节点 {spec.code}（{spec.name or spec.code}）声明了 originator_to_manager"
            "（发起人席位移交上级），但取不到上级——"
            + (
                "未配置组织目录（EngineConfig.org）"
                if org is None
                else "目录未实现 manager_of（丰富面）"
            )
            + "。请补齐目录，或改用其他自审策略"
        )
    manager = lookup(originator)
    seated: list[str] = []
    for user in todo:
        if user == originator:
            if manager and manager != user and manager not in todo and manager not in seated:
                seated.append(manager)
            continue
        seated.append(user)
    return seated
