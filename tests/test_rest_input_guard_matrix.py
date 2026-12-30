"""REST 写端点的输入形状守卫矩阵（2026-12-28 修复后复查 S1–S10）。

上一轮「全端点输入形状守卫」只覆盖了部分端点：signal 的 payload/message_id、
complete 的 idempotency_key、jobs 的 output/数值字段仍是裸 500，transfer 的
to_user、comment/reason/worker_id 等则被 str() 强转后静默收下（to_user 传对象
会落库成 "{'dept': 'x'}" 这样的假办理人）。本文件用一张表把「每个写端点的
每个请求体字段 × 一个坏形状」钉死，并加一条 AST 完整性守卫——路由文件里新
出现、却没进矩阵的字段直接红，让「全端点」成为被验证的说法。
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from procedo.api import FlowBuilder, ProcessVariable
from procedo.contrib.rest.app import create_app
from procedo.definitions.definition import dump_definition

ROUTES_DIR = Path(__file__).resolve().parents[1] / "procedo" / "contrib" / "rest"
ROUTE_FILES = sorted(ROUTES_DIR.glob("routes_*.py"))

# 故意「扁平合并」的字段：PATCH variables 允许把变量直接放在 body 顶层，
# 所以 body.updates 非对象不是错误形状（语义见 routes_instances.update_variables）
_FLAT_MERGE_FIELDS = {"body.updates"}


@dataclass(frozen=True)
class Case:
    file: str
    method: str
    path: str  # 支持 {wid}/{pid}/{tid}/{job} 占位
    field: str  # body.x / filter.x / page.x（与 AST 扫描命名一致）
    value: Any = None
    raw: str = ""  # 非空＝原样发送该 JSON 文本（表达 1e400 这类 JSON 字面量）
    body: dict[str, Any] = field(default_factory=dict)


def _c(file: str, method: str, path: str, field_name: str, value: Any, **body: Any) -> Case:
    return Case(file, method, path, field_name, value=value, body=body)


# —— 矩阵（每个字段至少一条）——
CASES: list[Case] = [
    # routes_instances.py
    _c("routes_instances.py", "POST", "/v2/instances", "body.code", {"a": 1}, code="task_flow"),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances",
        "body.start_user",
        {"a": 1},
        code="task_flow",
        start_user="u1",
    ),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances",
        "body.business_key",
        {"a": 1},
        code="task_flow",
    ),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances",
        "body.idempotency_key",
        {"a": 1},
        code="task_flow",
        idempotency_key="k1",
    ),
    _c("routes_instances.py", "POST", "/v2/instances", "body.major", "1", code="task_flow"),
    _c("routes_instances.py", "POST", "/v2/instances", "body.revision", "1", code="task_flow"),
    _c("routes_instances.py", "POST", "/v2/instances", "body.reuse", 123, code="task_flow"),
    _c("routes_instances.py", "POST", "/v2/instances", "body.sync", "yes", code="task_flow"),
    _c("routes_instances.py", "POST", "/v2/instances", "body.variables", [1], code="task_flow"),
    _c("routes_instances.py", "POST", "/v2/instances", "body.actor", {"a": 1}, code="task_flow"),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances/{pid}/signal",
        "body.name",
        {"a": 1},
        name="m",
    ),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances/{pid}/signal",
        "body.correlation_key",
        {"a": 1},
        name="m",
    ),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances/{pid}/signal",
        "body.payload",
        [1, 2],
        name="m",
    ),
    _c(
        "routes_instances.py",
        "POST",
        "/v2/instances/{pid}/signal",
        "body.message_id",
        {"a": 1},
        name="m",
    ),
    _c("routes_instances.py", "POST", "/v2/instances/{pid}/pause", "body.reason", {"a": 1}),
    _c("routes_instances.py", "POST", "/v2/instances/{pid}/pause", "body.actor", {"a": 1}),
    _c(
        "routes_instances.py",
        "PATCH",
        "/v2/instances/{pid}/variables",
        "body.reason",
        {"a": 1},
        updates={"x": 1},
    ),
    # routes_tasks.py
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/claim", "body.actor", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/claim", "body.user", {"a": 1}),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/complete",
        "body.idempotency_key",
        {"a": 1},
        comment="ok",
    ),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/complete",
        "body.comment",
        {"a": 1},
        comment="ok",
    ),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/complete",
        "body.variables",
        [1],
        comment="ok",
    ),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/complete",
        "body.actor",
        {"a": 1},
        comment="ok",
    ),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/reject", "body.comment", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/reject", "body.target", {"node": "a"}),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/transfer", "body.to_user", {"dept": "x"}),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/transfer",
        "body.comment",
        {"a": 1},
        to_user="u2",
    ),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/assist", "body.users", "u2"),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/assist", "body.comment", {"a": 1}, users=["u2"]),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/consult", "body.users", [1]),
    _c(
        "routes_tasks.py", "POST", "/v2/tasks/{tid}/consult", "body.comment", {"a": 1}, users=["u2"]
    ),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/add_countersigner", "body.users", [{"a": 1}]),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/add_countersigner",
        "body.comment",
        {"a": 1},
        users=["u2"],
    ),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/complete_assist", "body.comment", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/complete_consult", "body.opinion", 123),
    _c(
        "routes_tasks.py",
        "POST",
        "/v2/tasks/{tid}/complete_consult",
        "body.comment",
        {"a": 1},
        opinion="agree",
    ),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/anticipate", "body.outcome", 123),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/withdraw", "body.comment", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/{tid}/withdraw", "body.actor", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.instance_id", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.state", 123),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.flow_code", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.priority", "high"),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.priority", 101),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.due_before", "not-a-date"),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.due_before", 123),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "page.limit", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/history/search", "filter.assignee", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/history/search", "page.after", "zzz"),
    _c("routes_tasks.py", "POST", "/v2/tasks/history/search", "page.before", "x"),
    # routes_system.py
    _c("routes_system.py", "POST", "/v2/messages/publish", "body.name", {"a": 1}),
    _c("routes_system.py", "POST", "/v2/messages/publish", "body.message_id", {"a": 1}, name="m"),
    _c("routes_system.py", "POST", "/v2/messages/publish", "body.payload", [1], name="m"),
    _c("routes_system.py", "POST", "/v2/messages/publish", "body.ttl_seconds", "60", name="m"),
    _c(
        "routes_system.py",
        "POST",
        "/v2/messages/publish",
        "body.correlation_key",
        {"a": 1},
        name="m",
    ),
    _c("routes_system.py", "POST", "/v2/messages/search", "filter.kind", 123),
    _c("routes_system.py", "POST", "/v2/messages/search", "filter.state", 5),
    _c("routes_system.py", "POST", "/v2/messages/search", "filter.name", {"a": 1}),
    _c("routes_system.py", "POST", "/v2/messages/search", "filter.correlation_key", {"a": 1}),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.job_types",
        "timer",
        job_types=["t"],
        worker_id="w",
    ),
    _c("routes_system.py", "POST", "/v2/jobs/activate", "body.job_types", [1], worker_id="w"),
    _c(
        "routes_system.py", "POST", "/v2/jobs/activate", "body.worker_id", {"a": 1}, job_types=["t"]
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.request_timeout",
        "abc",
        job_types=["t"],
        worker_id="w",
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.max",
        "10",
        job_types=["t"],
        worker_id="w",
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.max",
        2.9,
        job_types=["t"],
        worker_id="w",
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.visibility_timeout_seconds",
        "300",
        job_types=["t"],
        worker_id="w",
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/complete",
        "body.worker_id",
        {"a": 1},
        worker_id="w",
    ),
    _c("routes_system.py", "POST", "/v2/jobs/{job}/complete", "body.output", [1, 2], worker_id="w"),
    _c("routes_system.py", "POST", "/v2/jobs/{job}/complete", "body.output", "text", worker_id="w"),
    _c(
        "routes_system.py", "POST", "/v2/jobs/{job}/fail", "body.worker_id", {"a": 1}, worker_id="w"
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.retries",
        "3",
        worker_id="w",
        retries=0,
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.retries",
        2.9,
        worker_id="w",
        retries=0,
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.backoff_seconds",
        "inf",
        worker_id="w",
        retries=0,
    ),
    _c(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.error",
        {"a": 1},
        worker_id="w",
        retries=0,
    ),
    _c("routes_system.py", "POST", "/v2/jobs/search", "filter.state", 123),
    _c("routes_system.py", "POST", "/v2/incidents/search", "filter.instance_id", {"a": 1}),
    _c("routes_system.py", "POST", "/v2/incidents/nope/resolve", "body.action", 123),
    _c(
        "routes_system.py",
        "POST",
        "/v2/incidents/nope/resolve",
        "body.actor",
        {"a": 1},
        action="resume",
    ),
    _c("routes_system.py", "POST", "/v2/events/search", "filter.instance_id", {"a": 1}),
    # routes_definitions.py
    _c("routes_definitions.py", "POST", "/v2/definitions/search", "filter.code_prefix", [1]),
    _c("routes_definitions.py", "POST", "/v2/definitions/search", "filter.status", 3),
    _c("routes_definitions.py", "POST", "/v2/definitions/search", "filter.latest_only", "true"),
    _c("routes_definitions.py", "POST", "/v2/definitions/validate", "body.spec", [1]),
    _c("routes_definitions.py", "POST", "/v2/definitions/deploy", "body.spec", [1]),
    _c(
        "routes_definitions.py", "POST", "/v2/definitions/deploy", "body.target_major", "1", spec={}
    ),
    _c("routes_definitions.py", "POST", "/v2/definitions/deploy", "body.actor", {"a": 1}, spec={}),
    _c(
        "routes_definitions.py", "POST", "/v2/definitions/task_flow/retire", "body.reason", {"a": 1}
    ),
    _c(
        "routes_definitions.py",
        "POST",
        "/v2/definitions/task_flow/retire",
        "body.actor",
        {"a": 1},
        reason="r",
    ),
    # filter/page 容器自身的形状（dict_of / page_request 已守，矩阵钉住）
    _c("routes_instances.py", "POST", "/v2/instances/search", "body.filter", "abc"),
    _c("routes_instances.py", "POST", "/v2/instances/search", "body.page", "abc"),
    _c("routes_instances.py", "POST", "/v2/instances/search", "filter.definition_code", {"a": 1}),
    _c("routes_instances.py", "POST", "/v2/instances/search", "filter.include_simulated", "true"),
    _c("routes_instances.py", "POST", "/v2/instances/search", "filter.state", 123),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "body.filter", "abc"),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "body.page", "abc"),
    _c("routes_tasks.py", "POST", "/v2/tasks/search", "filter.candidate", {"a": 1}),
    _c("routes_tasks.py", "POST", "/v2/tasks/history/search", "body.filter", "abc"),
    _c("routes_tasks.py", "POST", "/v2/tasks/history/search", "body.page", "abc"),
    _c("routes_system.py", "POST", "/v2/messages/search", "body.filter", "abc"),
    _c("routes_system.py", "POST", "/v2/messages/search", "body.page", "abc"),
    _c("routes_system.py", "POST", "/v2/jobs/search", "body.filter", "abc"),
    _c("routes_system.py", "POST", "/v2/jobs/search", "body.page", "abc"),
    _c("routes_system.py", "POST", "/v2/jobs/search", "filter.job_type", {"a": 1}),
    _c("routes_system.py", "POST", "/v2/incidents/search", "body.filter", "abc"),
    _c("routes_system.py", "POST", "/v2/incidents/search", "body.page", "abc"),
    _c("routes_system.py", "POST", "/v2/events/search", "body.filter", "abc"),
    _c("routes_system.py", "POST", "/v2/events/search", "body.page", "abc"),
    _c("routes_definitions.py", "POST", "/v2/definitions/search", "body.filter", "abc"),
    _c("routes_definitions.py", "POST", "/v2/definitions/search", "body.page", "abc"),
    _c(
        "routes_definitions.py",
        "POST",
        "/v2/definitions/deploy",
        "body.force_major_reason",
        {"a": 1},
        spec={},
    ),
    _c(
        "routes_definitions.py",
        "POST",
        "/v2/definitions/deploy",
        "body.allow_minor_reason",
        {"a": 1},
        spec={},
    ),
    # 非序列化 JSON 字面量（1e400 → inf）：jobs 的数值字段裸 500 的两个真源
    Case(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.max",
        raw=('{"job_types": ["t"], "worker_id": "w", "max": 1e400}'),
    ),
    Case(
        "routes_system.py",
        "POST",
        "/v2/jobs/activate",
        "body.visibility_timeout_seconds",
        raw='{"job_types": ["t"], "worker_id": "w", "visibility_timeout_seconds": 1e400}',
    ),
    Case(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.retries",
        raw='{"worker_id": "w", "retries": 1e400, "backoff_seconds": 1}',
    ),
    Case(
        "routes_system.py",
        "POST",
        "/v2/jobs/{job}/fail",
        "body.backoff_seconds",
        raw='{"worker_id": "w", "retries": 1, "backoff_seconds": 1e400}',
    ),
]


def _world(tmp_path: Path) -> dict[str, Any]:
    app: FastAPI = create_app(db_file=tmp_path / "guard.db")
    client = TestClient(app, raise_server_exceptions=False)
    client.__enter__()
    engine = app.state.engine
    wait_spec = dump_definition(
        FlowBuilder("wait_flow")
        .start()
        .wait("w", message={"name": "m"})
        .end()
        .connect("start", "w")
        .connect("w", "end")
        .build()
    )
    task_spec = dump_definition(
        FlowBuilder("task_flow")
        .start()
        .user_task("a", assignee="'u1'", reject_target="start")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build(variables=[ProcessVariable(name="reject_reason", type="string")])
    )
    assert client.post("/v2/definitions/deploy", json={"spec": wait_spec}).status_code == 200
    assert client.post("/v2/definitions/deploy", json={"spec": task_spec}).status_code == 200
    wid = client.post("/v2/instances", json={"code": "wait_flow", "start_user": "u1"}).json()[
        "instance_id"
    ]
    pid = client.post("/v2/instances", json={"code": "task_flow", "start_user": "u1"}).json()[
        "instance_id"
    ]
    tid = client.post("/v2/tasks/search", json={"filter": {"instance_id": pid}}).json()["items"][0][
        "id"
    ]
    job = engine.worker_jobs.create_worker_job(job_type="t", instance_id=pid)
    engine.worker_jobs.activate_jobs(
        worker_id="w", job_types=["t"], max=5, visibility_timeout_seconds=300
    )
    return {"client": client, "engine": engine, "wid": wid, "pid": pid, "tid": tid, "job": job}


@pytest.mark.parametrize("case", CASES, ids=[f"{c.file}:{c.path}:{c.field}" for c in CASES])
def test_bad_input_shape_is_422(case: Case, tmp_path: Path) -> None:
    world = _world(tmp_path)
    try:
        path = case.path.format(**{k: world[k] for k in ("wid", "pid", "tid", "job")})
        headers = {"X-Procedo-Actor": "u1", "content-type": "application/json"}
        if case.raw:
            response = world["client"].request(case.method, path, content=case.raw, headers=headers)
        else:
            body = dict(case.body)
            head, _, key = case.field.partition(".")
            target = body if head == "body" else body.setdefault(head, {})
            target[key] = case.value
            response = world["client"].request(case.method, path, json=body, headers=headers)
        assert response.status_code == 422, (
            f"{case.method} {case.path} {case.field}={case.value!r} → "
            f"{response.status_code} {response.text[:200]}"
        )
    finally:
        world["client"].__exit__(None, None, None)


def _body_fields(path: Path) -> set[str]:
    """路由文件里读到的请求体字段（与矩阵的 field 命名同形）。"""
    found: set[str] = set()
    prefixes = {"body": "body", "flt": "filter", "page": "page"}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in prefixes
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            found.add(f"{prefixes[node.func.value.id]}.{node.args[0].value}")
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id in prefixes
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            found.add(f"{prefixes[node.value.id]}.{node.slice.value}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_int_field"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
        ):
            found.add(f"body.{node.args[1].value}")
    return found


def test_every_request_body_field_is_in_the_matrix() -> None:
    """完整性：路由文件里的每个请求体字段都必须有矩阵条目（新增字段即红）。"""
    covered: dict[str, set[str]] = {}
    for case in CASES:
        covered.setdefault(case.file, set()).add(case.field)
    missing: dict[str, set[str]] = {}
    for path in ROUTE_FILES:
        fields = _body_fields(path) - _FLAT_MERGE_FIELDS
        gap = fields - covered.get(path.name, set())
        if gap:
            missing[path.name] = gap
    assert not missing, f"这些请求体字段没有进守卫矩阵：{missing}"
