"""设计器表单面：表单文档 CRUD（/api/forms）。

表单不是引擎语义——引擎三边界只认 ``definition.input``；表单文档属于
「展示编排层」（docs/product/ui-system-design.md §6 表单双层模型），归宿主 /
设计器的布局存储，**内核零改动**。节点经 ``properties.form`` 引用表单 code
（FlowNode 扩展字段，随 Spec 往返无损），宿主渲染待办时按它取表单文档。

文件事实源：``<forms_dir>/<code>.json``。解析优先级与草稿目录同构：
显式 ``forms_dir`` > ``<definitions_dir>/forms/`` > 文件库同级 ``.forms`` >
每实例独立临时目录（内存库未配目录时不污染仓库）。整份记录单文件存取，
安全边界（路径穿越 / 隐藏文件 / 原子写）单源于 :mod:`.json_files`。
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from .json_files import read_json, resolve_json_path, root_of, write_json_atomic

__all__ = ["register_form_routes", "resolve_forms_dir"]

# 与草稿同款的小写标识符约定；表单 code 会出现在流程 JSON 的 properties.form 里
CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

_RECORD_KEYS = (
    "code",
    "name",
    "model_code",
    "flow_code",
    "created_at",
    "updated_at",
    "data_items",
    "compiled",
    "sheet",
)


def _validate_record(code: str, body: Any) -> dict[str, Any]:
    """写入前的形状检查：表单无引擎语义可校验，这里只守结构与 code 一致性。"""
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="表单记录必须是 JSON 对象")
    if body.get("code") != code:
        raise HTTPException(
            status_code=422,
            detail=f"记录 code 与 URL 不一致（URL {code!r} / body {body.get('code')!r}）"
            "——不支持就地改 code，请另存为新表单",
        )
    sheet = body.get("sheet")
    draft = sheet.get("draft") if isinstance(sheet, dict) else None
    draft_ok = (
        isinstance(draft, dict)
        and isinstance(draft.get("attributes"), dict)
        and isinstance(draft.get("controls"), dict)
        and isinstance(draft.get("layout"), list)
    )
    if not draft_ok:
        raise HTTPException(
            status_code=422,
            detail="表单记录缺 sheet.draft（attributes/controls/layout）——不是设计器写出的文档",
        )
    if body.get("data_items") is not None and not isinstance(body.get("data_items"), list):
        raise HTTPException(status_code=422, detail="data_items 必须是数组")
    # 模型归属（模型驱动）：字符串 code 或 null
    model_code = body.get("model_code")
    if model_code is not None and (not isinstance(model_code, str) or not model_code):
        raise HTTPException(status_code=422, detail="model_code 须为非空字符串或 null")
    compiled = body.get("compiled")
    if compiled is not None and not (
        isinstance(compiled, dict)
        and isinstance(compiled.get("input"), dict)
        and isinstance(compiled.get("form_layout"), dict)
        and isinstance(compiled.get("diagnostics"), list)
    ):
        raise HTTPException(
            status_code=422,
            detail="compiled 须含 input/form_layout/diagnostics（设计器保存时现算的运行时产物）",
        )
    unknown = set(body) - set(_RECORD_KEYS)
    if unknown:
        raise HTTPException(status_code=422, detail=f"未知字段：{'、'.join(sorted(unknown))}")
    return body


def _summary(path: Path, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("code") != path.stem:
        return {
            "code": path.stem,
            "name": "",
            "flow_code": None,
            "updated_at": None,
            "valid": False,
            "error": "记录缺失或 code 与文件名不一致",
        }
    return {
        "code": data["code"],
        "name": str(data.get("name") or ""),
        "flow_code": data.get("flow_code"),
        "updated_at": data.get("updated_at"),
        "valid": True,
        "error": "",
    }


def register_form_routes(app: FastAPI, forms_dir: str | Path) -> None:
    """把表单 CRUD 挂到应用上（``app.state.forms`` 存根目录）。"""
    root = root_of(forms_dir)
    app.state.forms_dir = str(root)

    @app.get("/api/forms")
    def list_forms() -> dict[str, Any]:
        """目录清单：坏文件如实列出（valid=false + error），不炸整个列表。"""
        forms: list[dict[str, Any]] = []
        for path in sorted(root.glob("*.json")):
            try:
                data = read_json(path)
            except HTTPException as exc:
                forms.append(
                    {
                        "code": path.stem,
                        "name": "",
                        "flow_code": None,
                        "updated_at": None,
                        "valid": False,
                        "error": str(exc.detail)[:300],
                    }
                )
                continue
            forms.append(_summary(path, data))
        return {"dir": str(root), "forms": forms}

    @app.get("/api/forms/{code}")
    def get_form(code: str) -> dict[str, Any]:
        path = resolve_json_path(root, f"{code}.json")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"表单不存在：{code}")
        data = read_json(path)
        if not isinstance(data, dict) or data.get("code") != code:
            raise HTTPException(status_code=422, detail=f"表单记录损坏：{code}")
        return data

    @app.get("/api/forms/{code}/runtime")
    def get_form_runtime(code: str) -> dict[str, Any]:
        """运行时表单产物：表单记录 compiled 字段的直接投影。

        宿主（todo_center / 模板 app 的 /api/form-model）取它交给 PUIForm 渲染。
        表单还没有 compiled（没在设计器里保存过）→ 404，提示先保存一次。
        """
        path = resolve_json_path(root, f"{code}.json")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"表单不存在：{code}")
        record = read_json(path)
        compiled = record.get("compiled") if isinstance(record, dict) else None
        if not isinstance(compiled, dict):
            raise HTTPException(
                status_code=404,
                detail=f"表单 {code} 还没有运行时产物——在表单设计器里保存一次即生成",
            )
        return {
            "code": code,
            "input": compiled.get("input"),
            "form_layout": compiled.get("form_layout"),
            "diagnostics": compiled.get("diagnostics") or [],
        }

    @app.put("/api/forms/{code}")
    def put_form(code: str, body: dict[str, Any]) -> dict[str, Any]:
        if not CODE_PATTERN.match(code):
            raise HTTPException(
                status_code=422, detail=f"表单 code 须匹配 {CODE_PATTERN.pattern}：{code!r}"
            )
        record = _validate_record(code, body)
        write_json_atomic(resolve_json_path(root, f"{code}.json"), record)
        return {"code": code}

    @app.delete("/api/forms/{code}")
    def delete_form(code: str) -> dict[str, Any]:
        path = resolve_json_path(root, f"{code}.json")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"表单不存在：{code}")
        path.unlink()
        return {"code": code}


def resolve_forms_dir(
    definitions_dir: str | None,
    forms_dir: str | Path | None,
    raw_db_path: str,
) -> Path:
    """表单目录解析（与 drafts.resolve_drafts_dir 同构）。"""
    if forms_dir is not None:
        return root_of(forms_dir)
    if definitions_dir:
        return root_of(Path(definitions_dir).expanduser().resolve() / "forms")
    from .drafts import _file_db_path

    db_path = _file_db_path(raw_db_path)
    if db_path is not None:
        return root_of(db_path.parent / ".forms")
    return Path(tempfile.mkdtemp(prefix="procedo-forms-"))
