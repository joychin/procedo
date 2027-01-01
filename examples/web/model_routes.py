"""设计器模型面：业务模型（字段定义）CRUD（/api/models）。

模型（业务对象）是表单与流程的共同底座（面向对象 / 模型驱动，对齐飞书 aPaaS 的
数据表与procedo的「业务模型」）：字段在模型上定义一次——
- **表单**属于模型：数据项面板列模型字段，拖进画布即绑定（控件绑的是模型字段编码）；
  表单里新拖出的字段保存时写进模型；
- **流程**挂在模型上：模型字段可同步成流程变量（连线条件 / 取人公式引用），
  流程节点经 ``properties.form`` 引用模型下的表单。

模型同样不是引擎语义（内核零改动）。文件事实源：``<models_dir>/<code>.json``，
解析优先级与草稿/表单目录同构：显式 ``models_dir`` > ``<definitions_dir>/models/`` >
文件库同级 ``.models`` > 每实例独立临时目录。
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from .json_files import read_json, resolve_json_path, root_of, write_json_atomic

__all__ = ["register_model_routes", "resolve_models_dir"]

# 模型 code：与表单/草稿同款的小写标识符约定
MODEL_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
# 字段编码要能当流程变量里的 CEL 标识符（同步成流程变量后直接引用）
FIELD_CODE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_RECORD_KEYS = (
    "code",
    "name",
    "description",
    "fields",
    "flows",
    "created_at",
    "updated_at",
)
# 字段（数据项）允许出现的键——形状与前端 DataItem 同构（只校验关键三项）
_FIELD_KEYS = {
    "code",
    "name",
    "name_i18n",
    "propertyType",
    "isSystem",
    "defaultValue",
    "requiredFormula",
    "displayFormula",
    "readonlyCondition",
    "verifyFormula",
    "properties",
    "controlType",
    "parentCode",
    "pending",
    "schemaCode",
}


def _validate_field(index: int, field: Any) -> None:
    if not isinstance(field, dict):
        raise HTTPException(status_code=422, detail=f"fields[{index}] 必须是对象")
    code = field.get("code")
    name = field.get("name")
    property_type = field.get("propertyType")
    if not isinstance(code, str) or not FIELD_CODE_PATTERN.match(code):
        raise HTTPException(
            status_code=422,
            detail=f"fields[{index}].code 须为合法标识符（字母/下划线开头）：{code!r}",
        )
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(status_code=422, detail=f"fields[{index}].name 不能为空")
    if not isinstance(property_type, int) or isinstance(property_type, bool):
        raise HTTPException(
            status_code=422, detail=f"fields[{index}].propertyType 必须是整数类型编码"
        )
    unknown = set(field) - _FIELD_KEYS
    if unknown:
        raise HTTPException(
            status_code=422, detail=f"fields[{index}] 含未知字段：{'、'.join(sorted(unknown))}"
        )


def _validate_record(code: str, body: Any) -> dict[str, Any]:
    """写入前的形状检查：模型无引擎语义可校验，这里只守结构与编码约定。"""
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="模型记录必须是 JSON 对象")
    if body.get("code") != code:
        raise HTTPException(
            status_code=422,
            detail=f"记录 code 与 URL 不一致（URL {code!r} / body {body.get('code')!r}）"
            "——不支持就地改 code，请另存为新模型",
        )
    if not isinstance(body.get("name"), str) or not body["name"].strip():
        raise HTTPException(status_code=422, detail="name 不能为空")
    fields = body.get("fields")
    if not isinstance(fields, list):
        raise HTTPException(status_code=422, detail="fields 必须是数组")
    seen: set[str] = set()
    for index, field in enumerate(fields):
        _validate_field(index, field)
        field_code = field["code"]
        if field_code in seen:
            raise HTTPException(status_code=422, detail=f"字段编码重复：{field_code}（模型内唯一）")
        seen.add(field_code)
    flows = body.get("flows")
    if flows is not None and not (
        isinstance(flows, list) and all(isinstance(item, str) for item in flows)
    ):
        raise HTTPException(status_code=422, detail="flows 必须是流程 code 字符串数组")
    unknown = set(body) - set(_RECORD_KEYS)
    if unknown:
        raise HTTPException(status_code=422, detail=f"未知字段：{'、'.join(sorted(unknown))}")
    return body


def _summary(path: Path, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("code") != path.stem:
        return {
            "code": path.stem,
            "name": "",
            "field_count": 0,
            "flow_count": 0,
            "updated_at": None,
            "valid": False,
            "error": "记录缺失或 code 与文件名不一致",
        }
    fields = data.get("fields")
    flows = data.get("flows")
    return {
        "code": data["code"],
        "name": str(data.get("name") or ""),
        "field_count": len(fields) if isinstance(fields, list) else 0,
        "flow_count": len(flows) if isinstance(flows, list) else 0,
        "updated_at": data.get("updated_at"),
        "valid": True,
        "error": "",
    }


def register_model_routes(app: FastAPI, models_dir: str | Path) -> None:
    """把业务模型 CRUD 挂到应用上（``app.state.models_dir`` 存根目录）。"""
    root = root_of(models_dir)
    app.state.models_dir = str(root)

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        """模型清单（坏文件如实列出 valid=false + error，不炸整个列表）。"""
        models: list[dict[str, Any]] = []
        for path in sorted(root.glob("*.json")):
            try:
                data = read_json(path)
            except HTTPException as exc:
                models.append(
                    {
                        "code": path.stem,
                        "name": "",
                        "field_count": 0,
                        "flow_count": 0,
                        "updated_at": None,
                        "valid": False,
                        "error": str(exc.detail)[:300],
                    }
                )
                continue
            models.append(_summary(path, data))
        return {"dir": str(root), "models": models}

    @app.get("/api/models/{code}")
    def get_model(code: str) -> dict[str, Any]:
        path = resolve_json_path(root, f"{code}.json")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"模型不存在：{code}")
        data = read_json(path)
        if not isinstance(data, dict) or data.get("code") != code:
            raise HTTPException(status_code=422, detail=f"模型记录损坏：{code}")
        return data

    @app.put("/api/models/{code}")
    def put_model(code: str, body: dict[str, Any]) -> dict[str, Any]:
        if not MODEL_CODE_PATTERN.match(code):
            raise HTTPException(
                status_code=422, detail=f"模型 code 须匹配 {MODEL_CODE_PATTERN.pattern}：{code!r}"
            )
        record = _validate_record(code, body)
        write_json_atomic(resolve_json_path(root, f"{code}.json"), record)
        return {"code": code}

    @app.delete("/api/models/{code}")
    def delete_model(code: str) -> dict[str, Any]:
        path = resolve_json_path(root, f"{code}.json")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"模型不存在：{code}")
        path.unlink()
        return {"code": code}


def resolve_models_dir(
    definitions_dir: str | None,
    models_dir: str | Path | None,
    raw_db_path: str,
) -> Path:
    """模型目录解析（与 drafts / forms 目录解析同构）。"""
    if models_dir is not None:
        return root_of(models_dir)
    if definitions_dir:
        return root_of(Path(definitions_dir).expanduser().resolve() / "models")
    from .drafts import _file_db_path

    db_path = _file_db_path(raw_db_path)
    if db_path is not None:
        return root_of(db_path.parent / ".models")
    return Path(tempfile.mkdtemp(prefix="procedo-models-"))
