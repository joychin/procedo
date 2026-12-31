"""定义仓库只读查询面：verdict 预演与已发布定义读取。

RepositoryService 经 mixin 组合（engine.repository 入口不变）；拆出守
300 行红线。
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from procedo.engine.pipeline.ops import CommandContext

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from procedo.definitions.definition import ProcessDefinition
    from procedo.definitions.versioning import VersionVerdict
    from procedo.engine.pipeline.engine import ProcessEngine
    from procedo.persistence.orm import ProcessDefinitionRow

from procedo.definitions.definition import dump_definition, load_definition
from procedo.definitions.versioning import compute_verdict, content_hash_of
from procedo.errors import DefinitionNotPublishedError

__all__ = ["RepositoryReadMixin"]


class RepositoryReadMixin:
    """verdict（版本判定预演）与已发布定义读取。"""

    _engine: ProcessEngine

    def _baseline(self, session: Session, code: str, target_major: int | None) -> Any:
        """比较基线由 RepositoryService 提供。"""
        raise NotImplementedError

    def latest_row(self, code: str) -> dict[str, Any] | None:
        """最新已发布版本行摘要（草稿外移后仅反映已发布定义）。"""

        def _command(ctx: CommandContext) -> dict[str, Any] | None:
            from sqlalchemy import select

            from procedo.persistence.orm import ProcessDefinitionRow as _Row

            row = ctx.session.scalars(
                select(_Row)
                .where(_Row.code == code)
                .order_by(_Row.major.desc(), _Row.revision.desc())
                .limit(1)
            ).first()
            if row is None:
                return None
            return {"version": row.major, "status": row.status, "name": row.name}

        result: dict[str, Any] | None = self._engine.execute(_command)
        return result

    def published_versions(self, code: str) -> list[dict[str, Any]]:
        """某 code 的全部已发布版本（新→旧）。"""

        def _command(ctx: CommandContext) -> list[dict[str, Any]]:
            from sqlalchemy import select

            from procedo.persistence.orm import ProcessDefinitionRow as _Row

            rows = ctx.session.scalars(
                select(_Row)
                .where(_Row.code == code, _Row.status == "published")
                .order_by(_Row.major.desc(), _Row.revision.desc())
            ).all()
            return [
                {
                    "major": r.major,
                    "revision": r.revision,
                    "name": r.name,
                    "breaking": r.breaking,
                    "published_at": r.published_at.isoformat() if r.published_at else None,
                    "published_by": r.published_by,
                }
                for r in rows
            ]

        result: list[dict[str, Any]] = self._engine.execute(_command)
        return result

    def list_summaries(self) -> list[dict[str, Any]]:
        """已发布定义摘要列表（草稿侧 draft_version 由 web 文件草稿合并）。"""

        def _command(ctx: CommandContext) -> list[dict[str, Any]]:
            from sqlalchemy import select

            from procedo.persistence.orm import ProcessDefinitionRow as _Row

            summaries: dict[str, dict[str, Any]] = {}
            rows = ctx.session.scalars(
                select(_Row)
                .where(_Row.status.in_(("published", "retired")))
                .order_by(_Row.major.desc(), _Row.revision.desc())
            ).all()
            for r in rows:
                if r.code not in summaries:
                    summaries[r.code] = {
                        "code": r.code,
                        "name": r.name,
                        "draft_version": None,
                        "published_version": r.major if r.status == "published" else None,
                        "updated_at": (r.published_at or r.created_at).isoformat(),
                    }
                elif summaries[r.code]["published_version"] is None and r.status == "published":
                    summaries[r.code]["published_version"] = r.major
            return sorted(summaries.values(), key=lambda item: item["code"])

        result: list[dict[str, Any]] = self._engine.execute(_command)
        return result

    def verdict(
        self, definition: ProcessDefinition, *, target_major: int | None = None
    ) -> VersionVerdict:
        """版本判定预演（只判定不落库——AI/CI 先看后果再 deploy）。"""

        def _command(ctx: CommandContext) -> VersionVerdict:
            from sqlalchemy import select

            from procedo.persistence.orm import ProcessDefinitionRow as _Row

            content = dump_definition(
                load_definition(dump_definition(definition), self._engine.config.node_registry)
            )
            published = {
                (row.major, row.revision): row.content_hash
                for row in ctx.session.scalars(
                    select(_Row).where(_Row.code == definition.code, _Row.status == "published")
                )
            }
            return compute_verdict(
                self._baseline(ctx.session, definition.code, target_major),
                definition,
                content_hash_of(content),
                published_hashes=published,
            )

        result: VersionVerdict = self._engine.execute(_command)
        return result

    def get_definition(
        self, code: str, major: int | None = None, revision: int | None = None
    ) -> ProcessDefinition:
        """取已发布定义（默认最高 published；可显式钉 major/revision）。"""

        def _command(ctx: CommandContext) -> Any:
            row = self._published_row(ctx.session, code, major, revision)
            return load_definition(json.loads(row.content), self._engine.config.node_registry)

        result: ProcessDefinition = self._engine.execute(_command)
        return result

    def get_definition_json(
        self, code: str, major: int | None = None, revision: int | None = None
    ) -> dict[str, Any]:
        """取已发布定义的原始 JSON（快照用）。"""

        def _command(ctx: CommandContext) -> Any:
            row = self._published_row(ctx.session, code, major, revision)
            return json.loads(row.content)

        result: dict[str, Any] = self._engine.execute(_command)
        return result

    def _published_row(
        self, session: Session, code: str, major: int | None, revision: int | None
    ) -> ProcessDefinitionRow:
        from sqlalchemy import select

        from procedo.persistence.orm import ProcessDefinitionRow as _Row

        stmt = select(_Row).where(_Row.code == code, _Row.status == "published")
        if revision is not None and major is None:
            from procedo.errors import DefinitionError

            raise DefinitionError(
                f"指定 revision 须同时给 major（code={code} revision={revision}）"
            )
        if major is not None:
            stmt = stmt.where(_Row.major == major)
        if revision is not None:
            stmt = stmt.where(_Row.revision == revision)
        elif major is not None:
            # 只给 major＝取该维护分支最新 revision（
            # 修前无排序无 limit，SQLite 按插入序返回最旧 revise——钉 major 启动
            # 会跑 v1.0 而不是 v1.2）
            stmt = stmt.order_by(_Row.revision.desc()).limit(1)
        else:
            stmt = stmt.order_by(_Row.major.desc(), _Row.revision.desc()).limit(1)
        found = session.scalars(stmt).first()
        row: ProcessDefinitionRow | None = found
        if row is None:
            from procedo.errors import DefinitionRetiredError

            retired = session.scalars(
                select(_Row.id).where(_Row.code == code, _Row.status == "retired")
            ).first()
            if retired is not None:
                raise DefinitionRetiredError(
                    f"定义 {code} 已 retired，不接新实例（重新 deploy 可恢复）"
                )
            raise DefinitionNotPublishedError(
                f"已发布定义 {code}（major={major}, revision={revision}）不存在"
            )
        assert row is not None
        return row
