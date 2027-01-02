<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-lockup-white.svg">
  <img src="docs/assets/logo-lockup.svg" alt="procedo logo" width="300">
</picture>

[English](README.md) · **简体中文**

# procedo

</div>

procedo 是一个 Python 流程引擎。业务流程用 JSON 有向图和 CEL 条件来描述；引擎负责生成待办、
按条件选路、统计会签票、处理驳回与超时，并记录每一次判断的依据。它可以作为库嵌进
Python 进程，也可以独立部署成 REST `/v2` 服务或 MCP 服务（MCP 21 个工具）。

它主要面向审批类业务——报销、采购、请假、变更申请这类「谁批、按什么条件流转、超时怎么办」
的流程。仓库里同时提供了一份给 coding agent 用的 [Skill](skills/approval-workflow/SKILL.md)，
让 AI 编码助手读完后能直接生成流程定义并接进应用（见[配合 coding agent 使用](#配合-coding-agent-使用)）。

[内核手册](docs/manual/README.md) · [API 参考](docs/API.md) · [集成与部署指南](docs/integration.md) · [更新日志](CHANGELOG.md)

Python 3.11+ · SQLite / PostgreSQL · MIT License

## 截图

**流程设计器**——React Flow 画布：注册表驱动的节点面板、按 schema 生成的属性表单、服务端实时校验闭环。图中示例为 `04_expense_claim.json`（金额分流 + 会签 + 驳回回退）：

<img src="docs/assets/screenshots/designer-canvas.png" alt="流程设计器画布" width="100%">

发布前在草稿上做路由预演 / 完整模拟，以及场景回归（与 CI 里 `procedo scenario run` 跑同一份脚本文件）：

<img src="docs/assets/screenshots/designer-simulate.png" alt="设计器完整模拟结果" width="380"> <img src="docs/assets/screenshots/designer-scenario.png" alt="设计器场景回归" width="560">

**待办中心**——审批参考应用（`examples/todo_center/`，也是脚手架默认模板）：按服务端 `available_actions` 渲染的待办、流程 Steps 与引擎证据：

<img src="docs/assets/screenshots/todo-center.png" alt="待办中心" width="100%">

<img src="docs/assets/screenshots/todo-center-detail.png" alt="报销单详情与引擎证据" width="100%">

<img src="docs/assets/screenshots/todo-center-mobile.png" alt="待办中心移动端" width="300">

## 快速开始

### 安装

```bash
pip install procedo                  # 或 uv add procedo（引擎内核 + CLI，7 个核心依赖）
pip install "procedo[jobs]"          # 可选：APScheduler 后台定时轮询
pip install "procedo[migrations]"    # 可选：生产库结构演进用的 Alembic
pip install "procedo[conformance]"   # 可选：宿主契约测试套件（含 fastapi）
pip install "procedo[callers]"       # 可选：预置 http_request 调用器例子所需的 httpx
```

PyPI 的 wheel 只含引擎内核、`procedo` 命令行、hostkit 助手、conformance 契约套件和 21 个 MCP
工具契约核（`procedo.contrib.mcp`，不依赖 mcp SDK）。核心依赖**不含** FastAPI、uvicorn、MCP SDK、
APScheduler、Alembic。REST `/v2` 服务、设计器后端、MCP stdio 壳、数据库版组织目录和待办中心均为
**参考示例工程**，随源码仓库与 sdist 分发（`procedo assets fetch --dest ./procedo-src` 可取回），
供拷进项目按自己的 Web 框架与鉴权改造。Skill 文件、示例流程 JSON 和文档也不装进 wheel。

### 嵌入 Python 应用

下面这段代码装完包就能直接跑，默认用内存 SQLite，不需要额外配置：

```python
from procedo.api import ProcessEngine, create_registry, load_definition

# 流程定义就是普通 JSON。注意取人表达式是 CEL，字符串字面量要加引号。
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

engine = ProcessEngine()  # 内存库；传 EngineConfig(db_file=...) 可落盘持久化
engine.repository.deploy(definition)  # 校验并发布一步完成

instance_id = engine.runtime.start_process(
    "expense_claim", start_user="u_zhang", variables={"amount": 8000}
)

# 每条待办自带 available_actions；每次操作都必须带 actor（办理人）。
while tasks := engine.task.list_tasks(instance_id=instance_id):
    for task in tasks:
        if "complete" in task.available_actions:
            engine.task.complete(task.id, actor=task.assignee, comment="Approved")

print(engine.runtime.get_instance(instance_id).state)  # completed
engine.close()
```

金额大于 5000 的单会走到财务复核，其余直接结束。如果流程里没有任何人工节点，想一次调用
跑完并直接拿结果，或者要切到文件 SQLite / PostgreSQL，见手册的
[入门章节](docs/manual/01-getting-started.md)和[部署章节](docs/manual/11-deploy.md)。

### 独立服务运行

先把流程定义部署进数据库，再让 HTTP 服务连同一个数据库文件：

```bash
# REST /v2 是参考示例（examples/rest/），不在 wheel 内。
# 脱离本仓库开发环境运行：pip install fastapi "uvicorn[standard]"；内置轮询另装 "procedo[jobs]"
# （未装时示例降级为告警启动、HTTP 照跑，超时任务可跑 procedo tick 或设 PROCEDO_JOBS=off）：
# 在源码目录或解包后的 sdist 根目录执行（procedo assets fetch 解包后进入其根目录）：
procedo deploy examples/01_simple_approval.json --db /tmp/procedo.db
PROCEDO_DB=/tmp/procedo.db uv run uvicorn examples.rest.app:app --port 8900
```

另开一个终端发起一笔实例：

```bash
curl -X POST http://localhost:8900/v2/instances \
  -H "Content-Type: application/json" -H "X-Procedo-Actor: u_zhang" \
  -d '{"code": "simple_approval", "start_user": "u_zhang", "variables": {"amount": 500}}'
```

也可以直接用 HTTP 部署定义：`POST /v2/definitions/deploy`，请求体为 `{"spec": <定义 JSON>}`。
如果已有 FastAPI 应用，也可以把 `/v2` 挂进去共用引擎实例：

```python
from fastapi import FastAPI
from procedo.api import EngineConfig, ProcessEngine
from examples.rest import register_rest_routes  # 建议把 examples/rest/ 拷进项目后改路由与鉴权

app = FastAPI()
engine = ProcessEngine(EngineConfig(db_file="procedo.db"))
register_rest_routes(app, engine)
```

发起时在请求体里加 `"sync": true`，纯自动节点流程可以一次请求跑完：跑完返回 `200` 和结果
信封，没跑完返回 `202` 继续异步执行。结果也可通过 `GET /v2/instances/{id}/result` 查询。

## 流程定义

一份定义包含 `nodes` 和 `flows`，以及可选的 `variables`（流程字段声明）、`input`（输入参数校验契约）和 `response`（结束时返回的结果映射）。下面是 [examples/04_expense_claim.json](examples/04_expense_claim.json) 精简后的版本，包含按金额分流和两人会签：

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

几点语法说明：

- `assignee` / `assignees` 里写的是 CEL 表达式，所以具体人名 ID 要写成字符串字面量
  （`'u_manager'`），而 `initiator` 是引擎注入的保留变量，代表发起人 id（字符串）。
- 所有表达式位置统一用 CEL：连线条件、取人、会签出口、超时改派、变量映射都是同一套语法。
  保留标识符在各自允许的位点可用：`initiator`、`now`、`instance.*` 全 13 个表达式位点可用，
  `prev_task` 只在其 7 个允许位点可用（条件、取人、响应、赋值、等待关联键、出错条件、出错映射），
  `node("code")` 可用在条件、取人、响应、赋值、等待关联键、出错条件、出错映射这 7 个位点（具体见[表达式手册](docs/manual/05-expression.md)）。
- `reject_target` 指定驳回后回到哪个节点：没配它时默认退回本令牌走过的前一个节点；三者皆无（无显式目标、无节点 `reject_target`、令牌无前序来源）时干净报错拒绝，不会把流程卡挂。目标节点按最近一轮有效审批表决的办理人重建待办（复活的是新任务行、原已办历史不删改）。
- 分支没有用 BPMN 网关概念，只有三样东西：`branch` 节点配 `first_match` / `all_match`、
  多条无条件出边（并行）、多入边节点上的 `advance_policy: any | all`（任一到达 / 全部到齐）。

字段全集见[流程定义手册](docs/manual/03-definition.md)。在源码目录下运行
`procedo graph examples/04_expense_claim.json` 可以把定义导出成 Mermaid 图。

## 内置节点

| kind | 作用 | 说明 |
|---|---|---|
| `start` | 流程起点 | 支持 `start_on_message`，由外部消息触发启动 |
| `end` | 流程终点 | 结束实例，并按可选的 `response` 映射计算返回结果（不写也有默认 `success` 结果） |
| `user_task` | 人工审批 | 认领、会签、超时、候选池等，见下一节 |
| `service_task` | 外部动作 | 执行宿主注册的 Python handler；支持可选 `retry`（节点内当场重试）和 `on_error` |
| `branch` | 条件分支 | `route_mode` 为 `first_match` 或 `all_match`（非 branch 节点多条 `is_default` 默认边若同时命中会一起激活，分支出口请集中用 branch 节点） |
| `cc_task` | 传阅 | 生成只读传阅项，不计入审批票（`/m` 与桌面待办中心均支持传阅与已知悉） |
| `call_activity` | 子流程 | 用 `wait_for_completion` 与 `independent` 两个属性控制同步/异步与生命周期绑定 |
| `wait` | 等待 | 等一条消息、等一段时间，或两者先到先走 |
| `assign` | 变量赋值 | 进入节点时按「变量名 → CEL 表达式」写入变量 |

子流程 `call_activity` 两个属性说人话：

- `wait_for_completion`（默认 `true`）：`true`＝等子流程办完再走下一步（同步等待）；`false`＝把子流程启动后父流程立刻往下走（异步派单）。
- `independent`（默认 `false`）：`false`＝子流程跟着父流程走（父终止/撤回/取消时会级联处理子实例）；`true`＝子流程独立存活，父流程终止或撤回不管它。
- **唯一非法组合**：`wait_for_completion: false` 且 `independent: false`（不等结果、又不跟父流程绑定生命周期，会产生没人管的孤儿后台分支）——部署期直接报错拒绝。旧的 `is_synchronous` 字段已删除，若误写会在部署校验时报错提示改名。

多实例节点（会签或多实例子流程）的 `multi_instance` 支持并行与串行：子流程可按名单或数据集合（`items`）起多个子实例，结果按下标对齐聚合（`collect`），也可以用 `completion` 公式按 `child_total` / `child_completed` / `child_failed` 提前收工（注意 `child_completed` 只数子实例状态 `completed`，`child_failed` 数 `terminated`/`cancelled`/`failed`——提前收工时被取消的子实例会归入后者）。
`service_task` 和 `call_activity` 支持 `on_error`（`fail` / `continue` / 走出错连线）：被声明式 `on_error` 接住的错误会记成 `node_error_handled` 事件，不会挂起实例、不落故障单；**未声明 `on_error` 或 `on_error` 自身没接住的技术故障才会回滚命令并挂起实例、生成故障单**。

## 任务动作、超时与审计

每个任务可执行哪些动作由服务端按「状态 × 任务类型 × 认领状态」算好，随 `available_actions`
一起返回。前端和 AI 直接读这个列表，不需要各自维护一套状态判断。

- 取人与认领：支持指定人、CEL 公式取人、候选池（`role:` / `org:` 引用经组织目录解析）。
  `list_tasks` 支持查「某人可认领的待办」。单人节点（未开 `multi_instance`）如果 `assignee` 解析出多个人，会直接报错挂起，而不是悄悄并发派单。
- 驳回、转办、协办、咨询：驳回回到目标节点时，会取消当前实例内其他还没完结的令牌（包括并行分支上的兄弟令牌——这是当前实现的真实语义，配置跨分支驳回时需知悉）；复活节点按最近一轮办理人生成新待办，不会把参与者名单越滚越大。转办后票由被转办人投（转办行记 `outcome="transfer"`，新任务另有承办行）；协办不占票；咨询期间主任务动作会被拦截挂起（不改任务 state），等被咨询人回复后原办理人继续拍板。
- 加签与撤回：加签人各占一票。已办人可撤回自己的已办票；历史只追加 `outcome="withdrawn"` 操作行不删原行，下游令牌取消并在再次到达时按重建策略重跑，外部副作用由宿主通过 outbox 事件补偿（`on_withdraw` 钩子失败不会阻断撤回）。
- 会签出口：用 CEL 布尔公式写，可读 `task.approve_count`、`task.disapprove_count`（**驳回票计数字段叫 `disapprove_count`，不是 `reject_count`**）和 `task.item_count`；配了 `multi_instance` 但未写公式时，同意和否决两侧默认都需全员全票；没配 `multi_instance` 的普通节点则是 1 票驳回（`disapprove_count >= 1`）即触发驳回回退。并行与串行会签都支持。
- 超时：任务可配多级 `deadlines`（按自然分钟计），动作有 `notify`、`reassign`、`escalate`、`auto_approve`、`auto_reject`，也支持实例级总时限。超时 Job 用 CAS 原子认领（条件 UPDATE），同一轮调度多副本同时跑只有一个副本执行；暂停实例期间到期的超时在恢复时会顺延 `due_at`。
- 留痕：全部 48 种领域事件写入事务性 outbox 表（配套 `history_level` 过滤），消费方按 `(occurred_at, id)` 顺序拉取未投递事件、按事件 id 做业务落库幂等（至少一次投递，重发与多副本重复不可避免，见[观测与集成手册](docs/manual/09-observe.md)）。除此之外，`wf_route_decision` 单独记录每次路由逐条条件边的求值结果、最终选中哪条以及当时的事实快照；`wf_variable_history` 记录每次变量修改的修改人、来源和前后值。这些都能通过 `engine.history` 和 REST 接口查出来。

## 版本与模拟

`deploy` 就是发布：校验通过后立即生效。发布时引擎会把新定义和线上版本对比，给出
major/revision 判定和命中的破坏性规则清单（入参契约收紧、节点删除或改类型、连线拓扑
变化等）。内容完全相同的重复部署幂等去重；已发布版本不可改，在跑实例始终钉在它启动时的
版本快照上。`retire` 停止发起新实例但允许在跑实例走完；`procedo drift` 用来在 CI 里
核对 git 里的定义和库里的版本是否一致。

发布前可以先做两类验证，都不碰真实业务运行：

- 整图模拟（`engine.runtime.simulate(code, spec=草稿定义字典, controls=...)`；`code` 仍需传定义编码，`spec` 只收定义字典、传了就不查库直接按草稿模拟）：
  按初始变量真算条件边，人工任务按 `decisions`（不给则机器人默认通过）走真实任务动作逻辑，`stubs` 指定 `service_task` 返回值（**不执行真实 handler**），`waits` 指定等待结果，`clock` 指定虚拟时钟。
  **副作用边界**：模拟实例和相关任务/已办行确实会写进引擎所在数据库，但实例行带 `simulated=True` 标记，`list_tasks` / 分页待办 / 已办列表等日常业务查询默认把它们过滤掉；模拟**不发真实 outbox 事件、不建真实 Job、不产生真实故障单**，跑完也不会自动删除库里的模拟行（查报告、按实例 id 查审计都能看）。
  如果只想静态试算一组变量会走哪几条边、不起任何实例和表行，用纯条件试算 `simulate_route`（MCP 工具 `dry_run`）；`anticipate_task` 则预演单步会签投票结果。
- 场景回归：场景 JSON 的 `steps` 支持三种步——任务步 `{"node": "...", "action": "complete", "by": "..."}`、等待步 `{"wait": "等待节点编码", "result": "matched", "payload": {...}}`、推钟步 `{"clock": {"advance_minutes": 2880}}`（或 `advance_to_next_event`）。场景跑在 `simulated=True` 模拟实例上，顶层 `controls` 里不支持 `decisions`/`clock`（写了会报错，需写进 `steps`）。同一份场景脚本可以在 pytest、`procedo scenario run` 命令行和设计器里跑。

## MCP 与 CLI

MCP 21 个工具的契约核在 wheel 内（`procedo.contrib.mcp`，零 mcp SDK 依赖）；stdio 传输壳是
参考脚本 `examples/mcp/server.py`（随源码与 sdist 分发，需自装 `pip install "mcp>=1.10.1,<2"`）。
在源码目录或解包后的 sdist 根目录启动（独立进程读 `PROCEDO_DB` / `PROCEDO_ORG` 环境变量）：

```bash
uv run python -m examples.mcp.server   # 或装好 mcp 后 python -m examples.mcp.server
```

MCP 工具与 Python API 调用同一个内核、同一套任务动作，调用时同样记录 `actor` 归因：

<details>
<summary>全部 21 个工具清单</summary>

- 定义：`deploy`、`validate_spec`、`definition_drift`、`list_definitions`
- 实例：`start_instance`、`query_instance`、`pause_instance`、`resume_instance`、`cancel_instance`、`terminate_instance`、`signal_instance`、`update_instance_variables`
- 消息与故障：`publish_message`、`resolve_incident`、`list_incidents`
- 任务：`list_my_tasks`、`claim_task`、`complete_task`、`reject_task`
- 预演：`dry_run`、`anticipate_task`（`anticipate_task` 只读预演这一票投下去会不会触发会签出口，不实际提交）

</details>

CLI 顶层命令共 **18 个**：`demo`、`demo-full`、`walkthrough`、`init`、`graph`、`tick`、`retire`、`purge`、`drift`、`validate`、`deploy`、`instance`、`message`、`task`、`scenario`、`conformance`、`scaffold`、`assets`（含帮助分组，可用 `procedo --help` 查看）。常用操作：
演示（`demo` / `demo-full`）、校验与发布（`validate` / `deploy`）、实例运维（`instance start`〔支持 `--sync`〕/ `instance result` / `instance vars` / `vars-set` / `var-history`）、待办查询（`task claimable` / `task list`）、消息查询（`message waiting`）、场景回归（`scenario run`）、Mermaid 导出（`graph`）、超时调度（`tick`）和脚手架/资产获取（`scaffold` / `assets fetch`）。操作数据库的命令默认连**当前目录 `procedo.db`**，需用 `--db` 显式指定（CLI 不读 `PROCEDO_DB`）。帮助文本目前为中文。

## 配合 coding agent 使用

如果你正在用 coding agent 写应用，仓库里备好了几份可以直接给它读或拷走改的资产：

- [skills/approval-workflow/SKILL.md](skills/approval-workflow/SKILL.md)：接入引导——
  先读宿主、跟用户用业务话对齐流程与组织架构、用现成资产（`examples/`、`procedo.contrib`、脚手架）
  把第一单跑起来、再按需扩展会签/分流/驳回/超时，最后用场景脚本验收；技术细节在 `docs/manual/`。
- [llms.txt](llms.txt)：给模型看的文档与扩展点索引。
- [examples/todo_center/](examples/todo_center/)：可挂载的待办中心参考实现（发起、四视图待办/已办/我发起/抄送、办理与证据页），桌面页外还有手机端入口 `/m`。代码拆成清晰的几块：主应用 `todo_center.py`、可复用的纯 JSON 待办路由模块 `procedo_host.py`、设计器挂载辅助 `procedo_designer.py`，以及外置页面目录 `static/todo-center/`。脚手架生成的默认项目根路径 `/` 就已内置这套完整待办页面。
- [scaffold/](scaffold/)：宿主应用脚手架，用来快速起一个新工程。

用法很简单：把仓库交给 agent（或让它 clone 到本地），直接说需求，例如「用 procedo 给这个
应用加报销审批：金额超过 5000 走财务复核，驳回退回发起人，先读 skills/approval-workflow/SKILL.md」。

非 Python 技术栈的应用走 REST 接入。注意 Skill、参考实现和设计器源码随仓库与 sdist 分发，
不在 `pip install procedo` 的 wheel 目录里。如果只用 pip 装了包，可以执行
`procedo assets fetch --dest ./procedo-assets`，把与已装引擎版本一致的源码资产解包到本地。

## 流程设计器

`designer/` 首先是**可嵌入宿主系统的流程编辑器框架**（`<FlowEditor />` 核心 / 免构建 `mountProcedoDesigner`），另配可直接引入或拷改的样例壳：管理员维护流程草稿与版本的 `DefinitionManagerShell`（默认只读安全兜底，显式开编辑）、与 Agent 对话协同确认流程的 `AgentCollabPanel` / `mountAgentCollabPanel`（Python 宿主侧配 `examples/web/agent_session.py`，用 `spec + seq` 防止 Agent 晚到候选盖掉用户手改，确认后才显式发布）。`designer/` 独立启动页另带一个参考外壳（当前可见顶部模式条：**模型设计 | 流程设计**；表单设计模式方案未定，先整体隐藏、代码保留，开关 `designer/src/config.ts` 的 `FORM_DESIGN_ENABLED`）：

- **模型设计**（业务模型＝字段定义层）：字段在模型上定义一次（编码、名称、类型、默认值、必填规则；自带 4 个不可删的系统字段）。流程定义 JSON 自洽（流程变量在流程上直接编辑）；流程和表单都挂在模型下——挂模型只记归属，把模型字段带进流程变量要走流程设置里「从模型导入字段」的显式动作（打开流程不再自动对账；表单字段流向只有「模型 → 表单」，流程变量自洽、模型字段只能显式导入进流程）；模型字段的「必填」开关改动会级联重算该模型下所有表单的运行时产物并落盘。
- **表单设计**（当前隐藏）：表单属于某个业务模型（`model_code`），左侧字段面板列出模型字段；控件绑定模型字段编码，也可以点击未使用字段直接添加到画布末尾。发布可填版本备注（≤100 字），支持版本历史预览与恢复为草稿；保存时由 `compileForm` 编译出运行时产物 `input`（JSON Schema）+ `form_layout`，后端通过 `GET /api/forms/{code}/runtime` 提供给宿主表单渲染器（如待办中心的 PUIForm）消费。隐藏期间 `src/form/` 与后端 `/api/forms` 原样保留。
- **流程设计**：React Flow 画布查看和编辑节点属性、对比草稿与已发布版本、跑整图模拟与场景回归，也能查看实例的时间线、路由决策和变量历史。节点可通过 `properties.form` 绑定表单编码（外壳注入的 `FormBindingCard` 支持下拉选、一键新建、跳表单设计；独立外壳在表单设计隐藏时该卡不显示），流程挂在业务模型上（关联关系记录在**模型记录的 `flows` 数组**里，不是写在流程根字段）。嵌入宿主时默认只读。

设计器以源码形式分发，方便拷走按自己的 UI 体系改。它的后端（`examples/web/`）以本地目录 JSON 文件作为定义/模型/表单的事实源（目录下 `models/`、`forms/` 等子目录），流程图试跑用进程内内存库，**故意不读 `PROCEDO_DB`**、不碰你的生产业务库。

```bash
# 在源码目录下运行（设计器后端参考工程：examples/web/）
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml uv run uvicorn examples.web.app:app --port 8901
cd designer && npm ci && npm run dev   # http://localhost:5173（Vite 只监听 IPv6 ::1，用 localhost 访问）
```

嵌入方式（子应用挂载、dist-lib 产物）与构建说明见 [designer/README.md](designer/README.md)。

## 配置与安全边界

常用环境变量（只作用于读取它们的外围独立进程；**嵌入式 `ProcessEngine` 本身不读环境变量**，改用 `EngineConfig`）：

- `PROCEDO_DB`：数据库文件路径或 SQLAlchemy 连接串，作用于 REST 独立进程、MCP stdio 示例进程和 Alembic。CLI 不读它（用 `--db`），嵌入式引擎不读它（用 `EngineConfig`），设计器 web 进程**故意忽略它**（试跑痕迹要落盘请用 `PROCEDO_DESIGNER_DB` 指向专用临时库）。
- `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL`：是否在内置进程里开启超时后台调度及其轮询间隔（秒）。默认值**因进程而异**：REST 示例默认开启（`PROCEDO_JOBS=off` 关闭），设计器 web 示例默认关闭（`PROCEDO_JOBS=on` 开启）。也可以不跑后台线程，单独用 cron/systemd 周期调 `procedo tick --db ...`。
- `PROCEDO_ORG`：组织/角色/委托 YAML 文件路径，作用于 `assemble_engine` 装配的进程（REST 等），配置后加载静态目录并自动注册组织取人词汇（`manager_of` 等）。
- `PROCEDO_SETUP`：模块名，让独立进程导入宿主钩子（`setup.py` 风格四钩子：自定义节点 `nodes`、组织目录 `org`、表达式函数 `vocabulary`、`service_task` handler `handlers`），被 `web` / `rest` / `mcp` 示例统一装配。
- `PROCEDO_VOCABULARY`：`模块:工厂函数` 格式（如 `myapp.vocab:build`），只用来注册额外的表达式函数。词汇装配优先级：代码显式传 `expression_functions` > `PROCEDO_SETUP` 的 `vocabulary` 钩子 > `PROCEDO_VOCABULARY` > 配了 `PROCEDO_ORG` 时自动装的默认组织词汇。
- `PROCEDO_DEFINITIONS_DIR`：设计器与 REST 校验/部署参考面读取的流程/模型/表单 JSON 目录。
- `PROCEDO_CORS_ORIGINS`：逗号分隔的允许跨域来源，默认不开启 CORS 中间件。

建表和升级用 `alembic upgrade head`（当前单 head `0013_instance_independent`，共 15 张 `wf_*` 表）。单机部署用 WAL 模式的文件 SQLite 即可；多机多副本部署建议用 PostgreSQL（连接串配 `postgresql+psycopg://...`）。

引擎本身不做登录鉴权，也不判断操作人有没有权限。每次写操作都要求传 `actor` 并记进
`acted_by`，但「这个人是不是他自称的身份、能不能办这一步」需要宿主的身份和权限系统
把关。走 REST 接入时，`X-Procedo-Actor` 请求头必须由你的网关设置或校验，不能直接采信
客户端传来的值（`examples/rest` 只读取身份头，不做权限拦截）。详见 [docs/integration.md](docs/integration.md)。

## 不做什么

- 不做用户认证和权限控制，这部分归宿主系统。
- 不是 BPMN 引擎，不解析 BPMN XML，也不用网关那一套术语。
- 不提供开箱即用的终端用户 SaaS 产品。给的是可挂载、可拷改的待办中心参考实现（纯 JSON 路由 + 桌面四视图与 `/m` 手机端外置页面）和可嵌入流程编辑器核心与管理/对话样例壳源码（独立外壳当前模型/流程设计可见，表单设计暂时隐藏）。
- 不做 webhook 事件推送。事件写进 outbox 表，由消费方拉取（Python 消费端或业务查询）。
- 扩展代码只能用 Python 写。自定义节点行为、`service_task` handler、组织目录和表达式函数都是 Python 回调；非 Python 应用可以走 REST 调引擎，但自定义业务逻辑得跑在 Python 侧。

## 架构与项目状态

内核只通过一个公开模块 `procedo.api` 对外。宿主代码、CLI 以及官方接入面（MCP 工具
契约核、REST `/v2` 与设计器参考工程）都只准 import `procedo.api`，不能直接引内部
子模块。这条纪律由 import-linter 契约和静态扫描测试共同守卫。

```
宿主应用 / CLI / REST /v2 / MCP / 设计器 web
        │  只准 import procedo.api（107 符号冻结）
procedo.api — 公开门面（API_VERSION = "3.0"）
        │
内核：definitions · runtime · expr(CEL) · engine · tasks · events · participants · jobs
        │
SQLAlchemy 2（SQLite / PostgreSQL）+ Alembic
```

节点行为通过 `NodeRegistry` 按 `kind` 分发到对应的 `NodeBehavior`，引擎核心没有
`if kind == ...` 这类按节点类型写的分支。要加一种自定义节点，写一个 `FlowNode` 子类
（声明字段）和一个 `NodeBehavior` 子类（写进入/完成逻辑）注册进去即可，见
[扩展手册](docs/manual/10-extend.md)。

当前包版本 0.6.0（pre-1.0，Beta 阶段）。内核语义和 `procedo.api` 公开面（107 个符号）有快照测试保护，
但 1.0 之前的次版本仍可能带不兼容调整。默认测试套件包含单元、语义、并发竞态和黑盒测试；提交要求 pytest、ruff、mypy（strict）和 import 契约检查全绿。逐批改动明细与未发布改动看 [CHANGELOG.md](CHANGELOG.md)。

## 文档

| 文档 | 内容 |
|---|---|
| [内核手册](docs/manual/README.md) | 从入门、概念、定义、发布、CEL、任务、实例、异步、观测到扩展、部署、FAQ 和周边资产（对照当前代码逐条核实） |
| [API 参考](docs/API.md) | `procedo.api` 门面各服务的方法与真实签名、异常对照、MCP 工具与 REST 40 个路径清单 |
| [集成与部署指南](docs/integration.md) | 15 张表结构、Alembic 迁移链与 `PROCEDO_DB` 读取方对照、调度、并发与租约边界、运维与日志接入 |
| [产品文档地图](docs/product/README.md) | 现行产品范围与历史设计稿的阅读地图（注明每篇的时效与现行替代文档） |
| [示例索引](examples/README.md) | 流程模板、场景脚本、演练脚本和参考应用 |
| [AGENTS.md](AGENTS.md) | 工程约定与开发命令（给人和 coding agent 看） |

## License

[MIT](LICENSE)
