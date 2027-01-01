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
的流程。仓库里同时提供了一份给 coding agent 用的 [Skill](skills/procedo-integration/SKILL.md)，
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

一份定义包含 `nodes`、`flows`，以及可选的 `variables`、入参/出参契约、调用方式声明。
下面是 [examples/04_expense_claim.json](examples/04_expense_claim.json) 精简后的版本，
包含按金额分流和两人会签：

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
  （`'u_manager'`），而 `initiator` 是引擎注入的保留变量，代表发起人。
- 所有表达式位置统一用 CEL：连线条件、取人、会签出口、超时改派、变量映射都是同一套语法。
  支持的位点里可以用 `initiator`、`now`、`prev_task`、`instance.*` 和 `node("code")`。
- `reject_target` 指定驳回后回到哪个节点，并重新生成原办理人的待办。
- 分支没有用 BPMN 网关概念，只有三样东西：`branch` 节点配 `first_match` / `all_match`、
  多条无条件出边（并行）、多入边节点上的 `advance_policy: any | all`（任一到达 / 全部到齐）。

字段全集见[流程定义手册](docs/manual/03-definition.md)。在源码目录下运行
`procedo graph examples/04_expense_claim.json` 可以把定义导出成 Mermaid 图。

## 内置节点

| kind | 作用 | 说明 |
|---|---|---|
| `start` | 流程起点 | 支持 `start_on_message`，由外部消息触发启动 |
| `end` | 流程终点 | 结束实例，并按可选的 `response` 映射计算返回结果 |
| `user_task` | 人工审批 | 认领、会签、超时、候选池等，见下一节 |
| `service_task` | 外部动作 | 执行宿主注册的 Python handler；支持可选的 `on_error` |
| `branch` | 条件分支 | `route_mode` 为 `first_match` 或 `all_match` |
| `cc_task` | 传阅 | 生成只读传阅项，不计入审批票 |
| `call_activity` | 子流程 | 版本绑定（`latest` / `deployment`），按人或按数据项的多实例 |
| `wait` | 等待 | 等一条消息、等一段时间，或两者竞速先到先走 |
| `assign` | 变量赋值 | 进入节点时按「变量名 → CEL 表达式」写入变量 |

多实例子流程可以按名单或按数据集合（`items`）起多个子实例，结果按下标对齐聚合
（`collect`），也可以用 CEL 的 `completion` 公式提前收工。`service_task` 和
`call_activity` 支持 `on_error`（`fail` / `continue` / 走出错连线）：被接住的错误会记成
`node_error_handled` 事件，不会挂起实例、不落故障单。

## 任务动作、超时与审计

每个任务可执行哪些动作由服务端按「状态 × 任务类型 × 认领状态」算好，随 `available_actions`
一起返回。前端和 AI 直接读这个列表，不需要各自维护一套状态判断。

- 取人与认领：支持指定人、CEL 公式取人、候选池（`role:` / `org:` 引用经组织目录解析）。
  `list_tasks` 支持查「某人可认领的待办」。单人节点如果没有声明 `multi_instance` 却解析出
  多个人，会直接报错挂起，而不是悄悄并发派单。
- 驳回、转办、协办、咨询：驳回回到 `reject_target`，不会把参与者名单越滚越大。转办后
  票由被转办人投。协办不占票，随主任务一起办结。咨询期间主任务动作会被挂起，等所有
  被咨询人回复后由原办理人拍板。
- 加签与撤回：加签人各占一票。已办人可撤回自己的已办票；历史只追加 `withdrawn` 记录
  不删行，下游令牌取消并在再次到达时重跑，外部副作用由宿主通过 outbox 事件补偿
  （`on_withdraw` 钩子失败不会阻断撤回）。
- 会签出口：用 CEL 布尔公式写，可读 `task.approve_count`、`task.reject_count`、
  `task.item_count`；不写时默认两侧各自全票才算达成。并行与串行会签都支持。
- 超时：任务可配多级 `deadlines`（按自然分钟计），动作有 `notify`、`reassign`、
  `escalate`、`auto_approve`、`auto_reject`，也支持实例级总时限。超时 Job 用 CAS
  原子认领，多副本同时跑调度不会重复执行。
- 留痕：全部 48 种领域事件经事务性 outbox 落表，消费方按游标拉取、按事件 ID 幂等去重。
  除此之外，`wf_route_decision` 单独记录每次路由逐条条件边的求值结果、最终选中哪条
  以及当时的事实快照；`wf_variable_history` 记录每次变量修改的修改人、时间和前后值。
  这些都能通过 `engine.history` 和 REST 接口查出来。

## 版本与模拟

`deploy` 就是发布：校验通过后立即生效。发布时引擎会把新定义和线上版本对比，给出
major/revision 判定和命中的破坏性规则清单（入参契约收紧、节点删除或改类型、连线拓扑
变化等）。内容完全相同的重复部署幂等去重；已发布版本不可改，在跑实例始终钉在它启动时的
版本快照上。`retire` 停止发起新实例但允许在跑实例走完；`procedo drift` 用来在 CI 里
核对 git 里的定义和库里的版本是否一致。

发布前可以先做两类验证，都不碰生产数据：

- 整图模拟：在隔离环境里真跑草稿，用 `decisions` 指定各人工节点怎么处理、`stubs` 指定
  外部服务返回值、`waits` 指定等待结果、`clock` 指定虚拟时钟。模拟不向 outbox 发事件，
  也不建定时任务；`service_task` 一律走桩。MCP 上的 `dry_run` 只做路线条件预演（传入一组
  变量试算走哪条边、不起实例），`anticipate_task` 预演单步会签投票结果。
- 场景回归：用脚本写办理步骤（`act`、`wait`、推进时钟）和断言，同一份脚本可以在
  pytest、`procedo scenario run` 命令行和设计器里跑。改完流程后拿旧场景再跑一遍，
  就能看出哪些路径的结论变了。

## MCP 与 CLI

MCP 21 个工具的契约核在 wheel 内（`procedo.contrib.mcp`，零 mcp SDK 依赖）；stdio 传输壳是
参考脚本 `examples/mcp/server.py`（随源码与 sdist 分发，需自装 `pip install "mcp>=1.10.1,<2"`）。
在源码目录或解包后的 sdist 根目录启动：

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

CLI 子命令包括无代码演示（`procedo demo`、`procedo demo-full`）、发布（`deploy`）、
实例与变量运维（`instance vars`、`vars-set`、`var-history`）、消息查询（`message waiting`）、
候选任务查询（`task claimable`）、场景脚本执行（`scenario run`）、导出 Mermaid
（`graph`）和独立超时 worker（`tick`）。完整参数见 `procedo --help`（帮助文本目前为中文）。

## 配合 coding agent 使用

如果你正在用 coding agent 写应用，仓库里备好了几份可以直接给它读或拷走改的资产：

- [skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md)：接入引导——
  先读宿主、跟用户用业务话对齐流程、用现成资产（`examples/`、`procedo.contrib`、脚手架）
  把第一单跑起来、逐项长出会签/分流/驳回/超时，最后用场景脚本验收；技术细节在 `docs/manual/`。
- [llms.txt](llms.txt)：给模型看的文档与扩展点索引。
- [examples/todo_center/](examples/todo_center/)：可挂载的待办中心参考实现（发起、待办、
  办理、证据页）——H 宿主组装文件 + 同字节 E 待办路由模块 + `static/todo-center/` 外置页面；
  默认脚手架模板的主应用也已内置这套页面。
- [scaffold/](scaffold/)：宿主应用脚手架，用来快速起一个新工程。

用法很简单：把仓库交给 agent（或让它 clone 到本地），直接说需求，例如「用 procedo 给这个
应用加报销审批：金额超过 5000 走财务复核，驳回退回发起人，先读 skills/procedo-integration/SKILL.md」。

非 Python 技术栈的应用走 REST 接入。注意 Skill、参考实现和设计器源码随仓库与 sdist 分发，
不在 `pip install procedo` 的 wheel 目录里。如果只用 pip 装了包，可以执行
`procedo assets fetch --dest ./procedo-assets`，把与已装引擎版本一致的源码资产解包到本地。

## 流程设计器

仓库里的 `designer/` 是一个基于 React Flow 的流程设计器：查看和编辑节点属性、对比草稿
与已发布版本、跑整图模拟与场景回归，也能查看实例的时间线、路由决策和变量历史。嵌入宿主时
默认是只读模式，编辑能力主要面向开发环境。

设计器以源码形式分发，方便拷走按自己的 UI 体系改。它的后端读本地目录里的流程 JSON，
引擎跑在内存库上，不会碰你的业务库。

```bash
# 在源码目录下运行（设计器后端参考工程：examples/web/）
PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app --port 8901
cd designer && npm install && npm run dev   # http://localhost:5173
```

嵌入方式与构建说明见 [designer/README.md](designer/README.md)。

## 配置与安全边界

常用环境变量（主要作用于独立运行的进程）：

- `PROCEDO_DB`：REST、MCP 和 Alembic 使用的数据库文件路径或 SQLAlchemy 连接串。
  CLI 不读这个变量，给 CLI 传数据库要用 `--db` 参数。
- `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL`：是否在 REST / web 进程内开启内置超时调度器
  及其轮询间隔。也可以单独跑 `procedo tick` 进程。
- `PROCEDO_ORG`：组织/角色/委托 YAML 文件路径。配置后会自动注册组织取人词汇。
- `PROCEDO_SETUP`：`module_name` 格式，让独立进程导入宿主钩子（自定义节点行为、组织目录、
  表达式函数、service_task handler）。
- `PROCEDO_VOCABULARY`：`module:factory` 格式，只用来注册额外的表达式函数。
- `PROCEDO_DEFINITIONS_DIR`：设计器读取的流程 JSON 目录。
- `PROCEDO_CORS_ORIGINS`：允许的跨域来源，默认关闭 CORS。

建表和升级用 `alembic upgrade head`。单机部署用 WAL 模式的文件 SQLite 即可（写命令有
乐观锁保护，超时 Job 用 CAS 认领）；多机多副本部署建议用 PostgreSQL。

引擎本身不做登录鉴权，也不判断操作人有没有权限。每次写操作都要求传 `actor` 并记进
`acted_by`，但「这个人是不是他自称的身份、能不能办这一步」需要宿主的身份和权限系统
把关。走 REST 接入时，`X-Procedo-Actor` 请求头必须由你的网关设置或校验，不能直接采信
客户端传来的值。详见 [docs/integration.md](docs/integration.md)。

## 不做什么

- 不做用户认证和权限控制，这部分归宿主系统。
- 不是 BPMN 引擎，不解析 BPMN XML，也不用网关那一套术语。
- 不提供开箱即用的终端用户界面产品。给的是单文件待办参考实现和设计器源码，需要自己拷改。
- 不做 webhook 事件推送。事件写进 outbox 表，由消费方拉取（Python 消费端或 REST 分页接口）。
- 扩展代码只能用 Python 写。自定义节点行为、service_task handler、组织目录和表达式函数
  都是 Python 回调；非 Python 应用可以走 REST 调引擎，但自定义业务逻辑得跑在 Python 侧。

## 架构与项目状态

内核只通过一个公开模块 `procedo.api` 对外。宿主代码、CLI 以及官方接入面（MCP 工具
契约核、REST `/v2` 与设计器参考工程）都只准 import `procedo.api`，不能直接引内部
子模块。这条纪律由 import-linter 契约和静态扫描测试共同守卫。

```
宿主应用 / CLI / REST /v2 / MCP / 设计器 web
        │  只准 import procedo.api（107 符号冻结）
procedo.api — 公开门面
        │
内核：definitions · runtime · expr(CEL) · engine · tasks · events · participants · jobs
        │
SQLAlchemy 2（SQLite / PostgreSQL）+ Alembic
```

节点行为通过 `NodeRegistry` 按 `kind` 分发到对应的 `NodeBehavior`，引擎核心没有
`if kind == ...` 这类按节点类型写的分支。要加一种自定义节点，写一个 `FlowNode` 子类
（声明字段）和一个 `NodeBehavior` 子类（写进入/完成逻辑）注册进去即可，见
[扩展手册](docs/manual/10-extend.md)。

当前版本 0.6.0（pre-1.0，Beta 阶段）。内核语义和 `procedo.api` 公开面有快照测试保护，
但 1.0 之前的次版本仍可能带不兼容调整。默认测试套件包含单元、语义、构造矩阵、并发竞态
和黑盒测试；提交要求 pytest、`mypy --strict`、ruff 和 import 契约检查全绿。

## 文档

| 文档 | 内容 |
|---|---|
| [内核手册](docs/manual/README.md) | 从入门、概念、定义、发布、CEL、任务、实例、异步、观测到扩展、部署、FAQ 和周边资产 |
| [API 参考](docs/API.md) | Python 门面各服务的方法与签名 |
| [集成与部署指南](docs/integration.md) | 表结构、调度、并发模型、运维与安全说明 |
| [产品文档地图](docs/product/README.md) | 范围权威 spec 与设计稿 |
| [示例索引](examples/README.md) | 流程模板、场景脚本、演练脚本和参考应用 |
| [AGENTS.md](AGENTS.md) | 工程约定与开发命令（给人和 coding agent 看） |

## License

[MIT](LICENSE)
