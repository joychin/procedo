"""待办中心消费设计器表单：/api/form-model 优先返回绑定流程的运行时编译产物。

守的规则：表单设计器里绑定本流程并保存过的表单（落库旁 .forms/*.json、带 compiled），
待办中心发起页直接渲染它（compiled.input + compiled.form_layout）；没有绑定表单时
保持参考实现自带的硬编码表单（旧契约不动）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "todo_center" / "todo_center.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("todo_center_example_forms", _EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def module(tmp_path: Path):
    loaded = _load_module()
    return loaded, tmp_path


@pytest.fixture
def client(module):
    loaded, work = module
    with TestClient(loaded.create_app(str(work))) as test_client:
        yield loaded, test_client, work


def _compiled_form_layout() -> dict:
    return {
        "input": {
            "type": "object",
            "properties": {
                "amount": {"type": "number", "title": "报销金额"},
                "reason": {"type": "string", "title": "报销事由"},
                "urgent": {"type": "boolean", "title": "加急"},
            },
            "required": ["amount", "reason"],
        },
        "form_layout": {
            "version": 1,
            "labelPosition": "top",
            "sections": [{"key": "main", "title": "", "keys": ["amount", "reason", "urgent"]}],
            "fields": {
                "amount": {"widget": "amount", "span": 12},
                "reason": {"widget": "textarea", "span": 24},
                "urgent": {"widget": "switch", "span": 12},
            },
        },
        "diagnostics": [],
    }


def _write_form(work: Path, code: str, *, flow_code: str, updated_at: str, compiled=None) -> None:
    """往设计器子应用的 forms 目录（<work>/.forms）写一条表单记录。"""
    forms_dir = work / ".forms"
    forms_dir.mkdir(exist_ok=True)
    record = {
        "code": code,
        "name": "报销申请单",
        "flow_code": flow_code,
        "created_at": updated_at,
        "updated_at": updated_at,
        "data_items": [],
        "sheet": {
            "draft": {
                "attributes": {
                    "code": code,
                    "schemaCode": flow_code,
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
    if compiled is not None:
        record["compiled"] = compiled
    (forms_dir / f"{code}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_form_model_falls_back_without_bound_form(client):
    """没有绑定表单：保持参考实现的硬编码表单（旧行为不变）。"""
    loaded, test_client, _work = client
    model = test_client.get("/api/form-model").json()
    assert model["flow_code"] == loaded.FLOW["code"]
    assert model["input"] == loaded.START_FORM_INPUT
    assert model["form_layout"] == loaded.FORM_LAYOUT


def test_form_model_serves_compiled_bound_form(client):
    """绑定本流程的表单有运行时产物 → /api/form-model 直接下发它的 input + form_layout。"""
    loaded, test_client, work = client
    compiled = _compiled_form_layout()
    _write_form(
        work,
        "form_expense",
        flow_code=loaded.FLOW["code"],
        updated_at="2027-01-01T10:00:00",
        compiled=compiled,
    )
    model = test_client.get("/api/form-model").json()
    assert model["flow_code"] == loaded.FLOW["code"]
    assert model["input"] == compiled["input"]
    assert model["form_layout"] == compiled["form_layout"]


def test_form_model_ignores_unbound_and_uncompiled_and_prefers_latest(client):
    """只认 flow_code 匹配且带 compiled 的记录；多张取 updated_at 最新的一张。"""
    loaded, test_client, work = client
    other = _compiled_form_layout()
    other["input"]["properties"] = {"other": {"type": "string", "title": "别的流程字段"}}
    _write_form(
        work, "form_other", flow_code="another_flow", updated_at="2027-01-02", compiled=other
    )
    # 绑定本流程但没编译（没保存过）→ 不参与
    _write_form(work, "form_bare", flow_code=loaded.FLOW["code"], updated_at="2027-01-03")

    older = _compiled_form_layout()
    older["input"]["properties"]["amount"]["title"] = "旧版金额"
    _write_form(
        work, "form_old", flow_code=loaded.FLOW["code"], updated_at="2027-01-01", compiled=older
    )
    newer = _compiled_form_layout()
    newer["input"]["properties"]["amount"]["title"] = "新版金额"
    _write_form(
        work, "form_new", flow_code=loaded.FLOW["code"], updated_at="2027-01-05", compiled=newer
    )

    model = test_client.get("/api/form-model").json()
    assert model["input"]["properties"]["amount"]["title"] == "新版金额"
    assert list(model["input"]["properties"]) == ["amount", "reason", "urgent"]


def test_instance_detail_uses_compiled_form_and_keeps_reject_reason(client):
    """详情页（只读单据）优先用设计器表单产物：input 沿用 compiled 并补宿主业务字段
    reject_reason（驳回理由回显是宿主契约），value 照旧按 amount/reason/reject_reason 回填。"""
    loaded, test_client, work = client
    created = test_client.post("/api/claims?as=u_zhang", json={"amount": 800, "reason": "团建"})
    assert created.status_code == 200, created.text
    iid = created.json()["instance_id"]

    compiled = _compiled_form_layout()
    _write_form(
        work,
        "form_expense",
        flow_code=loaded.FLOW["code"],
        updated_at="2027-01-01T10:00:00",
        compiled=compiled,
    )

    detail = test_client.get(f"/api/instance-detail/{iid}?as=u_zhang").json()
    props = detail["input"]["properties"]
    assert props["amount"]["title"] == "报销金额"
    assert props["reason"]["title"] == "报销事由"
    # 宿主业务字段不要求设计器表单里画这一列——详情页仍能回显驳回理由
    assert props["reject_reason"] == {"type": "string", "title": "上次驳回理由"}
    assert detail["form_layout"] == compiled["form_layout"]
    assert detail["value"]["amount"] == 800
    assert detail["value"]["reason"] == "团建"


def test_instance_detail_falls_back_without_compiled_form(client):
    """没有设计器表单产物：详情页保持硬编码 DETAIL_FORM_INPUT / DETAIL_LAYOUT（旧行为）。"""
    loaded, test_client, _work = client
    created = test_client.post("/api/claims?as=u_zhang", json={"amount": 500, "reason": "办公"})
    iid = created.json()["instance_id"]
    detail = test_client.get(f"/api/instance-detail/{iid}?as=u_zhang").json()
    assert detail["input"] == loaded.DETAIL_FORM_INPUT
    assert detail["form_layout"] == loaded.DETAIL_LAYOUT
