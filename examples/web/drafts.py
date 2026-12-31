"""设计器草稿文件存储（示例侧语义；批 1 暂随 web 模块、批 2 随 web 一起外移 examples/）。

内核不再存草稿（拍板 2026-12-31 ④A/⑤A/⑥B）：
- 文件即待发布：``<drafts_root>/<code>.json`` 存在就是有未发布草稿；
- 发布成功即删文件；发布后再存编号从 1 起（``seq`` 不跨发布延续）；
- ``spec``（语义）与 ``layout``（画布坐标）分字段存，顶层另存
  ``code/name/seq/updated_at``。

草稿根目录解析优先级：显式 ``drafts_dir`` > ``<definitions_dir>/.drafts`` >
文件库同级 ``.drafts`` > 每实例独立临时目录（内存库未配目录时不污染仓库）。
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from procedo.api import DefinitionNotPublishedError, ProcessDefinition, load_definition, utc_now

from .json_files import read_json, resolve_json_path, root_of, write_json_atomic

__all__ = ["DraftStore", "resolve_drafts_dir"]


class DraftStore:
    """按 ``<root>/<code>.json`` 存放设计器草稿的小存储。"""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, code: str) -> Path:
        return resolve_json_path(self.root, f"{code}.json")

    def get(self, code: str) -> dict[str, Any] | None:
        path = self._path(code)
        if not path.is_file():
            return None
        data = read_json(path)
        return data if isinstance(data, dict) and "spec" in data else None

    def save(self, definition: ProcessDefinition) -> int:
        """保存草稿并返回 ``seq``（文件在则覆盖保留序号，文件不在从 1 起）。"""
        root = root_of(self.root)
        self.root = root
        spec = definition.model_dump(mode="json")
        layout = spec.pop("layout", None) or {}
        existing = self.get(definition.code)
        seq = int(existing["seq"]) if existing else 1
        write_json_atomic(
            self._path(definition.code),
            {
                "code": definition.code,
                "name": definition.name,
                "seq": seq,
                "spec": spec,
                "layout": layout,
                "updated_at": utc_now().isoformat(),
            },
        )
        return seq

    def remove(self, code: str) -> None:
        self._path(code).unlink(missing_ok=True)

    def list_drafts(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        result: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*.json")):
            data = self.get(path.stem)
            if data is not None and data.get("code"):
                result.append(data)
        return result

    def publish(self, code: str, engine: Any, *, published_by: str = "designer") -> Any:
        """读草稿发布到引擎定义仓库；成功后删草稿文件（失败保留草稿）。"""
        draft = self.get(code)
        if draft is None:
            raise DefinitionNotPublishedError(f"定义 {code} 没有待发布草稿")
        spec = dict(draft["spec"])
        spec["layout"] = draft.get("layout") or {}
        definition = load_definition(spec, engine.config.node_registry)
        verdict = engine.repository.deploy(definition, published_by=published_by)
        self.remove(code)
        return verdict


def _file_db_path(raw: str) -> Path | None:
    if not raw or raw == ":memory:" or "mode=memory" in raw:
        return None
    if raw.startswith("sqlite:///"):
        path_part = raw[len("sqlite:///") :].split("?", 1)[0]
        return Path(path_part).expanduser().resolve() if path_part else None
    if "://" in raw:
        return None
    return Path(raw).expanduser().resolve()


def resolve_drafts_dir(
    definitions_dir: str | None,
    drafts_dir: str | Path | None,
    raw_db_path: str,
) -> Path:
    if drafts_dir is not None:
        return root_of(drafts_dir)
    if definitions_dir:
        return root_of(Path(definitions_dir).expanduser().resolve() / ".drafts")
    db_path = _file_db_path(raw_db_path)
    if db_path is not None:
        return root_of(db_path.parent / ".drafts")
    return Path(tempfile.mkdtemp(prefix="procedo-drafts-"))
