"""共享 UI 基座（static/pui）落位、E 归属与副本一致性守卫。

回归来源：docs/product/ui-system-design.md（2026-12-31 拍板第 3/4 项：主色 B #1456F0、
基座唯一权威源放 scaffold/templates/python-fastapi/static/pui/ 并标 engine（E））。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from procedo.contrib.scaffold.apply import apply_project
from procedo.contrib.scaffold.core import create_project

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = REPO_ROOT / "scaffold" / "templates" / "python-fastapi"
PUI_FILES = ("tokens.css", "components.css", "flow.css", "form.js")


def test_pui_base_files_exist_and_deep_blue_default() -> None:
    base = TEMPLATE_DIR / "static" / "pui"
    for name in PUI_FILES:
        p = base / name
        assert p.is_file() and p.stat().st_size > 500, f"缺少或空文件：{name}"
    tokens = (base / "tokens.css").read_text(encoding="utf-8")
    assert "--pui-brand: #1456F0;" in tokens
    assert ".procedo-ui" in (base / "components.css").read_text(encoding="utf-8")
    assert "window.PUIForm" in (base / "form.js").read_text(
        encoding="utf-8"
    ) or "global.PUIForm" in (base / "form.js").read_text(encoding="utf-8")


def test_todo_center_pui_copy_is_byte_identical() -> None:
    """参考实现副本必须与模板唯一权威源逐字节一致（防两份基座漂移）。"""
    src_dir = TEMPLATE_DIR / "static" / "pui"
    dst_dir = REPO_ROOT / "examples" / "todo_center" / "static" / "pui"
    for name in PUI_FILES:
        assert (dst_dir / name).read_bytes() == (src_dir / name).read_bytes(), (
            f"todo_center/static/pui/{name} 与模板不一致，请从权威源重新同步拷贝"
        )


def test_form_js_syntax_check_with_node() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("未安装 node，跳过 JS 语法检查")
    proc = subprocess.run(
        [node, "--check", str(TEMPLATE_DIR / "static" / "pui" / "form.js")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr


def test_manifest_and_lock_owner_static_pui_is_engine(tmp_path: Path) -> None:
    manifest = json.loads((TEMPLATE_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["owners"]["static/pui"] == "engine"
    proj = tmp_path / "proj"
    lock = create_project(proj, from_dir=REPO_ROOT)
    assert lock["template"]["version"] == str(manifest["version"])
    for name in PUI_FILES:
        rel = f"static/pui/{name}"
        assert (proj / rel).is_file()
        assert lock["files"][rel]["owner"] == "engine"
    assert lock["files"]["app/main.py"]["owner"] == "host"


def test_apply_fast_forwards_static_pui_but_never_touches_host_main(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO_ROOT)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=proj, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    git("add", "-A")
    git("commit", "-qm", "init")

    # 构造上游 sdist 解包目录：改一个 E 文件 + 一个 H 文件，并提升模板版本号
    up_root = tmp_path / "up_src"
    up_tmpl = up_root / "scaffold" / "templates" / "python-fastapi"
    shutil.copytree(TEMPLATE_DIR, up_tmpl)
    (up_tmpl / "static" / "pui" / "tokens.css").write_text(
        (up_tmpl / "static" / "pui" / "tokens.css").read_text(encoding="utf-8")
        + "\n/* upstream v3 */\n",
        encoding="utf-8",
    )
    (up_tmpl / "app" / "main.py").write_text(
        (up_tmpl / "app" / "main.py").read_text(encoding="utf-8") + "\n# upstream main change\n",
        encoding="utf-8",
    )
    mf = json.loads((up_tmpl / "manifest.json").read_text(encoding="utf-8"))
    mf["version"] = "3"
    (up_tmpl / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")

    before_main = (proj / "app" / "main.py").read_bytes()
    res = apply_project(proj, from_dir=up_root)

    assert "static/pui/tokens.css" in res["fast_forwarded"]
    assert "upstream v3" in (proj / "static" / "pui" / "tokens.css").read_text(encoding="utf-8")
    assert (proj / "app" / "main.py").read_bytes() == before_main  # H 归属绝不自动覆盖


def test_generated_app_serves_pui_static_and_form_model(tmp_path: Path) -> None:
    """子进程隔离 import 生成项目的 app 包（避免污染 pytest 进程的模块命名空间）。"""
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO_ROOT)
    script = r"""
import sys
from fastapi.testclient import TestClient
from app.main import create_app

app = create_app(sys.argv[1])
client = TestClient(app)
r_css = client.get("/static/pui/tokens.css")
assert r_css.status_code == 200 and "#1456F0" in r_css.text, r_css.status_code
r_js = client.get("/static/pui/form.js")
assert r_js.status_code == 200, r_js.status_code

m1 = client.get("/api/form-model")
assert m1.status_code == 200 and "amount" in m1.json()["input"]["properties"]
assert m1.json()["form_layout"] is None

bad_body = {"form_layout": {"fields": {"not_in_input": {}}}}
bad = client.put("/api/form-layout?as=u_zhang", json=bad_body)
assert bad.status_code == 422, bad.text

# widget 词表校验（回归 2026-12-31 二轮 review P1：未知 widget 可从存储端逃逸
# 进渲染属性；渲染端另有白名单兜底，端点此处应响亮拒绝）
bad_widget = {"form_layout": {"fields": {"amount": {"widget": "\"><img src=x onerror=1>"}}}}
bw = client.put("/api/form-layout?as=u_zhang", json=bad_widget)
assert bw.status_code == 422, bw.text

ok_body = {"form_layout": {"fields": {"amount": {"widget": "amount"}}}}
ok = client.put("/api/form-layout?as=u_zhang", json=ok_body)
assert ok.status_code == 200, ok.text
assert client.get("/api/form-model").json()["form_layout"]["fields"]["amount"]["widget"] == "amount"
print("GENERATED_APP_OK")
"""
    env = dict(os.environ, PYTHONPATH=str(proj))
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "gen.db")],
        cwd=proj,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0 and "GENERATED_APP_OK" in proc.stdout, proc.stdout + proc.stderr


def test_generated_app_form_model_uses_designer_compiled_form(tmp_path: Path) -> None:
    """模板接设计器表单产物：节点 properties.form 精确取（?node= 任务表单），
    发起表单无节点绑定按 flow_code 取最新；任务节点无绑定不模糊兜底（回退宿主表单）。"""
    proj = tmp_path / "proj"
    create_project(proj, from_dir=REPO_ROOT)

    def compiled(title: str) -> dict:
        return {
            "input": {
                "type": "object",
                "properties": {"amount": {"type": "number", "title": title}},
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

    def record(code: str, title: str, updated_at: str) -> dict:
        return {
            "code": code,
            "name": title,
            "flow_code": "expense_claim",
            "created_at": updated_at,
            "updated_at": updated_at,
            "data_items": [],
            "compiled": compiled(title),
            "sheet": {
                "draft": {
                    "attributes": {
                        "code": code,
                        "schemaCode": "expense_claim",
                        "name": title,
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

    forms_dir = proj / "flows" / "forms"
    forms_dir.mkdir(parents=True)
    (forms_dir / "form_start.json").write_text(
        json.dumps(record("form_start", "发起表单金额", "2027-01-01T10:00:00"), ensure_ascii=False),
        encoding="utf-8",
    )
    (forms_dir / "form_task.json").write_text(
        json.dumps(record("form_task", "任务表单金额", "2027-01-01T11:00:00"), ensure_ascii=False),
        encoding="utf-8",
    )

    flow_path = proj / "flows" / "expense_claim.json"
    flow = json.loads(flow_path.read_text(encoding="utf-8"))
    for node in flow["nodes"]:
        if node["code"] == "start":
            node.setdefault("properties", {})["form"] = "form_start"
        elif node["code"] == "manager":
            node.setdefault("properties", {})["form"] = "form_task"
    flow_path.write_text(json.dumps(flow, ensure_ascii=False), encoding="utf-8")

    script = r"""
import sys
from fastapi.testclient import TestClient
from app.main import create_app

app = create_app(sys.argv[1])
client = TestClient(app)
start_model = client.get("/api/form-model").json()
assert start_model["input"]["properties"]["amount"]["title"] == "发起表单金额", start_model
assert start_model["form_layout"]["fields"]["amount"]["widget"] == "amount"
task_model = client.get("/api/form-model?node=manager").json()
assert task_model["input"]["properties"]["amount"]["title"] == "任务表单金额", task_model
# 任务节点没绑表单（branch）→ 回退宿主表单（含宿主业务字段 reason），不模糊兜底
branch_model = client.get("/api/form-model?node=route").json()
assert "reason" in branch_model["input"]["properties"], branch_model
print("DESIGNER_FORM_MODEL_OK")
"""
    env = dict(os.environ, PYTHONPATH=str(proj))
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "gen.db")],
        cwd=proj,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0 and "DESIGNER_FORM_MODEL_OK" in proc.stdout, (
        proc.stdout + proc.stderr
    )
