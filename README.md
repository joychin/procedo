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
and generate. The repository also ships a [Skill](skills/procedo-integration/SKILL.md)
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

A definition has `nodes`, `flows`, and optional `variables`, input/output contracts,
and a response contract. Below is a shortened version of
[examples/04_expense_claim.json](examples/04_expense_claim.json) with amount routing
and a two-person countersign:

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
  (`'u_manager'`) while `initiator` is an engine-injected variable referring to the starter.
- CEL is the only expression language, used the same way for conditions, assignees,
  countersign exit rules, timeout reassignment, and variable mappings. `initiator`,
  `now`, `prev_task`, `instance.*`, and `node("code")` are available in supported positions.
- `reject_target` rewinds a rejected instance and recreates the original assignee's task.
- Branching uses three concepts rather than BPMN gateways: a `branch` node with `first_match`
  or `all_match`, parallel outgoing flows without conditions, and `advance_policy: any | all`
  on nodes with multiple incoming flows.

Full field reference: [definition manual](docs/manual/03-definition.md). From a source
checkout, `procedo graph examples/04_expense_claim.json` prints a Mermaid diagram.

## Built-in nodes

| kind | What it does | Notes |
|---|---|---|
| `start` | Entry point | Can also start on an incoming message (`start_on_message`) |
| `end` | Terminal node | Closes the instance and evaluates the optional `response` mapping |
| `user_task` | Human approval | Claiming, countersign, timeouts, candidate pools; see next section |
| `service_task` | External call | Runs a Python handler registered by the host; optional `on_error` |
| `branch` | Conditional split | `route_mode`: `first_match` or `all_match` |
| `cc_task` | Notification | Creates read-only CC items; never counts as an approval vote |
| `call_activity` | Sub-process | Version binding (`latest` / `deployment`), parallel/serial multi-instance by users or items |
| `wait` | Wait state | Waits for a message, a duration, or a race between the two |
| `assign` | Variable write | Sets variables from name-to-CEL-expression pairs on entry |

Multi-instance sub-processes can aggregate child results by index (`collect`) and
terminate early when a CEL `completion` formula is met. Handled errors on `service_task`
and `call_activity` (`on_error`: `fail` / `continue` / error edge) are recorded as
`node_error_handled` events and do not open an incident.

## Task actions, timeouts, and audit

Task actions are computed on the server from state, task type, and claim state, and
returned with each task as `available_actions`. AI callers and front ends can act on
that list instead of reimplementing state rules.

- **Assignment and claiming**: direct users, CEL-computed users, or candidate pools
  (`role:` / `org:` references resolved against the org directory). `list_tasks` supports
  filtering for tasks a user is eligible to claim. Unqualified multi-person resolution
  on a single-assignee task is rejected unless `multi_instance` is set.
- **Reject, transfer, assist, consult**: rejection rewinds to `reject_target` without
  inflating the participant roster. A transferred vote is cast by the transferee. Assistants
  help without voting and close with the main task. A consult blocks actions on the main
  task until all consulted parties have replied, after which the original assignee decides.
- **Add-countersigner and withdraw**: added countersigners get their own vote. An approver
  can withdraw their own completed vote; history is appended as `withdrawn` (never deleted),
  downstream tokens are cancelled and re-run when reached, and external side effects are
  compensated by the host via outbox events (`on_withdraw` hook failures do not block withdrawal).
- **Countersign exit**: a CEL boolean over `task.approve_count`, `task.reject_count`, and
  `task.item_count`. Defaults to unanimity for each side. Parallel and serial modes are both supported.
- **Timeouts**: each task can declare multiple `deadlines` (in natural minutes) with actions
  `notify`, `reassign`, `escalate`, `auto_approve`, or `auto_reject`, plus instance-level
  time limits. Jobs are claimed atomically with CAS so multiple replicas can run the scheduler.
- **Audit**: all 48 domain events go through a transactional outbox for idempotent pull
  consumption. Separately, `wf_route_decision` records every conditional flow's result and
  the selected route with a fact snapshot, and `wf_variable_history` records every variable
  change with actor, timestamp, and before/after values. All are queryable via `engine.history`
  and REST endpoints.

## Versions and simulation

`deploy` publishes immediately. The engine compares the new definition with the published
one and returns a major/revision verdict with a list of breaking rules (input contract
tightened, nodes removed or retyped, topology changed). Identical re-deploys are idempotent,
published versions are immutable, and running instances stay pinned to the version they
started on. `retire` stops new starts while letting running cases finish; `procedo drift`
compares definitions in git against the database for CI.

Before publishing, you can test a definition without touching production state:

- **Simulation** runs a draft in an isolated engine with `decisions` (how each human task
  is handled), `stubs` (return values for service tasks), `waits`, and a virtual `clock`.
  It writes no domain events to the outbox and creates no jobs. Service tasks are always
  stubbed in simulation. On MCP, `dry_run` previews route conditions against sample
  variables without starting an instance, and `anticipate_task` previews one task vote.
- **Scenario regression** scripts describe steps (`act`, `wait`, advance clock) and
  assertions, and run the same way in pytest, in the CLI (`procedo scenario run`), and
  in the designer. You can run old scenarios against a new draft to see what changed.

## MCP and CLI

The MCP tool contract (21 tools) lives in the wheel (`procedo.contrib.mcp`, no `mcp` SDK
dependency); the stdio server shell is a reference script `examples/mcp/server.py` (ships in
source/sdist, needs `pip install "mcp>=1.10.1,<2"`). From a source checkout or unpacked sdist root:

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

CLI commands cover demos (`procedo demo`, `procedo demo-full`), deployment (`deploy`),
instance operations (`instance vars`, `vars-set`, `var-history`), messages
(`message waiting`), candidate queries (`task claimable`), scenario runs (`scenario run`),
Mermaid export (`graph`), and timeout workers (`tick`). Run `procedo --help` for the full
list. Note that CLI help output is currently in Chinese.

## Using procedo with a coding agent

If a coding agent is building your application, the repo includes assets meant to be
read or copied by the agent:

- [skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md): an integration
  playbook — read the host app first, agree the flow with the user in business terms, wire
  the engine with ready-made assets (`examples/`, `procedo.contrib`, the scaffold), and
  verify with scenario scripts. Deep reference lives in `docs/manual/`.
- [llms.txt](llms.txt): a compact index of the docs and extension points for LLMs.
- [examples/todo_center/](examples/todo_center/): mountable to-do reference app (start,
  to-do list, act, audit evidence), with a thin host `todo_center.py`, a reusable E task
  router module, and external static pages under `static/todo-center/`. The default scaffold
  template also ships this UI out of the box.
- [scaffold/](scaffold/): project scaffolding for bootstrapping a host application.

To use it, point the agent at this repository (or clone it locally) and ask for what you
want in plain terms, for example: "Add expense approval to this app using procedo: over
5000 needs finance review, reject goes back to the submitter, read skills/procedo-integration/SKILL.md first."

Note that non-Python stacks integrate over REST. The Skill, reference app, and designer
source ship in the repository and in the sdist on PyPI, not in the wheel. If you installed
with `pip` only, run `procedo assets fetch --dest ./procedo-assets` to unpack the source
assets matching your installed engine version.

## Process designer

The repository includes a React Flow designer under `designer/` for inspecting process
definitions, editing properties, comparing drafts against published versions, running
simulations and scenarios, and inspecting running instances (timeline, route decisions,
variable history). It runs in read-only mode by default when embedded; editing mode is
for development.

It is distributed as source for you to copy and adapt. Its backend reads JSON files from
a directory and uses an in-memory database, so it does not write to your business database.

```bash
# From a source checkout (backend reference project: examples/web/)
PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app --port 8901
cd designer && npm install && npm run dev   # http://localhost:5173
```

See [designer/README.md](designer/README.md) for embedding and build details.

## Configuration and security

Environment variables (mainly for standalone processes):

- `PROCEDO_DB`: database file path or SQLAlchemy URL used by REST, MCP, and Alembic. The
  CLI does not read it; pass `--db` to the CLI instead.
- `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL`: enable the built-in timeout scheduler in the
  REST/web process and set its poll interval. Alternatively run `procedo tick` separately.
- `PROCEDO_ORG`: path to an org/role/delegation YAML file. Loading it registers the org
  participant vocabulary.
- `PROCEDO_SETUP`: `module_name` importing host hooks (custom node behaviors, org directory,
  expression functions, service-task handlers) into a standalone process.
- `PROCEDO_VOCABULARY`: `module:factory` for registering extra expression functions only.
- `PROCEDO_DEFINITIONS_DIR`: directory of process JSON files used by the designer.
- `PROCEDO_CORS_ORIGINS`: comma-separated allowed origins. CORS is off by default.

Use `alembic upgrade head` to create or upgrade the schema. SQLite in WAL mode works for
single-host deployments (the engine serializes writes with optimistic locking and claims
timeout jobs via CAS); PostgreSQL is the recommended choice for multi-host deployments.

The engine does not authenticate users or check permissions. Every write action requires
an `actor` string and stores it in `acted_by`, but verifying that the caller is that person
and is allowed to act is the host application's job. Over REST, `X-Procedo-Actor` must be
set or verified by your gateway and never trusted directly from untrusted clients.
See [docs/integration.md](docs/integration.md).

## Non-goals

- **No auth built in.** User identity, sessions, and permission checks belong to the host.
- **Not a BPMN engine.** It does not read BPMN XML and does not use BPMN gateway terms.
- **No end-user UI product.** You get the single-file to-do reference app and the designer
  source to copy, not a finished admin console to deploy as-is.
- **No webhooks.** Events are written to the outbox table and pulled by your consumers
  (in Python or via paginated REST).
- **Python-only extension code.** Custom node behaviors, service-task handlers, org
  directories, and expression functions are Python callbacks. Non-Python applications
  integrate via REST, but custom behavior still runs in Python.

## Architecture and project status

The kernel is isolated behind a single public module, `procedo.api`. Host code, the CLI,
and the official integrations (MCP tool catalog, REST `/v2` and designer reference apps)
may only import `procedo.api`, never internal submodules. An import-linter contract and
static checks enforce this.

```
host app / CLI / REST /v2 / MCP / designer web
        │  imports only procedo.api (107 public symbols)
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

Current release is 0.6.0 (pre-1.0, beta). Kernel semantics and `procedo.api` are covered
by snapshot tests, but minor versions before 1.0 may still introduce breaking changes.
The default test suite (unit, semantics, matrix, race, and black-box tests) runs with
`uv run pytest`; `mypy --strict` and import contracts are part of the commit checks.

## Documentation

The manual, API reference, and CLI `--help` text are currently written in Chinese.
English translations are planned after 1.0.

| Document | Contents |
|---|---|
| [User manual](docs/manual/README.md) | Getting started, concepts, definitions, publishing, CEL, tasks, instances, async, observability, extending, deployment, FAQ, surrounding assets |
| [API reference](docs/API.md) | Python facade services and method signatures |
| [Integration guide](docs/integration.md) | Tables, scheduling, concurrency model, operations, security notes |
| [Product docs](docs/product/README.md) | Scope specs and design notes |
| [Examples](examples/README.md) | Process templates, scenarios, walkthroughs, and reference apps |
| [AGENTS.md](AGENTS.md) | Engineering conventions and commands (for humans and coding agents) |

## License

[MIT](LICENSE)
