"""设计器表单面（/api/forms）：表单文档 CRUD 与安全边界。

表单不是引擎语义——引擎三边界只认 definition.input；表单文档是 ui-system-design
§6 的「展示编排层」，落 <definitions_dir>/forms/（文件模式）或库旁 .forms（托管
模式）。守的规则：
- 一张表单一个文件（<code>.json），code 与文件名一致，不支持就地改 code；
- 带病的表单文档不落盘（形状检查），坏文件在清单里如实报错不炸列表；
- 流程定义清单（/api/files）不收 forms/ 子目录——两套文件各归各的事实源。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from examples.web.app import create_app

EXAMPLES = Path(__file__).resolve().parents[2]


@pytest.fixture()
def workdir(tmp_path: Path) -> Path:
    directory = tmp_path / "definitions"
    directory.mkdir()
    source = json.loads((EXAMPLES / "02_countersign_branch.json").read_text(encoding="utf-8"))
    (directory / "countersign.json").write_text(
        json.dumps({**source, "code": "countersign"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return directory


@pytest.fixture()
def client(tmp_path: Path, workdir: Path) -> TestClient:
    app = create_app(db_file=tmp_path / "forms.db", definitions_dir=workdir)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_client(tmp_path: Path) -> TestClient:
    """未配置定义目录：表单面仍可用，落临时目录（托管/演示形态）。"""
    app = create_app(db_file=tmp_path / "db.db")
    with TestClient(app) as test_client:
        yield test_client


def _record(code: str, **overrides: object) -> dict:
    record = {
        "code": code,
        "name": "报销申请单",
        "flow_code": "countersign",
        "created_at": "2027-01-01T00:00:00",
        "updated_at": "2027-01-01T00:00:00",
        "data_items": [],
        "sheet": {
            "draft": {
                "attributes": {
                    "code": code,
                    "schemaCode": "countersign",
                    "name": "报销申请单",
                    "layoutType": "horizontal",
                    "borderMode": "open",
                    "formFramework": 3,
                },
                "controls": {},
                "layout": [],
            },
            "published": None,
            "history": [],
        },
    }
    record.update(overrides)
    return record


def test_form_put_get_list_roundtrip(client: TestClient, workdir: Path) -> None:
    """一张表单一个文件：PUT 落 <definitions_dir>/forms/<code>.json，GET 原样回读。"""
    resp = client.put("/api/forms/expense_form", json=_record("expense_form"))
    assert resp.status_code == 200
    form_file = workdir / "forms" / "expense_form.json"
    assert form_file.is_file()

    detail = client.get("/api/forms/expense_form")
    assert detail.status_code == 200
    assert detail.json()["flow_code"] == "countersign"

    listing = client.get("/api/forms").json()
    assert listing["dir"].endswith("forms")
    assert [item["code"] for item in listing["forms"]] == ["expense_form"]
    assert listing["forms"][0]["valid"] is True


def test_form_file_listing_skips_forms_dir(client: TestClient, workdir: Path) -> None:
    """forms/ 子目录不是流程定义事实源——/api/files 不收它。"""
    client.put("/api/forms/expense_form", json=_record("expense_form"))
    files = client.get("/api/files").json()
    assert [item["file"] for item in files["files"]] == ["countersign.json"]


def test_form_put_rejects_code_mismatch(client: TestClient) -> None:
    """就地改 code＝改哪份都不确定，与流程文件面同一裁定：拒绝。"""
    resp = client.put("/api/forms/expense_form", json=_record("other_form"))
    assert resp.status_code == 422


def test_form_put_rejects_bad_shape(client: TestClient) -> None:
    """缺 sheet.draft / 未知字段 / 非法 code：带病文档不落盘。"""
    broken = _record("f1")
    del broken["sheet"]["draft"]["layout"]
    assert client.put("/api/forms/f1", json=broken).status_code == 422

    extra = _record("f1")
    extra["surprise"] = 1
    assert client.put("/api/forms/f1", json=extra).status_code == 422

    assert client.put("/api/forms/Not_Lower", json=_record("Not_Lower")).status_code == 422
    assert client.get("/api/forms/f1").status_code == 404


def test_form_path_traversal_rejected(client: TestClient, workdir: Path) -> None:
    """文件名安全边界与流程文件共用单源：路径穿越 / 隐藏文件一律 400。"""
    # httpx 客户端会把 ..%2F 归一化，传输层测不到带斜杠的文件名——
    # 斜杠拒绝在单源 resolve_json_path 上直接钉死（与 /api/files 同一份实现）
    from examples.web.json_files import resolve_json_path

    with pytest.raises(Exception, match="非法文件名"):
        resolve_json_path(workdir / "forms", "../countersign.json")
    assert client.get("/api/forms/.hidden").status_code == 400


def test_form_delete_then_404(client: TestClient) -> None:
    client.put("/api/forms/expense_form", json=_record("expense_form"))
    assert client.delete("/api/forms/expense_form").status_code == 200
    assert client.get("/api/forms/expense_form").status_code == 404
    assert client.delete("/api/forms/expense_form").status_code == 404


def test_form_broken_file_reported_not_fatal(client: TestClient, workdir: Path) -> None:
    """坏文件如实列出（valid=false + error），列表与其余表单照常可用。"""
    client.put("/api/forms/good_form", json=_record("good_form"))
    (workdir / "forms" / "broken_form.json").write_text("{ not json", encoding="utf-8")
    listing = client.get("/api/forms").json()
    by_code = {item["code"]: item for item in listing["forms"]}
    assert by_code["good_form"]["valid"] is True
    assert by_code["broken_form"]["valid"] is False
    assert by_code["broken_form"]["error"]


def test_form_surface_works_without_definitions_dir(db_client: TestClient) -> None:
    """托管/演示形态：表单落临时目录，CRUD 照常（与 /api/files 的「不注册」不同——
    表单不是流程定义事实源，没有「目录授权」问题）。"""
    solo = {**_record("solo_form"), "flow_code": None}
    assert db_client.put("/api/forms/solo_form", json=solo).status_code == 200
    listing = db_client.get("/api/forms").json()
    assert [item["code"] for item in listing["forms"]] == ["solo_form"]


# ---------- 运行时产物（compiled → /runtime） ----------

_COMPILED = {
    "input": {
        "type": "object",
        "properties": {"amount": {"type": "number", "title": "报销金额"}},
        "required": ["amount"],
    },
    "form_layout": {
        "version": 1,
        "labelPosition": "top",
        "sections": [{"key": "main", "title": "", "keys": ["amount"]}],
        "fields": {"amount": {"widget": "amount", "span": 12}},
    },
    "diagnostics": [],
}


def test_form_runtime_returns_compiled_artifact(client: TestClient) -> None:
    """宿主取运行时表单：记录里的 compiled 原样投影（input + form_layout + 诊断）。"""
    saved = client.put("/api/forms/expense_form", json=_record("expense_form", compiled=_COMPILED))
    assert saved.status_code == 200
    runtime = client.get("/api/forms/expense_form/runtime")
    assert runtime.status_code == 200
    body = runtime.json()
    assert body["code"] == "expense_form"
    assert body["input"] == _COMPILED["input"]
    assert body["form_layout"] == _COMPILED["form_layout"]
    assert body["diagnostics"] == []


def test_form_runtime_absent_without_compiled(client: TestClient) -> None:
    """没保存过（无 compiled）→ 404 并把原因说清楚，不是静默给空表单。"""
    assert client.put("/api/forms/bare_form", json=_record("bare_form")).status_code == 200
    resp = client.get("/api/forms/bare_form/runtime")
    assert resp.status_code == 404
    assert "保存一次" in resp.json()["detail"]
    assert client.get("/api/forms/nope/runtime").status_code == 404


def test_form_compiled_shape_checked(client: TestClient) -> None:
    """compiled 带病（缺 form_layout / diagnostics 非数组）→ 422，不落盘。"""
    broken = {**_COMPILED, "form_layout": "not-an-object"}
    assert client.put("/api/forms/f1", json=_record("f1", compiled=broken)).status_code == 422
    broken2 = {**_COMPILED, "diagnostics": "warning"}
    assert client.put("/api/forms/f1", json=_record("f1", compiled=broken2)).status_code == 422


def test_form_accepts_model_code(client: TestClient) -> None:
    """模型驱动：表单记录可带 model_code（归属业务模型）；带病（非字符串）拒绝。"""
    rec = {**_record("mf1"), "model_code": "expense"}
    assert client.put("/api/forms/mf1", json=rec).status_code == 200
    assert client.get("/api/forms/mf1").json()["model_code"] == "expense"
    bad = {**_record("mf2"), "model_code": 123}
    assert client.put("/api/forms/mf2", json=bad).status_code == 422
