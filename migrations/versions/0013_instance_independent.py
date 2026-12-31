"""独立子实例标记：wf_process_instance.independent 布尔列。

call_activity 的 ``independent=true`` 带出的子实例不参与父的撤回 / 终止级联
（级联按本列过滤；创建时定格，非子实例恒 False）。与共享元数据同源
（orm.py 加列后 create_all 新库自带；既有库走本迁移）。

写法（2027-01-01 拍板 + 实施期一处必要偏离）：不加 ``server_default``、不回填
（项目前提：开发早期、无老数据）。代价要知道：SQLite 对**已有行**的表拒绝无默认值
的 NOT NULL 加列（``Cannot add a NOT NULL column with default value NULL``），
PostgreSQL 同理（``contains null values``）——带实例数据的旧开发库请重建。

偏离：拍板原文是「裸 add_column、不要 0002 式幂等 _has_column」，实施时实测
**不可行**——基线 0001 是 create_all **当前**共享元数据，新库建表时已含本列，
无守卫的加列会在空库 upgrade head 时撞 duplicate column。这道幂等守卫与老数据
无关，是「基线＝当前元数据」架构对每条加列迁移的硬性要求（0002 / 0003 / 0008 /
0010 / 0011 / 0012 同款）。

Revision ID: 0013_instance_independent
Revises: 0012_token_count_base
Create Date: 2027-01-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_instance_independent"
down_revision = "0012_token_count_base"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return name in {c["name"] for c in insp.get_columns("wf_process_instance")}


def upgrade() -> None:
    # 基线 0001=create_all（共享元数据）——新库已含本列则幂等跳过（仅停在旧 head 的库需要追加）
    if _has_column("independent"):
        return
    op.add_column(
        "wf_process_instance",
        sa.Column("independent", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    if _has_column("independent"):
        op.drop_column("wf_process_instance", "independent")
