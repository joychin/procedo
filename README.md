<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-lockup-white.svg">
  <img src="docs/assets/logo-lockup.svg" alt="procedo logo" width="300">
</picture>

**English** · [简体中文](README.zh-CN.md)

# procedo

</div>

procedo is a workflow engine for Python. You define a process as a JSON graph with CEL
conditions; the engine creates to-do tasks, routes instances, counts countersign votes,
handles rejections and timeouts, and records why each decision was made. It runs inside
your Python process, or standalone over REST `/v2` and MCP (21 MCP tools).

It is aimed at approval-style workflows — expense, procurement, leave, change requests —
and is designed to be straightforward for both a developer and a coding agent to read
and generate. The repository also ships a [Skill](skills/approval-workflow/SKILL.md)
for coding agents (see [Using procedo with a coding agent](#using-procedo-with-a-coding-agent)).

[Manual](docs/manual/README.md) · [API reference](docs/API.md) · [Integration guide](docs/integration.md) · [Changelog](CHANGELOG.md)

Python 3.11+ · SQLite / PostgreSQL · MIT License

## Screenshots

**Process designer** — React Flow canvas with a registry-driven palette, schema-generated property
panel, and live server-side validation. The flow shown is `04_expense_claim.json` (amount routing +
countersign + reject rewind):

<img src="docs/assets/screenshots/designer-canvas.png" alt="Process designer canvas" width="100%">

Route preview / full simulation on the draft before publishing, and scenario regression that runs
the same script file as `procedo scenario run` in CI:

<img src="docs/assets/screenshots/designer-simulate.png" alt="Designer simulation results" width="380"> <img src="docs/assets/screenshots/designer-scenario.png" alt="Designer scenario regression" width="560">

**To-do center** — the reference approval app (`examples/todo_center/`, also the default scaffold
template): to-do list rendered from server-computed actions, steps timeline, and audit evidence
taken from the engine:

<img src="docs/assets/screenshots/todo-center.png" alt="To-do center" width="100%">

<img src="docs/assets/screenshots/todo-center-detail.png" alt="Claim detail with engine evidence" width="100%">

<img src="docs/assets/screenshots/todo-center-mobile.png" alt="Mobile to-do center" width="300">

## Quick start

### Install

```bash
pip install procedo                  # or: uv add procedo  (engine core + CLI, 7 core deps)
pip install "procedo[jobs]"          # optional: APScheduler background job polling
pip install "procedo[migrations]"    # optional: Alembic for production schema upgrades
pip install "procedo[conformance]"   # optional: host contract test suite (incl. fastapi)
pip install "procedo[callers]"       # optional: httpx for the bundled http_request handler example
```

The PyPI wheel contains the engine core, the `procedo` CLI, hostkit helpers, the conformance
suite, and the 21-tool MCP tool contract (`procedo.contrib.mcp`, transport-agnostic). It does
**not** require FastAPI, uvicorn, the MCP SDK, APScheduler, or Alembic. The REST `/v2` service,
designer backend, MCP stdio server, org directory DB store, and reference to-do app are
**reference example projects** shipped in the source tree and sdist (get them with
`procedo assets fetch --dest ./procedo-src`) so you can copy and adapt them to your own web
framework and auth.

### Embedded Python

This runs in-memory right after `pip install`, with no other setup:

```python
from procedo.api import ProcessEngine, create_registry, load_definition

# A process definition is plain JSON. Note that string values in CEL use quotes.
definition = load_definition(
    {
        "code": "expense_claim",
        "variables": [{"name": "amount", "type": "number", "label": "Amount"}],
        "nodes": [
            {"code": "start", "name": "Start", "kind": "start"},
            {"code": "manager", "name": "Manager approval", "kind": "user_task", "assignee": "'u_manager'"},
            {"code": "route", "name": "Amount split", "kind": "branch", "route_mode": "first_match"},
            {"code": "finance", "name": "Finance review", "kind": "user_task", "assignee": "'u_finance'"},
            {"code": "end", "name": "End", "kind": "end"},
        ],
        "flows": [
            {"source": "start", "target": "manager"},
            {"source": "manager", "target": "route"},
            {"source": "route", "target": "finance", "condition": "amount > 5000"},
            {"source": "route", "target": "end", "is_default": True},
            {"source": "finance", "target": "end"},
        ],
    },
    create_registry(),
)

engine = ProcessEngine()  # in-memory SQLite; pass EngineConfig(db_file=...) to persist
engine.repository.deploy(definition)  # validate + publish in one step

instance_id = engine.runtime.start_process(
    "expense_claim", start_user="u_zhang", variables={"amount": 8000}
)

# Every task carries available_actions; every action requires an actor.
while tasks := engine.task.list_tasks(instance_id=instance_id):
    for task in tasks:
        if "complete" in task.available_actions:
            engine.task.complete(task.id, actor=task.assignee, comment="Approved")

print(engine.runtime.get_instance(instance_id).state)  # completed
engine.close()
```

Amounts above 5000 route to finance; others go straight to the end. To run a flow with
no human steps in a single call, or persist to a SQLite file or PostgreSQL, see the
[getting-started chapter](docs/manual/01-getting-started.md) and
[deployment chapter](docs/manual/11-deploy.md).

### Standalone service

Deploy a definition into a database, then point the HTTP service at the same database:

```bash
# REST /v2 is a reference example (examples/rest/), not part of the wheel.
# Install fastapi + uvicorn outside this repo's dev env; built-in polling also needs "procedo[jobs]"
# (without it REST degrades to HTTP-only with a warning; run `procedo tick` or set PROCEDO_JOBS=off):
#   pip install fastapi "uvicorn[standard]"
# Run from a source checkout or unpacked sdist root (e.g. after `procedo assets fetch`):
procedo deploy examples/01_simple_approval.json --db /tmp/procedo.db
PROCEDO_DB=/tmp/procedo.db uv run uvicorn examples.rest.app:app --port 8900
```

From another terminal:

```bash
curl -X POST http://localhost:8900/v2/instances \
  -H "Content-Type: application/json" -H "X-Procedo-Actor: u_zhang" \
  -d '{"code": "simple_approval", "start_user": "u_zhang", "variables": {"amount": 500}}'
```

You can also deploy over HTTP with `POST /v2/definitions/deploy` and body `{"spec": <definition JSON>}`,
or mount `/v2` into an existing FastAPI app:

```python
from fastapi import FastAPI
from procedo.api import EngineConfig, ProcessEngine
from examples.rest import register_rest_routes  # copy examples/rest/ into your app to customize

app = FastAPI()
engine = ProcessEngine(EngineConfig(db_file="procedo.db"))
register_rest_routes(app, engine)
```

Passing `"sync": true` in the start body runs a human-free flow in one request (`200`
with the result envelope, or `202` if the instance is still running). Results are read
via `GET /v2/instances/{id}/result`.

## Process definitions

A definition has `nodes` and `flows`, plus optional `variables` (process field declarations), `input` (input parameter validation schema), and `response` (return value mapping evaluated at the end node). There is **no top-level `invocation` field** (removed in API 3.0). Below is a shortened version of [examples/04_expense_claim.json](examples/04_expense_claim.json) with amount routing and a two-person countersign:

```jsonc
{
  "code": "expense_claim",
  "variables": [
    { "name": "amount", "type": "number", "label": "Amount" },
    { "name": "reason", "type": "string", "label": "Purpose" }
  ],
  "nodes": [
    { "code": "start",   "name": "Start",            "kind": "start" },
    { "code": "submit",  "name": "Fill in claim",    "kind": "user_task", "assignee": "initiator" },
    { "code": "manager", "name": "Manager approval", "kind": "user_task",
      "assignee": "'u_manager'", "reject_target": "submit" },
    { "code": "route",   "name": "Amount split",     "kind": "branch", "route_mode": "first_match" },
    { "code": "finance", "name": "Finance review",   "kind": "user_task",
      "assignee": "'u_finance'", "reject_target": "submit" },
    { "code": "cfo",     "name": "VP countersign",   "kind": "user_task",
      "assignees": ["'u_alice'", "'u_bob'"],
      "multi_instance": { "mode": "parallel",
                          "approve_exit": "task.approve_count * 100 > task.item_count * 50" },
      "reject_target": "manager" },
    { "code": "notify",  "name": "Notify result",    "kind": "cc_task", "recipients": ["initiator"] },
    { "code": "end",     "name": "End",              "kind": "end" }
  ],
  "flows": [
    { "source": "start",   "target": "submit" },
    { "source": "submit",  "target": "manager" },
    { "source": "manager", "target": "route" },
    { "source": "route",   "target": "finance", "condition": "amount > 5000" },
    { "source": "route",   "target": "notify",  "is_default": true },
    { "source": "finance", "target": "cfo" },
    { "source": "cfo",     "target": "notify" },
    { "source": "notify",  "target": "end" }
  ]
}
```

A few syntax notes:

- Assignee and assignees fields hold CEL expressions, so literal user IDs are quoted
  (`'u_manager'`) while `initiator` is an engine-injected string variable holding the starter's user id.
- CEL is the only expression language, used the same way for conditions, assignees,
  countersign exit rules, timeout reassignment, and variable mappings. `initiator`,
  `now`, and `instance.*` are available in all 13 expression positions; `prev_task` and `node("code")`
  each work in 7 allowed positions (see the [expression manual](docs/manual/05-expression.md) for the exact lists).
- `reject_target` picks the node a rejection rewinds to (falling back to the token's previous source node when unset).
  When a rejection reaches the disapproval exit, all other unfinished tokens in the same instance (including parallel sibling branches) are cancelled, and new tasks are recreated at the target using the latest round's approvers as the starting roster — history rows are never rewritten.
- Branching uses three concepts rather than BPMN gateways: a `branch` node with `first_match`
  or `all_match`, parallel outgoing flows without conditions, and `advance_policy: any | all`
  on nodes with multiple incoming flows.

Full field reference: [definition manual](docs/manual/03-definition.md). From a source
checkout, `procedo graph examples/04_expense_claim.json` prints a Mermaid diagram.

## Built-in nodes

| kind | What it does | Notes |
|---|---|---|
| `start` | Entry point | Can also start on an incoming message (`start_on_message`) |
| `end` | Terminal node | Closes the instance and evaluates the optional `response` mapping (defaults to a `success` result when omitted) |
| `user_task` | Human approval | Claiming, countersign, timeouts, candidate pools; see next section |
| `service_task` | External call | Runs a Python handler registered by the host; supports optional in-place `retry` and `on_error` |
| `branch` | Conditional split | `route_mode`: `first_match` or `all_match` (multiple `is_default` outgoing edges on a non-branch node all activate when reached; put branching logic on `branch` nodes) |
| `cc_task` | Notification | Creates read-only CC items; never counts as an approval vote |
| `call_activity` | Sub-process | Controlled by two explicit flags: `wait_for_completion` and `independent` (see below) |
| `wait` | Wait state | Waits for a message, a duration, or whichever comes first |
| `assign` | Variable write | Sets variables from name-to-CEL-expression pairs on entry |

`call_activity` replaces the removed legacy `is_synchronous` / top-level `invocation` settings with two flags:

- `wait_for_completion` (default `true`): `true` waits for child instances to finish before advancing; `false` starts the child and moves on immediately.
- `independent` (default `false`): `false` ties the child lifecycle to the parent (termination/withdrawal/cancellation cascades); `true` lets the child keep running on its own.
- **Only illegal combination**: `wait_for_completion: false` with `independent: false` — rejected with an error at deploy time (it would spawn detached background branches nobody manages).

Multi-instance nodes (`multi_instance`) support parallel and sequential modes. Multi-instance `call_activity` can fan out by user roster or data `items`, collect child results by index (`collect`), and stop early via a CEL `completion` formula using `child_total` / `child_completed` / `child_failed` (`child_completed` counts children in state `completed`; `child_failed` counts `terminated`/`cancelled`/`failed` — children cancelled during early completion land in `cancelled`).
`service_task` and `call_activity` support `on_error` (`fail` / `continue` / error edge): errors caught by a declared `on_error` are recorded as `node_error_handled` events without suspending the instance or opening an incident; unhandled technical errors roll back the command and suspend the instance with an incident.

## Task actions, timeouts, and audit

Task actions are computed on the server from state, task type, and claim state, and
returned with each task as `available_actions`. AI callers and front ends can act on
that list instead of reimplementing state rules.

- **Assignment and claiming**: direct users, CEL-computed users, or candidate pools
  (`role:` / `org:` references resolved against the org directory). `list_tasks` supports
  filtering for tasks a user is eligible to claim. A non-multi-instance task resolving to multiple assignees is rejected (suspended with an incident) rather than silently fanning out.
- **Reject, transfer, assist, consult**: once the disapproval exit is reached, rejection rewinds to the target node and cancels all other unfinished tokens in the instance. A transferred task's vote is cast by the transferee. Assistants help without voting. A consult blocks actions on the main task (without adding a new task state) until consulted parties reply, after which the original assignee decides.
- **Add-countersigner and withdraw**: added countersigners get their own vote. An approver can withdraw their own completed vote; history is appended with an `outcome="withdrawn"` operation row (original rows are never deleted), downstream tokens are cancelled and rebuilt by strategy when reached, and external side effects are compensated by the host via outbox events (`on_withdraw` hook failures do not block withdrawal).
- **Countersign exit**: a CEL boolean over `task.approve_count`, `task.disapprove_count` (**not** `reject_count`), and `task.item_count`. When `multi_instance` is configured without formulas, both sides default to unanimous (`approve_count >= item_count` / `disapprove_count >= item_count`); without `multi_instance`, a single reject (`disapprove_count >= 1`) triggers rejection. Parallel and sequential modes are both supported.
- **Timeouts**: each task can declare multiple `deadlines` (in natural minutes) with actions `notify`, `reassign`, `escalate`, `auto_approve`, or `auto_reject`, plus instance-level time limits. Scheduler Jobs are claimed atomically via CAS (conditional UPDATE) so concurrent scheduler replicas do not execute the same scheduled tick twice; timers paused with the instance shift `due_at` on resume.
- **Audit**: all 48 domain events are written to a transactional outbox table (filtered by `history_level`), pulled in `(occurred_at, id)` order as undelivered rows (at-least-once delivery — deduplicate durably on the business side, see the [observability chapter](docs/manual/09-observe.md)). Separately, `wf_route_decision` records every conditional flow's result and the selected route with a fact snapshot, and `wf_variable_history` records every variable change with actor, source, and before/after values. All are queryable via `engine.history` and REST endpoints.

## Versions and simulation

`deploy` publishes immediately. The engine compares the new definition with the published
one and returns a major/revision verdict with a list of breaking rules (input contract
tightened, nodes removed or retyped, topology changed). Identical re-deploys are idempotent,
published versions are immutable, and running instances stay pinned to the version they
started on. `retire` stops new starts while letting running cases finish; `procedo drift`
compares definitions in git against the database for CI.

Before publishing, you can test a definition without touching real business runs:

- **Simulation** (`engine.runtime.simulate(code, spec=draft_definition_dict, controls=...)` — `code` is still required as the process code; `spec` takes a definition `dict` and, when given, skips the database and simulates that draft directly):
  evaluates conditions for real on the initial variables, runs human tasks through real task-action semantics per `decisions` (or an auto-approve robot when omitted), stubs `service_task` with `stubs` (never calling the real handler), resolves `waits` per assumptions, and steps a virtual `clock`.
  Side-effect boundary: simulation writes real database rows flagged `simulated=True` on the instance — default business queries like `list_tasks`, paged to-dos, and history lists exclude them. Simulation **emits no outbox events, creates no scheduler Jobs, and opens no real incidents**, and those simulated rows are **not auto-deleted** after the report is built (they remain queryable by `instance_id` for evidence). To only evaluate route conditions statically without creating any rows, use `simulate_route` (MCP `dry_run`); `anticipate_task` previews one countersign vote.
- **Scenario regression** JSON scripts use three kinds of entries in `steps`: a task step `{"node": "...", "action": "complete", "by": "..."}`, a wait step `{"wait": "wait_node_code", "result": "matched", "payload": {...}}`, and a clock step `{"clock": {"advance_minutes": 2880}}` (or `advance_to_next_event`). Scenarios run on `simulated=True` instances; top-level `controls.decisions` and `controls.clock` are rejected (put them in `steps`). The same script runs in pytest, `procedo scenario run`, and the designer.

## MCP and CLI

The MCP tool contract for 21 MCP tools lives in the wheel (`procedo.contrib.mcp`, no `mcp` SDK
dependency); the stdio server shell is a reference script `examples/mcp/server.py` (ships in
source/sdist, needs `pip install "mcp>=1.10.1,<2"`). From a source checkout or unpacked sdist root
(the standalone process reads `PROCEDO_DB` / `PROCEDO_ORG`):

```bash
uv run python -m examples.mcp.server   # or: python -m examples.mcp.server with mcp installed
```

Tools share the same kernel and task actions as the Python API, and each call records
`actor` for attribution:

<details>
<summary>All 21 MCP tools</summary>

- Definitions: `deploy`, `validate_spec`, `definition_drift`, `list_definitions`
- Instances: `start_instance`, `query_instance`, `pause_instance`, `resume_instance`, `cancel_instance`, `terminate_instance`, `signal_instance`, `update_instance_variables`
- Messages and incidents: `publish_message`, `resolve_incident`, `list_incidents`
- Tasks: `list_my_tasks`, `claim_task`, `complete_task`, `reject_task`
- Prediction: `dry_run`, `anticipate_task` (`anticipate_task` computes whether a vote would trigger the countersign exit, without submitting it)

</details>

Run `procedo --help` for all CLI commands and groups (demos `demo` / `demo-full`, `validate` / `deploy`,
instance operations `instance start` (with `--sync`) / `instance result` / `instance vars` / `vars-set` / `var-history`,
to-do queries `task claimable` / `task list`, messages `message waiting`, `scenario run`,
Mermaid `graph`, timeout worker `tick`, and scaffolding/asset fetch `scaffold` / `assets fetch`).
Commands that touch a database default to `./procedo.db` in the current directory; pass `--db` explicitly (the CLI does **not** read `PROCEDO_DB`). CLI help text is currently in Chinese.

## Using procedo with a coding agent

If a coding agent is building your application, the repo includes assets meant to be
read or copied by the agent:

- [skills/approval-workflow/SKILL.md](skills/approval-workflow/SKILL.md): an approval
  workflow playbook — read the host app first, agree the flow and org lookup rules with the user in business terms, wire
  the engine with ready-made assets (`examples/`, `procedo.contrib`, the scaffold), and
  verify with scenario scripts. Deep reference lives in `docs/manual/`.
- [llms.txt](llms.txt): a compact index of the docs and extension points for LLMs.
- [examples/todo_center/](examples/todo_center/): mountable to-do reference app (start,
  four-view to-do / done / started-by-me / CC inbox, action panel, and audit evidence) plus a mobile entry at `/m`.
  Code is split into a host app `todo_center.py`, a reusable pure-JSON task router module `procedo_host.py`, a designer mount helper `procedo_designer.py`, and static pages under `static/todo-center/`. The scaffold's default project already serves this full to-do UI at `/`.
- [scaffold/](scaffold/): project scaffolding for bootstrapping a host application.

To use it, point the agent at this repository (or clone it locally) and ask for what you
want in plain terms, for example: "Add expense approval to this app using procedo: over
5000 needs finance review, reject goes back to the submitter, read skills/approval-workflow/SKILL.md first."

Note that non-Python stacks integrate over REST. The Skill, reference app, and designer
source ship in the repository and in the sdist on PyPI, not in the wheel. If you installed
with `pip` only, run `procedo assets fetch --dest ./procedo-assets` to unpack the source
assets matching your installed engine version.

## Process designer

`designer/` is an embeddable **flow editor framework** plus sample shells you can copy into your system: the `<FlowEditor />` core (`mountProcedoDesigner` without a build step), the `DefinitionManagerShell` sample for admins maintaining flow drafts and versions (safe read-only default; enable editing explicitly), and `AgentCollabPanel` (`mountAgentCollabPanel`, plus `examples/web/agent_session.py` on the Python host side) for reviewing an Agent's candidate flow JSON with `spec + seq` conflict protection before an explicit publish. The standalone web UI under `designer/` also ships a reference shell (currently visible top bar: **Model Design | Flow Design**; Form Design is temporarily hidden pending design decisions — code retained, controlled by `FORM_DESIGN_ENABLED` in `designer/src/config.ts`):

- **Model design**: business models define the canonical field set once (code, label, type, default, required rule; 4 built-in system fields that cannot be deleted). Flow definitions are self-contained JSON: flow variables are edited on the flow itself. Linking a model records ownership only; bringing model fields into flow variables is an explicit "import fields from model" action in flow settings (no automatic reconciliation on open). Fields flow in **one direction only for forms, model → form**; flow variables stay self-contained on the flow and only enter from a model via that explicit import. Toggling a model field's required rule cascades and recompiles the `compiled` runtime bundle of every form under that model.
- **Form design** (currently hidden): each form belongs to a model (`model_code`). The left panel lists model fields; click an unused field to append a bound control to the canvas (clicking an already-placed field selects it). Publishing supports an optional version note (≤100 chars), and version history supports read-only preview and restore-to-draft. Saving compiles `input` (JSON Schema) + `form_layout` via `compileForm`, served to host form renderers (like the to-do center's PUIForm) at `GET /api/forms/{code}/runtime`. While hidden, `src/form/` and the backend `/api/forms` endpoints remain intact.
- **Flow design**: React Flow canvas for node properties, draft-vs-published diff, simulation and scenario runs, plus instance timeline, route decisions, and variable history. Nodes can bind a form via `properties.form` (`FormBindingCard` injected by the shell supports pick / quick-create / jump-to-design; hidden in the standalone shell while form design is hidden). A flow's link to a model is stored in the **model record's `flows` array** (not as a root field on the flow JSON). Embedded mode defaults to read-only.

The designer ships as source. Its reference backend (`examples/web/`) stores definitions, models, and forms as JSON files in directories (such as `models/` and `forms/` under `PROCEDO_DEFINITIONS_DIR`) and uses an in-memory database for trial runs — it **deliberately ignores `PROCEDO_DB`** and never touches your business database.

```bash
# From a source checkout (backend reference project: examples/web/)
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml uv run uvicorn examples.web.app:app --port 8901
cd designer && npm ci && npm run dev   # http://localhost:5173 (Vite binds IPv6 ::1 — use localhost)
```

See [designer/README.md](designer/README.md) for embedding and build details.

## Configuration and security

Environment variables (read by the standalone wrappers listed below; an embedded `ProcessEngine` itself **does not read environment variables** — configure via `EngineConfig`):

- `PROCEDO_DB`: database file path or SQLAlchemy URL, used by standalone REST, the MCP stdio example, and Alembic. The CLI ignores it (pass `--db`), embedded engines ignore it (use `EngineConfig`), and the designer web app deliberately ignores it too (use `PROCEDO_DESIGNER_DB` for a dedicated scratch session DB).
- `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL`: whether to run the in-process background timeout scheduler and its poll interval in seconds. **Defaults differ by process**: on by default in the REST example (`PROCEDO_JOBS=off` disables), off by default in the designer web example (`PROCEDO_JOBS=on` enables). Alternatively schedule `procedo tick --db ...` externally via cron/systemd.
- `PROCEDO_ORG`: path to an org/role/delegation YAML file for processes assembled via `assemble_engine` (like REST). Loading it registers the org participant vocabulary (`manager_of`, etc.).
- `PROCEDO_SETUP`: module name exporting host setup hooks (`nodes` custom node behaviors, `org` org directory, `vocabulary` expression functions, `handlers` service-task handlers), shared by the `web` / `rest` / `mcp` reference assemblies.
- `PROCEDO_VOCABULARY`: `module:factory` for registering extra expression functions only (subset of what `PROCEDO_SETUP`'s `vocabulary` hook can do).
- `PROCEDO_DEFINITIONS_DIR`: directory of process / model / form JSON files used by the designer and reference web APIs.
- `PROCEDO_CORS_ORIGINS`: comma-separated allowed origins. CORS middleware is off by default.

Use `alembic upgrade head` to create or upgrade the schema (single head `0013_instance_independent`, 15 `wf_*` tables). SQLite in WAL mode works for single-host deployments; PostgreSQL (`postgresql+psycopg://...`) is recommended for multi-host deployments.

The engine does not authenticate users or check permissions. Every write action requires
an `actor` string and stores it in `acted_by`, but verifying that the caller is that person
and is allowed to act is the host application's job. Over REST, `X-Procedo-Actor` must be
set or verified by your gateway and never trusted directly from untrusted clients (`examples/rest` reads the header without enforcing per-task authorization).
See [docs/integration.md](docs/integration.md).

## Non-goals

- **No auth built in.** User identity, sessions, and permission checks belong to the host.
- **Not a BPMN engine.** It does not read BPMN XML and does not use BPMN gateway terms.
- **No turnkey end-user SaaS product.** You get a mountable, copyable to-do center reference (pure JSON routes + external desktop four-view and `/m` mobile pages) and the embeddable designer core and sample shells to adapt (standalone shell shows model/flow design; form design temporarily hidden).
- **No webhooks.** Events are written to the outbox table and pulled by your consumers (in Python via `OutboxConsumer` / `session_factory`).
- **Python-only extension code.** Custom node behaviors, service-task handlers, org directories, and expression functions are Python callbacks. Non-Python applications integrate via REST, but custom behavior still runs in Python.

## Architecture and project status

The kernel is isolated behind a single public module, `procedo.api`. Host code, the CLI,
and the official integrations (MCP tool catalog, REST `/v2` and designer reference apps)
may only import `procedo.api`, never internal submodules. An import-linter contract and
static checks enforce this.

```
host app / CLI / REST /v2 / MCP / designer web
        │  imports only procedo.api (107 public symbols, API_VERSION = "3.0")
procedo.api — public facade
        │
kernel: definitions · runtime · expr (CEL) · engine · tasks · events · participants · jobs
        │
SQLAlchemy 2 (SQLite / PostgreSQL) + Alembic
```

Node behavior is dispatched through a `NodeRegistry` mapping `kind` to a `NodeBehavior`;
the engine has no `if kind == ...` branches for routing or task logic. Adding a custom
node type means registering a `FlowNode` subclass and a `NodeBehavior` subclass — see
[extending the engine](docs/manual/10-extend.md).

Current package version is 0.6.0 (pre-1.0, beta). Kernel semantics and `procedo.api` are covered
by snapshot tests, but minor versions before 1.0 may still introduce breaking changes.
The default test suite (unit, semantics, race, and black-box tests) runs with
`uv run pytest`; ruff, `mypy` (strict), and import contracts are part of the commit checks.
See [CHANGELOG.md](CHANGELOG.md) for released and unreleased change notes.

## Documentation

The manual, API reference, and CLI `--help` text are currently written in Chinese.

| Document | Contents |
|---|---|
| [User manual](docs/manual/README.md) | Getting started through surrounding assets — verified against current code |
| [API reference](docs/API.md) | `procedo.api` facade services, real signatures, exceptions, MCP tools, and 40 REST path templates |
| [Integration guide](docs/integration.md) | 15 tables, Alembic chain and `PROCEDO_DB` readers table, scheduling, concurrency & lease semantics, logging |
| [Product docs](docs/product/README.md) | Map of product specs vs. historical design notes (with currency status and current replacements) |
| [Examples](examples/README.md) | Process templates, scenarios, walkthroughs, and reference apps |
| [AGENTS.md](AGENTS.md) | Engineering conventions and commands (for humans and coding agents) |

## License

[MIT](LICENSE)
