"""并行会签撤回重建继承计数基数：wf_token.count_base_token_id。

Revision ID: 0012_token_count_base
Revises: 0011_token_serial_roster
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_token_count_base"
down_revision = "0011_token_serial_roster"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return name in {c["name"] for c in insp.get_columns("wf_token")}


def upgrade() -> None:
    if _has_column("count_base_token_id"):  # 基线 create_all 新库已含
        return
    op.add_column("wf_token", sa.Column("count_base_token_id", sa.String(36), nullable=True))


def downgrade() -> None:
    if _has_column("count_base_token_id"):
        op.drop_column("wf_token", "count_base_token_id")
