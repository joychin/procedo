"""Alembic 基线（kernel-v2 spec §14 尾注）：upgrade head 建全表；create_all 库 stamp 对齐。

两条建库路（引擎启动 create_all / alembic upgrade head）同源同构；
既有 create_all 库先 stamp 再 upgrade 幂等无损。
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from procedo.persistence.db import create_schema
from procedo.persistence.orm import Base

ROOT = Path(__file__).parent.parent


def _cfg(db_path: Path) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _tables(db_path: Path) -> set[str]:
    return set(inspect(create_engine(f"sqlite:///{db_path}")).get_table_names())


def test_upgrade_head_creates_all_tables(tmp_path: Path):
    db = tmp_path / "fresh.db"
    command.upgrade(_cfg(db), "head")
    assert _tables(db) == set(Base.metadata.tables) | {"alembic_version"}
    # 批1外移回归钉：目录表随示例、wf_designer_draft 表删除（拍板 ②A/④A）
    assert "wf_designer_draft" not in Base.metadata.tables
    assert not any(name.startswith("org_") for name in Base.metadata.tables)


def test_create_all_database_stamps_head_cleanly(tmp_path: Path):
    """既有 create_all 库：stamp 对齐版本标记（无 DDL），再 upgrade 幂等。"""
    db = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db}")
    create_schema(engine)
    engine.dispose()
    before = _tables(db)

    command.stamp(_cfg(db), "head")
    command.upgrade(_cfg(db), "head")

    assert "alembic_version" in _tables(db)  # 仅多出版本标记
    assert _tables(db) - {"alembic_version"} == before
    assert set(Base.metadata.tables) <= _tables(db)


def test_orm_metadata_matches_migration_head(tmp_path: Path):
    """迁移真漂移检测（全仓 review 2026-12-28 X1）。

    旧测试只在「当前 metadata vs 当前 metadata」之间对照（0001 用 create_all
    建库，恒等）——ORM 加列忘写迁移永远不会红。这里用 alembic autogenerate 的
    compare_metadata 对 head 库做差集：非空即漂移。
    """
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    db = tmp_path / "drift.db"
    command.upgrade(_cfg(db), "head")
    engine = create_engine(f"sqlite:///{db}")
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn)
            diff = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    assert diff == [], f"ORM 元数据与迁移 head 漂移：{diff}"


def _column(db_path: Path, table: str, name: str) -> dict | None:
    insp = inspect(create_engine(f"sqlite:///{db_path}"))
    return next((c for c in insp.get_columns(table) if c["name"] == name), None)


def test_migration_0013_adds_independent_column_from_previous_head(tmp_path: Path):
    """0013_instance_independent（同步异步收口批 1）：空库升到 head、停在旧 head 的
    既有库再升，``wf_process_instance.independent`` 都是 NOT NULL；create_all 新库同列。

    两件事钉死：① **幂等守卫不可省**——基线 0001 是 create_all **当前**元数据，新库
    建表已含本列，0013 必须跳过（拍板原文「裸 add_column」实施时实测撞 duplicate
    column，见迁移 docstring 的偏离说明）；② 既有库补列后与 ORM 同形。
    不加 server_default、不回填是拍板：带实例行的旧库在 SQLite 上会被
    ``Cannot add a NOT NULL column with default value NULL`` 拒绝，属「开发早期、无
    老数据」前提下接受的代价。
    """
    # 空库一步到 head：基线已带列，0013 幂等跳过、不撞 duplicate column
    fresh = tmp_path / "fresh.db"
    command.upgrade(_cfg(fresh), "head")
    column = _column(fresh, "wf_process_instance", "independent")
    assert column is not None and column["nullable"] is False

    # 既有库（停在 0012、表里没有本列）：升到 0012 后删列模拟，再升 head 由 0013 补回
    legacy = tmp_path / "legacy.db"
    command.upgrade(_cfg(legacy), "0012_token_count_base")
    engine = create_engine(f"sqlite:///{legacy}")
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE wf_process_instance DROP COLUMN independent"))
    engine.dispose()
    assert _column(legacy, "wf_process_instance", "independent") is None
    command.upgrade(_cfg(legacy), "head")
    column = _column(legacy, "wf_process_instance", "independent")
    assert column is not None and column["nullable"] is False

    # create_all 建库路同源
    created = tmp_path / "created.db"
    engine = create_engine(f"sqlite:///{created}")
    create_schema(engine)
    engine.dispose()
    assert _column(created, "wf_process_instance", "independent") is not None


def test_single_alembic_head_is_0013():
    """Alembic 单 head 守卫：head 恰为 0013_instance_independent。"""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg(Path("x.db")))
    assert script.get_heads() == ["0013_instance_independent"]
