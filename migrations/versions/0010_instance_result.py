"""流程响应契约（2026-12-30，同步调用 + 响应契约批）：wf_process_instance.result。

结果信封 FlowResult{outcome, code, message, data} 落列——结束节点求值写入，
completed 实例恒有值；cancelled/terminated 为 NULL。同步调用（``sync=true``）、
结果查询端点与 process_completed 事件载荷共用这一份。

Revision ID: 0010_instance_result
Revises: 0009_drop_designer_scenario
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_instance_result"
down_revision = "0009_drop_designer_scenario"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return name in {c["name"] for c in insp.get_columns("wf_process_instance")}


def upgrade() -> None:
    if _has_column("result"):  # 基线 create_all 新库已含（幂等跳过，同 0003/0008）
        return
    op.add_column("wf_process_instance", sa.Column("result", sa.JSON(), nullable=True))


def downgrade() -> None:
    if not _has_column("result"):
        return
    op.drop_column("wf_process_instance", "result")
