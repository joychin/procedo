<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-lockup-white.svg">
  <img src="docs/assets/logo-lockup.svg" alt="procedo logo" width="300">
</picture>

**English** · [简体中文](README.zh-CN.md)

# procedo

**Put a workflow engine in your app — an agent skill that generates, wires in and verifies your approval flows**

You (or your coding agent) are building an app and it needs an approval flow: submit →
manager approves → escalate on timeout → every step on the record. Don't hand-write a
state machine. Hand procedo's skill to your coding agent: it writes the process as a JSON
document and wires it into the app, and the engine does everything else — creates to-do
tasks, routes by conditions, counts countersign votes, handles rejects and resubmits,
fires timeouts, and keeps an audit trail of it all.
Embed it directly in Python apps. Attach it to Node or any other stack through REST /v2.
Let AI runtimes drive it through 21 MCP tools. Integration code goes through the Python
facade ([SKILL.md](skills/procedo-integration/SKILL.md) has complete recipes).

[AI integration skill](skills/procedo-integration/SKILL.md) · [Quick start](#quick-start) · [Manual](docs/manual/README.md) · [API reference](docs/API.md) · [Product docs](docs/product/README.md)

Python 3.11+ · SQLite / PostgreSQL · REST /v2 · MCP · MIT License

</div>

---

## What it is

To a coding agent, procedo is first of all an **integration skill**
([skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md)): read it, and the
agent can generate an approval flow and wire it into the app it is building. Behind the skill
sits an **embeddable BPM workflow engine for Python**. You describe a business
process as a directed graph — who approves, which way conditions go, what happens on
timeout — and deploy it. From then on, every new case is driven by that blueprint:
tasks are created, completed work is recorded, routes are chosen by condition, and the
case is closed out at the end. Every action carries the actor who performed it, so the
whole thing is auditable and replayable.

Embedded use and standalone deployment share one kernel:

1. **Embedded Python (the primary path)**: `ProcessEngine()` runs inside your host application; `from procedo.api import ...` is the single entry point.
2. **Command line**: no-code walkthroughs, publishing, and instance operations (start with `procedo demo`).
3. **Standalone**: REST /v2 and MCP wrap the same kernel as an HTTP API and as AI tools.

Extension points live outside the kernel and are attached as needed — no engine changes required:

- **REST /v2 and MCP** (the AI tool surface) — two transport surfaces, deployable standalone or mountable into a host FastAPI app;
- **Participant and expression functions** — registered through the expression-function extension point (`ExpressionFunctions`), usable in every formula position (conditions, assignment, countersign exits, …);
- **Custom node types** — add a Spec + Behavior to the node registry; the engine core stays untouched;
- **Organization directory** — the directory port connects to your existing org / role data.

It is **not** a BPMN implementation and deliberately avoids BPMN vocabulary such as
"gateways". The user-facing vocabulary for branching is just three things:

| Concept | Where it is configured | Meaning |
|---|---|---|
| **Conditional branch** (kind=`branch`) | Conditions on outgoing flows | `route_mode=first_match` takes the first hit / `all_match` takes every hit |
| **Parallel paths** | Several unconditional outgoing flows | No special node needed; the engine activates all of them by default |
| **Start policy** (`advance_policy`) | Nodes with several incoming flows | `any` starts as soon as one predecessor arrives (default; the race cancels the sibling branches) / `all` waits for every predecessor |

## Typical scenarios

**An AI-generated app has to go live in a company.** A coding agent can build an expense, procurement,
or travel-request app in an afternoon, and the demo works fine. But before it can go live, questions like
"who approved this, and when", "why did this one go to finance", and "what happens if the manager sits on
it for three days" need real answers — a hand-written `status` field will not survive a single audit. Hand
the skill to the agent: it defines the approval flow, wires it into the app, and proves every path with
scenario scripts. What stays in the app is a professional-grade BPM engine: countersign, reject-and-resubmit,
multi-level timeouts, and a complete audit trail.

**A live app with approval logic scattered through the code.** `if status == "pending_manager"` checks in
a dozen places; when product says "anything over ten thousand needs finance countersign", that is a whole
iteration of rework. With a process definition it is a change to one JSON document: verify it with simulation
and scenario regression before publishing, and after publishing the new version only affects newly started
cases — running cases finish on their own terms.

**Compliance and audits want evidence, not just outcomes.** The question is rarely "was this approved" and
more often "on what basis". The engine records every routing decision (the evaluated result of each
conditional flow), every variable write (who, when, from what to what), and every task action, so any case
can be replayed in full and pulled out as evidence through the API.

**Policies change, and the process has to follow.** Move the threshold from five thousand to ten thousand,
add an approval level, put a timeout reassignment on a step — change the definition, rerun the old scenario
scripts, and see at a glance whether any conclusion changed; you can also compare the draft and the published
version side by side.

**The app is not written in Python.** Many AI-coded apps are Node or low-code and cannot embed a Python
package. Run the engine as a standalone service and attach the app over REST: to-dos, task actions, completed
work, and events — the audit data — are all on HTTP endpoints.

## Why procedo

- **Definitions are JSON + CEL, not BPMN XML** — people and AI can read them like code, change them like configuration, and check them like tests. When an AI generates an app, one JSON document is far more reliable than a slab of XML.
- **Errors tell you how to fix them** — design-time validation produces signposting errors (which node, which flow, what is missing) instead of blowing up halfway through a run.
- **The engine tells you what you can do now** — every to-do arrives with `available_actions`; neither front ends nor AI need to maintain a state machine of their own.
- **Every decision is on the record** — why a given path was taken (the evaluated result of each conditional flow), and who changed which variable from what to what and when. All recorded, all replayable.
- **You can prove it works before going live** — whole-graph simulation plus scenario regression scripts let both AI and people obtain evidence that "the process is really right" before release.

## Boundaries: what it deliberately does not do

- **No authentication or authorization.** The engine faithfully records *who did what*; deciding whether that person really is who they claim to be, and whether they may act on a task, belongs to the host's identity and permission system (see "Security boundary" below).
- **Not a BPMN engine.** It does not parse BPMN XML and has no gateway vocabulary; JSON is the only definition format.
- **No end-user UI of its own.** There is no ready-made to-do page product; you get a single-file reference implementation, [examples/todo_center/](examples/todo_center/todo_center.py), and the designer source to copy and adapt.
- **No event push.** Domain events land in an outbox table and are pulled by consumers (Python consumers, or paginated REST); there are no webhooks.
- **Extension points are Python only.** The organization directory, expression functions, and service-task handlers are Python callbacks. Applications in other languages integrate through REST; custom nodes still require Python.

## For AI coding agents: put procedo into the app you are generating

procedo's first-class scenario: **an AI generates an app and brings it in as the workflow engine**.
The repository ships with a set of integration assets for coding agents (human developers benefit just the same):

- **[AI integration skill](skills/procedo-integration/SKILL.md)** (`skills/procedo-integration/SKILL.md`):
  assembly recipes (copy them as is), a definition-JSON skeleton, four hard rules for CEL assignment and conditions, an error-handling table, six contracts for a to-do center, and an acceptance / wrap-up checklist — every recipe has been executed against the real API.
- **[Documentation](llms.txt)**: a 12-chapter manual, an API reference, and an integration guide; all examples are executed as part of verification. `llms.txt` is the documentation index for AI.
- **Reference implementation**: [examples/todo_center/](examples/todo_center/todo_center.py) — a single-file to-do center (start / to-do / act / evidence pages); copy and adapt it to go live.
- **Self-verification loop**: `procedo graph` exports a Mermaid diagram, scenario regression (`procedo scenario run`) and simulation let the agent prove to itself that "the process really runs".

**Measured**: a coding agent that knew nothing about procedo (opencode + DeepSeek, given public
documentation only) went from an empty directory to a working "expense approval web app" —
definition, organization, backend, to-do page, tests, end-to-end evidence — **first try, in about 8 minutes**, with only 3 API-signature-level errors along the way (internal drill; transcripts kept locally).
Suggested prompt for an agent: hand it the repository (SKILL.md and the docs ship with the repo)
and say "use procedo for the approval flow" — the skill file takes it from there.

## Feature overview

| Area | Capabilities |
|---|---|
| Process definition | JSON as the single source of truth; nine built-in node types (incl. variable assignment); design-time validation (structure / reachability / static expression checks) + deploy-time reference checks |
| Human tasks | Claim / complete / reject-and-rewind / transfer / assist / consult / add-countersigner / withdraw (non-linear rerun path: append-only `withdrawn` history, best-effort `on_withdraw` hooks; compensate external side effects via outbox) / candidate pools; `available_actions` computed server-side |
| Countersign | Parallel / serial; exit formulas (any vote, all votes, strict majority, any CEL boolean); the vote follows the person; one definition of a counted vote |
| Timeouts | Multi-level deadlines per task with five actions (notify / reassign / escalate / auto_approve / auto_reject); instance-level time limits |
| Wait | One `wait` node, three modes: wait for a message / wait for a duration / race (first arrival wins, the rest are cancelled) |
| Sub-processes | Synchronous calls + multi-instance sub-processes (one child per person, or one per data item with `items`, results aligned by index, early completion by formula) |
| Invocation & response | `invocation` declares how a flow may be called (sync / async / auto by default); `response` maps what is returned the moment the case closes; the result envelope `{outcome, code, message, data}` is stored on the instance (a business failure still leaves the case `completed`) |
| Error handling | `service_task` / `call_activity` may declare `on_error` (fail / continue / take an error edge); a handled error raises no incident — it lands as a `node_error_handled` event plus one route-decision row; simulation can inject faults |
| Versioning | Immutable releases; automatic major/revision verdict + breaking-change list (four rule families: tightened input contract, deleted or retyped nodes, changed topology); idempotent re-deploy; in-flight instances are pinned to their deployment snapshot |
| Expressions | CEL as the single syntax in every position (conditions / assignment / CC / countersign exits / timeout reassignment / mappings); integers and decimals mix freely; functions registered as needed |
| Audit | 48 domain events + idempotent outbox consumption; per-flow route decisions on the record; every variable write on the record; queries for completed work, traces, and token chains |
| Simulation | Whole-graph simulation (act decisions, stub external systems, virtual clock, assume wait outcomes); scenario regression scripts + assertions + coverage lighting; CI-friendly |
| Organization | Organizations / roles / delegation (time windows) / candidate pools; a "tasks I can claim" query dimension |
| Surfaces | REST `/v2` (uniform error body and cursor pagination) + 21 MCP tools + CLI; AI and humans use the same task actions, attributed uniformly as `actor` |
| Storage | Zero-config SQLite to start (in-memory or single file), switch to PostgreSQL with one line; Alembic migrations; optimistic locking + CAS job claiming support multiple replicas |

## Quick start

### Install

```bash
pip install procedo              # 0.4.0 is on PyPI; uv add procedo works too
```

To install from source (tracking main, or contributing):

```bash
git clone https://github.com/joychin/procedo.git
cd procedo
uv sync                           # Python >= 3.11, managed by uv
```

Note: the PyPI package contains only the engine itself; the skill file, examples, and manual live in this repository and are not shipped with the package.

### A 30-second taste (no code)

```bash
uv run procedo demo        # Example 01: start → manager approval → finance review → end, with event replay
uv run procedo demo-full   # Full-semantics demo: conditional branch → countersign → reject → resubmit → CC → trace table
```

There is also a "walkthrough console" — a script drives a real instance step by step and prints a step sheet each time (which route was chosen and why, which variables changed, which events were emitted):

```bash
uv run procedo walkthrough examples/04_expense_claim.json --script examples/04_expense_walkthrough.json
```

### Embedded Python: your first process

This snippet does not depend on the repository layout — it runs right after `pip install` (the definition is inline; `load_definition_file` reads one from disk):

```python
from procedo.api import ProcessEngine, create_registry, load_definition

# 1. A process definition is just JSON: manager approval, then split by amount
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

# 2. Build the engine (zero config = in-memory DB, gone when the process ends) and deploy:
#    validated means published
engine = ProcessEngine()
engine.repository.deploy(definition)

# 3. Start an instance
instance_id = engine.runtime.start_process(
    "expense_claim", start_user="u_zhang", variables={"amount": 8000}
)

# 4. Work the to-dos — every action must carry the actor; that is the engine's attribution rule.
#    What may be done arrives with each task (available_actions), so no hand-written state machine
while tasks := engine.task.list_tasks(instance_id=instance_id):
    for task in tasks:
        if "complete" in task.available_actions:
            engine.task.complete(task.id, actor=task.assignee, comment="Approved")

# 5. Inspect the result and replay the events
print(engine.runtime.get_instance(instance_id).state)   # completed
for event in engine.history.events(instance_id):
    print(event.event_name, event.payload)
engine.close()
```

To persist data, switch the in-memory DB to a file or PostgreSQL by changing one constructor argument (see [manual, chapter 11](docs/manual/11-deploy.md)).

### As a standalone service (REST /v2)

```bash
# 1. Deploy the process definition into the database first
#    (the CLI does not read PROCEDO_DB; point --db at the same database file)
uv run procedo deploy examples/01_simple_approval.json --db /tmp/procedo.db
# 2. Start the service: file DB + built-in scheduler (timeout jobs fire on time)
PROCEDO_DB=/tmp/procedo.db uv run uvicorn procedo.contrib.rest.app:app --port 8900
```

```bash
# 3. Start an instance (the actor is attributed via a request header)
curl -X POST http://localhost:8900/v2/instances \
  -H "Content-Type: application/json" -H "X-Procedo-Actor: u_zhang" \
  -d '{"code": "simple_approval", "start_user": "u_zhang", "variables": {"amount": 500}}'
```

You can skip the CLI: `POST /v2/definitions/deploy` (body `{"spec": <process definition JSON>}`)
submits a definition directly. The essentials: a uniform error body `{"error": {code, message, details}}`;
cursor pagination; attribution through the `X-Procedo-Actor` header.

Add `"sync": true` to the start body to run the case in a single call: a flow with no human task
returns `200` with the result envelope, one that is still running returns `202`;
`GET /v2/instances/{id}/result` reads the envelope of a finished case (from the CLI:
`procedo instance start --sync` and `procedo instance result`).

You can also skip standalone
deployment and mount `/v2` into your own FastAPI app:

```python
from fastapi import FastAPI
from procedo.api import EngineConfig, ProcessEngine
from procedo.contrib.rest import register_rest_routes

app = FastAPI()
engine = ProcessEngine(EngineConfig(db_file="procedo.db"))   # the host's engine: same DB as the rest of the app
register_rest_routes(app, engine)
```

### MCP: for AI runtimes

```bash
python -m procedo.contrib.mcp.server   # stdio transport, 21 MCP tools
```

The tools cover the full lifecycle from definition to completion:

- Definitions: `deploy` / `validate_spec` / `definition_drift` / `list_definitions`
- Instances and messages: `start_instance` / `query_instance` / `pause_instance` / `resume_instance` /
  `cancel_instance` / `terminate_instance` / `signal_instance` / `update_instance_variables` /
  `publish_message` / `resolve_incident` / `list_incidents`
- Tasks: `list_my_tasks` / `claim_task` / `complete_task` / `reject_task`
- Prediction: `dry_run` / `anticipate_task`

`anticipate_task` is a **read-only prediction** — before submitting, it computes "what happens
if this vote is cast". Mainstream engines have no equivalent; it is a differentiator for AI acting on approvals.

### Process designer (web UI)

A React Flow visual editor positioned as the **trust surface for your processes**: inspect,
make adjustments, and test by simulation (route preview, whole-graph simulation, scenario
regression, draft-vs-published comparison). Definitions are read from local files
(`PROCEDO_DEFINITIONS_DIR`) and the engine runs on an in-memory database — the designer
process never touches your business database.

```bash
# Backend
PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn procedo.contrib.web.app:app --port 8901
# Frontend
cd designer && npm install && npm run dev    # http://localhost:5173
```

The designer is **distributed as source**: the `designer/` directory is the whole thing —
copy it into your application and adapt it (read-only by default). You can also mount the
designer API surface into a host FastAPI app (`register_designer_routes`).
See [designer/README.md](designer/README.md) and "How to read the diagram" in the
[AI integration skill](skills/procedo-integration/SKILL.md).

## What a process definition looks like

Adapted from [examples/04_expense_claim.json](examples/04_expense_claim.json) (amount split +
countersign + reject-and-rewind; node names translated, top-level `name` / `version` / `status` omitted):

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

- Assignees in expression positions must be CEL string literals, hence the quotes in `'u_manager'`; `initiator` is a reserved word the engine injects for the starter.
- The countersign exit is a CEL boolean: `task.approve_count * 100 > task.item_count * 50` means a strict majority (integer multiplication is exactly equivalent to percentage rounding).
- `reject_target` sends the process back to "Fill in claim" when the manager rejects, reviving the original submitter's to-do.

The full field reference is in [manual, chapter 3](docs/manual/03-definition.md); `uv run procedo graph examples/04_expense_claim.json`
exports it as a Mermaid diagram (paste it into a README, a review, or any Markdown page).

## Built-in node types (nine)

| kind | Purpose | Key capabilities |
|---|---|---|
| `start` | Start | Supports `start_on_message` (start on a message) |
| `end` | End | Terminal close-out |
| `user_task` | Human task | Claim / complete / reject / countersign / add-countersigner / assist / consult / withdraw / candidate pools / multi-level timeouts |
| `service_task` | Service task | Runs a host-registered handler for external actions; unregistered = runnable in simulation, incident in real runs; optional `on_error` (ignore and continue / take an error edge) |
| `branch` | Conditional branch | Two routing modes: `first_match` / `all_match` |
| `cc_task` | CC | Notification-only task; does not count as a vote |
| `call_activity` | Sub-process | Version binding (latest / deployment) + multi-instance (one child per person, or one per data item via `items`, aligned aggregation, early-completion formula); error handling covers start-up failures of the child |
| `wait` | Wait | Wait for a message (correlation key evaluated automatically) / wait for a duration / race; result vocabulary `wait.*` |
| `assign` | Variable assignment | Writes variables on entry from "name → CEL expression" pairs; simple calculations need no Python |

## The full task-action surface

Approvals are procedo's home turf. Task actions are declared server-side by
`(state × task type × claim state)`, and `available_actions` travels with each task —
front ends and AI know what can be done the moment they see it:

- **Claim-based**: tasks can have candidate pools (people / roles / departments), with a dedicated "tasks I can claim" query dimension;
- **Reject**: can rewind to a chosen node and revive the original assignee (repeated rejects do not inflate the roster);
- **Transfer**: the vote follows the person — the transferee's completion counts as the vote, and the transferrer is not recorded as "has participated";
- **Add-countersigner / assist / consult**: added countersigners each get a vote; assistants do not vote and close out with the main task in the same transaction; a consult collects opinions first and the original assignee decides last — until all opinions are in, every action on the main task is blocked;
- **Withdraw**: an approved task can be withdrawn by its own approver (one withdrawal per vote, append-only `withdrawn` history). Downstream tokens are cancelled and **re-run** when reached again — a non-linear path: external side effects must be compensated by your application (outbox consumers recommended; `on_withdraw` hook failures do not roll back the withdrawal);
- **Timeouts**: each task can carry multi-level `deadlines` with the actions notify / reassign / escalate / auto_approve / auto_reject, honored by the job scheduler when due (standalone worker or built-in scheduler).

## Versioning and publishing

- `deploy` *is* publishing: validate → persist → startable immediately, with an automatic major/revision
  verdict and a **breaking-change list** (four rule families: tightened input contract, deleted or retyped nodes, changed topology);
- Re-deploying identical content is idempotent; published versions are immutable, and in-flight instances
  are pinned to their deployment snapshot — a new version never disturbs running instances;
- `retire` stops a definition from taking new instances while letting running ones finish; `purge` deletes
  it physically (refused while instances reference it); `drift` reconciles git with the database
  (the gatekeeper command for CI release pipelines).

## Audit and events

- **48 domain events** (node enter/exit, task created/completed/transferred/timed out, routing, messages, handled errors,
  terminal states, …) land in a table through a transactional outbox; consumers pull by cursor and
  de-duplicate by event id. Events are totally ordered, so any case can be replayed in full;
- **Every route decision is on the record**: each routing records which conditional flows were evaluated,
  their formula results, and which flow was chosen, with a snapshot of the facts at the time —
  "why did it go this way?" is always answerable;
- **Every variable write is on the record**: who, when, which variable, from what to what;
- Completed work, token chains, and trace timelines all have read-only query surfaces (the `history` service).

## Simulation testing (evidence before release)

- **Whole-graph simulation**: the engine really runs a draft (no production data written) — you act as
  the assignees (`decisions`), stub external systems (`stubs`), assume wait outcomes (`waits`), and
  advance a virtual clock (`clock`); it reports the terminal state, token timeline, route trace, stub list, and where it stopped;
- **Scenario regression**: one script with three step kinds (act / wait / advance clock) + six assertion types.
  The same script runs in the designer, from the CLI (`procedo scenario run`, CI-friendly exit codes), and in pytest.
  It also supports a **side-by-side comparison of draft vs. published** — after changing a process you can see at a glance whether the old scenarios drift;
- Time-dependent semantics such as timeout reassignment can be verified end to end under the virtual clock (no need to actually wait a day).

## Deployment and operations

### Databases and migrations

| Mode | Notes |
|---|---|
| In-memory SQLite | Zero config; for experiments, tests, and designer simulation; gone when the process ends (single connection; concurrent commands are serialized at the connection level) |
| File SQLite | A single file is production-usable (WAL mode), `PROCEDO_DB=/path/db.sqlite3` |
| PostgreSQL | Same URL channel; recommended for multi-replica deployments |

```bash
uv run alembic upgrade head     # Create / upgrade the schema (an empty DB can also be created directly by the engine)
```

### Concurrency and multiple replicas

Every write command is covered by optimistic locking (a version conflict is a retry signal). Timeout
jobs are claimed atomically with CAS, so multiple replicas running `procedo tick` or sharing the built-in
scheduler execute each job exactly once. The synchronous advancement path performs no external I/O, so
SQLite in WAL mode supports multiple processes on one machine.

### Environment variables

| Variable | Meaning |
|---|---|
| `PROCEDO_DB` | Database path or URL (REST / MCP processes and Alembic; embedded use takes `EngineConfig`, the designer takes `PROCEDO_DESIGNER_DB`); **the CLI does not read it** — use `--db` (default `./procedo.db`) |
| `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL` | Built-in timeout scheduler switch and polling interval for the web / REST processes |
| `PROCEDO_ORG` | Organization directory YAML (roles / delegation / candidates; participant vocabulary is assembled automatically) |
| `PROCEDO_SETUP` | `module_name`: brings the four host hooks (custom nodes / organization directory / expression functions / handlers) into a standalone process |
| `PROCEDO_VOCABULARY` | `module:factory`: a shortcut for assembling expression vocabulary only |
| `PROCEDO_DEFINITIONS_DIR` | Directory that is the file-based source of truth for the designer |
| `PROCEDO_CORS_ORIGINS` | Explicitly enable CORS (off by default) |

### Security boundary (read before deploying)

The engine **does not do auth** — a deliberate design boundary. It faithfully records *who did what*
(every action must carry an `actor`, stored in the `acted_by` field); deciding whether that person
really is who they claim to be, and whether they may act on a task, belongs to the host's identity and
permission system. When integrating over REST, the `X-Procedo-Actor` header must be set and verified by
the host gateway — never taken from the client. See [docs/integration.md](docs/integration.md).

## Architecture

```
Host application / front end / AI agent
        │
┌───────┴────────────────────────────────────────────────┐
│Projection & integration layer (translation only,       │
│no business logic)                                      │
│CLI · REST /v2 · MCP · designer web · expression vocab  │
└───────┬────────────────────────────────────────────────┘
        │ may import only procedo.api
════════ procedo.api public facade (108 public symbols, frozen; snapshot-tested) ════════
        │
┌───────┴────────────────────────────────────────────────┐
│Kernel                                                  │
│definitions  models + validation                        │
│runtime      registry + node behaviors                  │
│expr         CEL sandbox + vocabulary                   │
│engine       advance / route / join / hooks             │
│tasks        actions / candidates / votes               │
│events       48 domain events + outbox                  │
│directory    org / roles / delegation                   │
│jobs         timeout scheduling                         │
└───────┬────────────────────────────────────────────────┘
        │ SPI ports (pluggable)
        │ ExpressionFunctions · OrgDirectoryLike
        ▼
SQLAlchemy 2: SQLite / PostgreSQL · Alembic migrations
```

The layering discipline is enforced by import-linter: the kernel may not import any integration
layer or official extension package; integration layers may use the kernel only through `procedo.api`.
**Adding a node type does not touch the engine** — register a Spec (data) + a Behavior, and you are done;
the engine core has no if/else on node kinds:

```python
from procedo.api import FlowNode, NodeBehavior

class MySpec(FlowNode):
    kind: str = "my_node"
    my_field: str = ""

class MyBehavior(NodeBehavior):
    def on_enter(self, ctx):
        ctx.variables["my_result"] = "done"
```

## Repository layout

```
procedo/     Engine kernel + official integration surfaces (REST /v2 · MCP · designer web · expression vocabulary)
designer/    Trust-surface front end for processes (React Flow: inspect / adjust / simulate; distributed as source — copy and adapt)
skills/      Integration skill for AI coding agents (procedo-integration/SKILL.md — the preferred entry point)
examples/    Copyable assets: process templates · reference app (todo_center) · walkthrough & scenario scripts · engine demos
             (classified in examples/README.md)
docs/        12-chapter manual · API reference · integration & deployment guide · product specs (docs/product/README.md is the product doc map)
tests/       Quality defenses: construction matrices / random generation / fault injection / races / black-box acceptance / walkthroughs
migrations/  Alembic migrations (baseline starts at 0001)
AGENTS.md    Engineering conventions and package map (read before changing code)
llms.txt     Documentation index for AI
```

README.md and README.zh-CN.md mirror each other (English / Simplified Chinese); when you change one, update the other.

## Documentation map

The in-depth documentation (manual, API reference, integration guide) is currently written in Chinese; English versions will follow.

| Document | Contents |
|---|---|
| [skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md) | **AI / agent integration skill (the preferred entry point)**: assembly recipes / definition JSON / CEL rules / error table / acceptance & wrap-up |
| [docs/manual/](docs/manual/README.md) | **Kernel manual (user's point of view, 12 chapters)**: five-minute start → concepts → definitions → publishing → expressions → tasks → instances → async → observing → extending → deployment → FAQ; all examples executed as part of verification |
| [docs/API.md](docs/API.md) | Python API reference (four services + messages/jobs + extension points) |
| [docs/integration.md](docs/integration.md) | Integration & deployment: table schemas, timeout scheduling, concurrency model, operations |
| [docs/product/README.md](docs/product/README.md) | Product documentation map (scope authority: engine-v1 converged definition + kernel-v2 spec; design notes; archive) |
| [AGENTS.md](AGENTS.md) | Engineering conventions: build & test commands, package map, hard constraints (read before changing code) |
| [llms.txt](llms.txt) | Documentation index (AI-friendly entry point) |

## Development

```bash
uv run pytest                        # Full test suite (must be green to commit)
uv run pytest -m randomized          # Random structure generation tests (opt-in)
uv run pytest -m needs_postgres      # PostgreSQL smoke tests (starts and removes a docker container automatically)
uv run ruff check procedo tests examples migrations
uv run ruff format procedo tests examples migrations
uv run mypy procedo                  # strict
uv run lint-imports                  # Layering contract gate
```

Five gates must be green before committing: pytest / ruff check / ruff format --check / mypy / lint-imports.

Current quality level: **1935 tests green** (the default suite; heavier tiers such as random structure
and PostgreSQL smoke tests are opt-in), zero errors under mypy strict, every kernel file in `procedo/`
at most 300 lines (reference implementations under examples excepted), coverage tracked as a light, not a gate.
The numbers quoted in this README (public-surface symbol count, event count, MCP tool count and list) are
pinned to the code by a guard test and turn red on drift. The engine has been through soak runs (multiple
processes against one file database, 922 instances reconciled one by one), kill -9 crash recovery, NTP
clock rollback, PostgreSQL disconnect and reconnect, and other chaos drills, as well as hostile clients
and multi-agent battles.

## Project status

Current version **0.4.0** (pre-1.0): the kernel semantics are stable and have been through several
rounds of adversarial testing; the Python public surface `procedo.api` is frozen by a snapshot test.
Minor versions before 1.0 may still carry incompatible adjustments.

**Done**: the full kernel-v2 scope (CEL single track, version verdicts, messages / wait / sub-processes,
candidate claiming, multi-instance sub-processes, the complete event surface); the REST /v2 and MCP
surfaces; the simulation test suite (whole-graph simulation / scenario regression); the designer (a trust
surface for processes, distributed as source); and the coding-agent assets — integration skill, to-do
center reference implementation, and Mermaid export — everything needed for "an AI generates an app and
brings procedo in as its BPM engine". The 0.4.0 batch adds synchronous invocation with a response
contract, the `assign` node, in-flow error handling (`on_error` and error edges), integer/decimal
mixing in CEL, and multi-instance sub-processes by data item.

**Not yet**:

- End-user product UI (to-do pages, admin console) — for now, copy and adapt the reference implementation and the designer source;
- Webhook event push — events are pull-based today;
- English versions of the in-depth docs and the CLI (the manual, API reference, integration guide, and `--help` output are in Chinese);
- A written API freeze and compatibility policy for 1.0.

The designer is positioned as the **developer's trust surface for processes** (inspect / adjust /
simulate), distributed as source and adapted by each host; publishing belongs to the CI/CD pipeline.

## License

[MIT](LICENSE)
