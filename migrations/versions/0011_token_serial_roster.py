"""串行会签当轮席位快照（行为契约与撤回重构 v3）：wf_token.serial_roster。

Revision ID: 0011_token_serial_roster
Revises: 0010_instance_result
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_token_serial_roster"
down_revision = "0010_instance_result"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return name in {c["name"] for c in insp.get_columns("wf_token")}


def upgrade() -> None:
    if _has_column("serial_roster"):  # 基线 create_all 新库已含
        return
    op.add_column("wf_token", sa.Column("serial_roster", sa.JSON(), nullable=True))


def downgrade() -> None:
    if _has_column("serial_roster"):
        op.drop_column("wf_token", "serial_roster")
