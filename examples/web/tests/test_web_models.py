"""设计器模型面（/api/models）：业务模型（字段定义）CRUD 与安全边界。

模型是表单与流程的共同底座（面向对象/模型驱动）；它不是引擎语义，落
``<definitions_dir>/models/<code>.json``（或库旁 ``.models``，与表单/草稿目录同构）。
守的规则：
- 一个模型一个文件（<code>.json），code 与文件名一致，不支持就地改 code；
- 字段编码在模型内唯一、且必须是合法标识符（同步成流程变量后要能当 CEL 标识符引用）；
- 带病记录不落盘，坏文件在清单里如实报错不炸列表。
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
    app = create_app(db_file=tmp_path / "models.db", definitions_dir=workdir)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_client(tmp_path: Path) -> TestClient:
    app = create_app(db_file=tmp_path / "db.db")
    with TestClient(app) as test_client:
        yield test_client


def _model(code: str, **overrides: object) -> dict:
    record = {
        "code": code,
        "name": "费用报销单",
        "description": "报销业务对象",
        "fields": [
            {"code": "amount", "name": "报销金额", "propertyType": 2},
            {"code": "reason", "name": "报销事由", "propertyType": 0},
        ],
        "flows": ["countersign"],
        "created_at": "2027-01-01T00:00:00",
        "updated_at": "2027-01-01T00:00:00",
    }
    record.update(overrides)
    return record


def test_model_put_get_list_roundtrip(client: TestClient, workdir: Path) -> None:
    """一个模型一个文件：PUT 落 <definitions_dir>/models/<code>.json，GET 原样回读。"""
    assert client.put("/api/models/expense", json=_model("expense")).status_code == 200
    assert (workdir / "models" / "expense.json").is_file()

    detail = client.get("/api/models/expense").json()
    assert detail["name"] == "费用报销单"
    assert [f["code"] for f in detail["fields"]] == ["amount", "reason"]

    listing = client.get("/api/models").json()
    assert listing["dir"].endswith("models")
    by_code = {item["code"]: item for item in listing["models"]}
    assert by_code["expense"]["valid"] is True
    assert by_code["expense"]["field_count"] == 2
    assert by_code["expense"]["flow_count"] == 1


def test_model_dir_is_not_flow_source(client: TestClient, workdir: Path) -> None:
    """models/ 子目录不是流程定义事实源——/api/files 不收它；表单清单也不收。"""
    client.put("/api/models/expense", json=_model("expense"))
    files = client.get("/api/files").json()
    assert [item["file"] for item in files["files"]] == ["countersign.json"]
    assert client.get("/api/forms").json()["forms"] == []


def test_model_put_validation(client: TestClient) -> None:
    """带病模型不落盘：code 不一致 / 空名 / 字段编码重复或非法 / propertyType 非整数 / 未知键。"""
    assert client.put("/api/models/expense", json=_model("other")).status_code == 422
    assert client.put("/api/models/expense", json=_model("expense", name="  ")).status_code == 422
    dup = [
        {"code": "amount", "name": "金额", "propertyType": 2},
        {"code": "amount", "name": "重复", "propertyType": 0},
    ]
    assert client.put("/api/models/expense", json=_model("expense", fields=dup)).status_code == 422
    bad_code = [{"code": "bad-name", "name": "带横杠", "propertyType": 0}]
    assert (
        client.put("/api/models/expense", json=_model("expense", fields=bad_code)).status_code
        == 422
    )
    bad_type = [{"code": "amount", "name": "金额", "propertyType": "number"}]
    assert (
        client.put("/api/models/expense", json=_model("expense", fields=bad_type)).status_code
        == 422
    )
    assert client.put("/api/models/expense", json=_model("expense", surprise=1)).status_code == 422
    assert client.get("/api/models/expense").status_code == 404


def test_model_delete_and_broken_file(client: TestClient, workdir: Path) -> None:
    client.put("/api/models/expense", json=_model("expense"))
    (workdir / "models" / "broken.json").write_text("{ not json", encoding="utf-8")
    by_code = {item["code"]: item for item in client.get("/api/models").json()["models"]}
    assert by_code["expense"]["valid"] is True
    assert by_code["broken"]["valid"] is False and by_code["broken"]["error"]

    assert client.delete("/api/models/expense").status_code == 200
    assert client.get("/api/models/expense").status_code == 404
    assert client.delete("/api/models/expense").status_code == 404


def test_model_path_traversal_rejected(client: TestClient) -> None:
    assert client.get("/api/models/.hidden").status_code == 400


def test_model_surface_works_without_definitions_dir(db_client: TestClient) -> None:
    """托管/演示形态：模型落临时目录，CRUD 照常。"""
    assert db_client.put("/api/models/solo", json=_model("solo", flows=[])).status_code == 200
    listing = db_client.get("/api/models").json()
    assert [item["code"] for item in listing["models"]] == ["solo"]
