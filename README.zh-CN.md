<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-lockup-white.svg">
  <img src="docs/assets/logo-lockup.svg" alt="procedo logo" width="300">
</picture>

[English](README.md) · **简体中文**

# procedo

**为你的应用装上流程引擎——一个 Skill：把审批需求告诉 AI 编码助手，它生成流程、接进应用、验证跑通**

你（或你的 coding agent）在生成一个应用，需要审批流：提交→经理审批→超时改派→
全程留痕。别手写状态机——把 procedo 的 Skill 交给 coding agent，它把流程定义写成
一份 JSON 并接进应用，引擎把剩下的事全部办了：生成待办、按条件选路、数会签票、
驳回回退、超时兑现、事件审计。
Python 应用直接嵌入；Node/任意栈经 REST /v2 旁挂；AI 运行时经 MCP 21 个工具操作；
集成代码走 Python 门面（[SKILL.md](skills/procedo-integration/SKILL.md) 有完整配方）。

[AI 集成技能](skills/procedo-integration/SKILL.md) · [快速开始](#快速开始) · [内核手册](docs/manual/README.md) · [API 参考](docs/API.md) · [产品文档地图](docs/product/README.md)

Python 3.11+ · SQLite / PostgreSQL · REST /v2 · MCP · MIT License

</div>

---

## 它是什么

对 coding agent 来说，procedo 首先是一个**集成 Skill**
（[skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md)）：agent 读完它，
就能把审批流生成并接进你正在开发的应用。Skill 背后是一个**可嵌入 Python 的 BPM 流程引擎**：
你把业务流程定义成一张有向图
（谁审批、条件怎么走、超时怎么办），交给它部署；之后每发起一笔业务，它就照着
图纸推进——生成待办、记录已办、按条件选路、到终点收尾，每个动作都带办理人归因，
全程可审计、可回放。

嵌入与独立部署用同一份内核：

1. **嵌入式 Python（首选）**：`ProcessEngine()` 直接嵌进宿主应用，`from procedo.api import ...` 一个入口。
2. **命令行**：无代码体验、流程发布、实例运维（`procedo demo` 起步）。
3. **独立部署**：REST /v2 与 MCP 把同一份内核包成 HTTP / AI 工具面。

扩展点都在内核之外、按需挂载，不需要改引擎：

- **REST /v2 与 MCP**（AI 工具面）——两层传输接入面，可独立部署也可挂进宿主 FastAPI；
- **找人函数、表达式函数**——经表达式函数扩展注册（`ExpressionFunctions`），
  条件、取人、会签出口等所有公式位直接可用；
- **自定义节点类型**——节点注册表加 Spec + Behavior 即可，引擎核心零改动；
- **组织目录**——目录端口对接你现有的组织/角色数据。

它**不是** BPMN 的 Python 实现，刻意不暴露「网关」这类 BPMN 词汇。分支相关的
用户词汇只有三个：

| 用户词汇 | 配置位置 | 说明 |
|---|---|---|
| **条件分支**（kind=`branch`） | 出边挂条件 | `route_mode=first_match` 命中即走 / `all_match` 命中的都走 |
| **同时进行** | 多条无条件出边 | 无需专门节点，引擎默认全部激活 |
| **开始条件**（`advance_policy`） | 多入边节点 | `any` 任一前置到达即开始（缺省，竞速并取消兄弟挂起分支）/ `all` 等全部到齐 |

## 典型场景

**AI 生成的应用，要在企业里正式上线。** coding agent 一个下午就能做出一个报销、采购或出差申请的
应用，演示没有问题。可真要上线，「谁在什么时候批的」「这笔为什么走了财务」「经理三天没办怎么办」
都得有确切答案，手写的一个 `status` 字段经不起一次审计。把这个 Skill 交给 agent：它把审批流定义好、
接进应用，再用场景脚本证明每条路都走得通——留在应用里的，是一个专业级的 BPM 引擎：会签、驳回重报、
多级超时、全程留痕。

**已经上线的应用，审批逻辑散落在代码里。** `if status == "pending_manager"` 这类判断散在十几处，
产品说一句「超过一万的单子要财务会签」，就是一个迭代的改造。换成流程定义之后，这是一份 JSON 的
改动：发布前用模拟和场景回归验证，发布后新版本只影响新发起的单，在跑的单照旧走完。

**合规或审计要的是证据，不只是结果。** 审计问的往往不是「这笔批了没有」，而是「凭什么批的」。
引擎记下每一次选路（每条条件边的公式结果）、每一次变量修改（谁、什么时候、从什么改成什么）、
每一个办理动作，可以按单完整回放，通过接口取出来当证据。

**制度会变，流程得跟着变。** 金额门槛从五千调到一万、加一级审批、给某个环节加超时改派——改完
定义，把旧场景脚本再跑一遍，结论有没有变一目了然，还能把草稿和已发布版并排对比。

**应用不是 Python 写的。** AI 编码工具生成的应用很多是 Node 或低代码平台的，嵌不进 Python 包。
让引擎作为独立服务跑着，应用通过 REST 接入：待办、办理动作、已办和事件这些审计数据都在
HTTP 接口上。

## 为什么是 procedo

- **定义是 JSON + CEL，不是 BPMN XML**——人和 AI 都能像读代码一样读、像改配置一样改、
  像跑测试一样校验；AI 生成应用时，一份 JSON 比一大段 XML 可靠得多。
- **写错了当场告诉你怎么改**——设计期校验给的是指路型错误（哪个节点、哪条连线、缺什么），
  不是运行到一半才炸。
- **引擎告诉你现在能做什么**——每个待办随行下发 `available_actions`，前端和 AI 都不用
  自己维护一张状态机。
- **每个决定都有据可查**——为什么走了这条线（逐条条件边的公式结果）、谁在什么时候把
  哪个变量从什么改成什么，全部留痕、可回放。
- **发布前能自证跑通**——整图模拟 + 场景回归脚本，AI 和人都能在上线前拿到「流程真的对」的证据。

## 边界：它不做什么

- **不做鉴权**。引擎只忠实记录「谁做了什么」；「这个人是不是真的是他、能不能办这个任务」
  由宿主的身份与权限系统把关（见下文「安全边界」）。
- **不是 BPMN 引擎**。不解析 BPMN XML，也没有网关这类词汇；定义格式只有 JSON 一种。
- **不自带终端用户界面**。没有现成的待办页产品；给的是单文件参考实现
  [examples/todo_center/](examples/todo_center/todo_center.py) 和设计器源码，照抄改造即可。
- **不主动推送事件**。领域事件落 outbox 表，由消费方拉取（Python 消费者，或 REST 分页）；
  没有 webhook 推送。
- **扩展点只讲 Python**。组织目录、表达式函数、服务节点的 handler 都是 Python 回调；
  其他语言的应用经 REST 接入，自定义节点仍要回到 Python。

## 给 AI coding agent：把 procedo 装进你生成的应用

procedo 的第一受众场景：**AI 生成应用时，把它引入当流程引擎**。为此仓库自带
一套面向 coding agent 的集成资产（人类开发者同样受用）：

- **[AI 集成技能](skills/procedo-integration/SKILL.md)**（`skills/procedo-integration/SKILL.md`）：
  装配配方（可直接抄）、定义 JSON 骨架、CEL 取人与条件四条铁律、错误处理表、待办中心
  六条契约、验收与收尾清单——每条配方都经 API 探针实跑验证。
- **[文档面](llms.txt)**：手册 12 章 + API 参考 + 集成指南，示例全部实跑验证；
  `llms.txt` 是 AI 的文档索引入口。
- **参考实现**：[examples/todo_center/](examples/todo_center/todo_center.py)——单文件待办中心
  （发起/待办/办理/证据四页动作），照抄改造即可上线。
- **自证闭环**：`procedo graph` 出 Mermaid 图、场景回归（`procedo scenario run`）
  与模拟试跑让 agent 自己证明「流程真跑通了」。

**实测**：一个对 procedo 一无所知的 coding agent（opencode + DeepSeek，只给公开
文档），从空目录到「报销审批 Web 应用」——定义、组织、后端、待办页、测试、
端到端证据——**一次通过，约 8 分钟**，全程仅 3 个 API 签名级报错（内部对打实测，过程记录本地留档）。
给 agent 的建议提示词：把仓库给它（SKILL.md 与文档随仓库分发），说
「用 procedo 做审批流」即可，剩下交给技能文件。

## 特性一览

| 领域 | 能力 |
|---|---|
| 流程定义 | JSON 单一事实源；九种内置节点（含变量赋值）；设计期校验（结构/可达性/表达式静态检查）+ 部署期引用校验 |
| 人工任务 | 认领 / 办理 / 驳回回退 / 转办 / 协办 / 咨询 / 加签 / 撤回 / 候选池；服务端下发 `available_actions` |
| 会签 | 并行/串行；出口公式（任一票、全票、严格过半、任意 CEL 布尔）；票随人走；表决行统一口径 |
| 超时 | 每任务多级 deadline，五种动作（notify / reassign / escalate / auto_approve / auto_reject）；实例级时限 |
| 等待 | wait 节点三模式合一：等消息 / 等时长 / 竞速（先到者赢，自动取消其余分支） |
| 子流程 | 同步调用 + 多实例子流程（按名单每人一个子实例，或按数据每条一个子流程，结果按下标对齐聚合，可按公式提前收工） |
| 调用与响应 | `invocation` 声明流程怎么被调用（sync / async / 缺省 auto）；`response` 映射结束那一刻返回什么；结果信封 `{outcome, code, message, data}` 落在实例上（业务失败时实例仍是 completed） |
| 出错处理 | `service_task` / `call_activity` 可声明 `on_error`（fail / continue / 走出错连线）；被接住的出错不落故障单，落 `node_error_handled` 事件与一行路由决策；模拟可注入故障 |
| 版本 | 发布不可变；major/revision 自动判定 + 破坏性变更清单（输入契约收紧、节点被删或改类型、连线拓扑变化等四类规则）；幂等去重；在途实例钉住部署时的定义快照 |
| 表达式 | CEL 单语法贯穿全部位点（条件 / 取人 / 传阅 / 会签出口 / 超时改派 / 映射）；整数与小数直接混算；函数可按需注册 |
| 审计 | 48 种领域事件 + outbox 幂等消费；路由决策逐边留痕；变量写入全留痕；已办/轨迹/令牌链查询 |
| 模拟 | 整图模拟试跑（决策扮演 / 桩返回值 / 虚拟时钟 / 等待假设）；场景回归脚本 + 断言 + 覆盖照明，CI 友好 |
| 组织 | 组织 / 角色 / 委托（时间窗）/ 候选池认领；「我可认领的待办」查询维度 |
| 开放面 | REST `/v2`（错误体/游标分页统一）+ MCP 21 个工具 + CLI；AI 与人走同一套办理动作，归因统一为 `actor` |
| 存储 | SQLite 零配置起步（内存/单文件），PostgreSQL 一行切换；Alembic 迁移；乐观锁 + Job CAS 认领支持多副本 |

## 快速开始

### 安装

```bash
pip install procedo              # PyPI 已发布 0.4.0；uv add procedo 同理
```

要从源码安装（跟主干，或参与开发）：

```bash
git clone https://github.com/joychin/procedo.git
cd procedo
uv sync                           # Python >= 3.11，uv 管理
```

注意：PyPI 包里只有引擎本体；技能文件、示例与手册都在本仓库，不随包分发。

### 30 秒体验（不写代码）

```bash
uv run procedo demo        # 示例 01：发起 → 经理审批 → 财务复核 → 结束，回放事件表
uv run procedo demo-full   # 全语义演示：条件分支 → 会签 → 驳回 → 重提 → 传阅 → 流转轨迹表
```

还有一个「流程演练台」——用剧本驱动一个真实实例逐步走查，每步打印一张步单
（路由怎么选的、变量怎么变的、发了什么事件）：

```bash
uv run procedo walkthrough examples/04_expense_claim.json --script examples/04_expense_walkthrough.json
```

### 嵌入式 Python：跑通第一个流程

下面这段不依赖仓库目录，装完包就能跑（定义直接内联；也可以用 `load_definition_file` 读文件）：

```python
from procedo.api import ProcessEngine, create_registry, load_definition

# 1. 流程定义就是一份 JSON：经理审批后按金额分流，大额走财务复核
definition = load_definition(
    {
        "code": "expense_claim",
        "variables": [{"name": "amount", "type": "number", "label": "报销金额"}],
        "nodes": [
            {"code": "start", "name": "发起", "kind": "start"},
            {"code": "manager", "name": "经理审批", "kind": "user_task", "assignee": "'u_manager'"},
            {"code": "route", "name": "金额分流", "kind": "branch", "route_mode": "first_match"},
            {"code": "finance", "name": "财务复核", "kind": "user_task", "assignee": "'u_finance'"},
            {"code": "end", "name": "结束", "kind": "end"},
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

# 2. 建引擎（零配置＝内存库，进程结束即消失）并部署：校验通过即发布
engine = ProcessEngine()
engine.repository.deploy(definition)

# 3. 发起实例
instance_id = engine.runtime.start_process(
    "expense_claim", start_user="u_zhang", variables={"amount": 8000}
)

# 4. 办理待办——每个动作都必须带办理人（actor），这是引擎的归因铁律；
#    能做什么动作由引擎随待办下发（available_actions），不用自己写状态机
while tasks := engine.task.list_tasks(instance_id=instance_id):
    for task in tasks:
        if "complete" in task.available_actions:
            engine.task.complete(task.id, actor=task.assignee, comment="同意")

# 5. 看结果与事件回放
print(engine.runtime.get_instance(instance_id).state)   # completed
for event in engine.history.events(instance_id):
    print(event.event_name, event.payload)
engine.close()
```

要持久化，把内存库换成文件或 PostgreSQL 只改构造参数（见[手册第 11 章](docs/manual/11-deploy.md)）。

### 作为独立服务运行（REST /v2）

```bash
# 1. 先把流程定义部署进库（CLI 不读 PROCEDO_DB，用 --db 指向同一个库文件）
uv run procedo deploy examples/01_simple_approval.json --db /tmp/procedo.db
# 2. 起服务：文件库 + 内置调度（超时 Job 到点自动兑现）
PROCEDO_DB=/tmp/procedo.db uv run uvicorn procedo.contrib.rest.app:app --port 8900
```

```bash
# 3. 发起一笔实例（actor 经请求头归因）
curl -X POST http://localhost:8900/v2/instances \
  -H "Content-Type: application/json" -H "X-Procedo-Actor: u_zhang" \
  -d '{"code": "simple_approval", "start_user": "u_zhang", "variables": {"amount": 500}}'
```

不经 CLI 也行：`POST /v2/definitions/deploy`（请求体 `{"spec": <流程定义 JSON>}`）
直接提交定义。要点：统一错误体 `{"error": {code, message, details}}`；游标分页；
actor 归因经 `X-Procedo-Actor` 头。

发起请求体加 `"sync": true` 即可一次调用跑到静止：没有人工节点的流程返回 `200` 并带上结果信封，
仍在跑的返回 `202`；`GET /v2/instances/{id}/result` 读已完成实例的结果信封（命令行是
`procedo instance start --sync` 与 `procedo instance result`）。

也可以不独立部署，把 `/v2` 挂进你自己的 FastAPI：

```python
from fastapi import FastAPI
from procedo.api import EngineConfig, ProcessEngine
from procedo.contrib.rest import register_rest_routes

app = FastAPI()
engine = ProcessEngine(EngineConfig(db_file="procedo.db"))   # 宿主引擎：与应用其他部分共用同一个库
register_rest_routes(app, engine)
```

### MCP：给 AI 运行时用

```bash
python -m procedo.contrib.mcp.server   # stdio 传输，MCP 21 个工具
```

工具覆盖从定义到办结的全生命周期：

- 定义：`deploy` / `validate_spec` / `definition_drift` / `list_definitions`
- 实例与消息：`start_instance` / `query_instance` / `pause_instance` / `resume_instance` /
  `cancel_instance` / `terminate_instance` / `signal_instance` / `update_instance_variables` /
  `publish_message` / `resolve_incident` / `list_incidents`
- 任务：`list_my_tasks` / `claim_task` / `complete_task` / `reject_task`
- 预判：`dry_run` / `anticipate_task`

其中 `anticipate_task` 是**只读预判**——提交前先算「这一票投下去会发生什么」，
主流引擎没有等价物，是给 AI 办理审批的差异化能力。

### 流程设计器（Web UI）

React Flow 可视化界面，定位是**流程的信任面**：检视、调整编辑、模拟测试
（路由预演 / 整图模拟 / 场景回归 / 草稿与已发布版对比）。定义从本地文件读取
（`PROCEDO_DEFINITIONS_DIR`），引擎跑在内存库——设计器进程不碰你的业务数据库。

```bash
# 后端
PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn procedo.contrib.web.app:app --port 8901
# 前端
cd designer && npm install && npm run dev    # http://localhost:5173
```

designer 按**源码分发**：`designer/` 目录就是全部源码，拷进你的应用改造（默认
只读态）；也可把设计器 API 面挂到宿主 FastAPI（`register_designer_routes`）。
详见 [designer/README.md](designer/README.md) 与 [AI 集成技能](skills/procedo-integration/SKILL.md)的「流程图怎么看」。

## 一个流程定义长什么样

摘自 [examples/04_expense_claim.json](examples/04_expense_claim.json)（金额分流 + 会签 + 驳回回退），
省略了顶层 `name` / `version` / `status` 三个字段：

```jsonc
{
  "code": "expense_claim",
  "variables": [
    { "name": "amount", "type": "number", "label": "报销金额" },
    { "name": "reason", "type": "string", "label": "报销事由" }
  ],
  "nodes": [
    { "code": "start",   "name": "发起",         "kind": "start" },
    { "code": "submit",  "name": "填写报销申请", "kind": "user_task", "assignee": "initiator" },
    { "code": "manager", "name": "部门经理审批", "kind": "user_task",
      "assignee": "'u_manager'", "reject_target": "submit" },
    { "code": "route",   "name": "金额分流",     "kind": "branch", "route_mode": "first_match" },
    { "code": "finance", "name": "财务复核",     "kind": "user_task",
      "assignee": "'u_finance'", "reject_target": "submit" },
    { "code": "cfo",     "name": "总监会签",     "kind": "user_task",
      "assignees": ["'u_alice'", "'u_bob'"],
      "multi_instance": { "mode": "parallel",
                          "approve_exit": "task.approve_count * 100 > task.item_count * 50" },
      "reject_target": "manager" },
    { "code": "notify",  "name": "结果传阅",     "kind": "cc_task", "recipients": ["initiator"] },
    { "code": "end",     "name": "结束",         "kind": "end" }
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

- 取人表达式里的 `'u_manager'` 必须带 CEL 引号（字符串字面量）；`initiator` 是引擎注入的发起人保留词。
- 会签出口是 CEL 布尔公式：`task.approve_count * 100 > task.item_count * 50`＝严格过半
  （整数乘法精确等价百分比取整语义）。
- `reject_target` 让经理驳回时把流程拉回「填写报销申请」节点，原办理人复活待办。

完整字段参考见[手册第 3 章](docs/manual/03-definition.md)；`uv run procedo graph examples/04_expense_claim.json`
直接把它导出成 Mermaid 图（贴 README/评审/任意 Markdown 页）。

## 内置节点（九种）

| kind | 用途 | 关键能力 |
|---|---|---|
| `start` | 发起 | 支持 `start_on_message` 消息启动 |
| `end` | 结束 | 终态收尾 |
| `user_task` | 人工任务 | 认领/办理/驳回/会签/加签/协办/咨询/撤回/候选池/多级超时 |
| `service_task` | 服务任务 | 宿主注册 handler 执行外部动作；未注册＝模拟可跑、真实运行故障单；可声明 `on_error`（出错忽略继续 / 走出错连线） |
| `branch` | 条件分支 | `first_match` / `all_match` 两种路由模式 |
| `cc_task` | 传阅 | 通知性任务，不占审批票 |
| `call_activity` | 子流程 | 版本绑定（latest/deployment）+ 多实例（按名单每人一实例，或按数据每条一子流程 `items`、对齐聚合、提前收工公式）；出错处理覆盖子流程启动期失败 |
| `wait` | 等待 | 等消息（关联键自动求值）/ 等时长 / 竞速，统一结果词汇 `wait.*` |
| `assign` | 变量赋值 | 进入即按「变量名 → CEL 表达式」写入变量，简单计算不必写 Python |

## 人工任务的完整动词面

审批场景是 procedo 的主场，任务动作在服务端按 `(状态 × 任务类型 × 认领态)` 声明，
`available_actions` 随任务下发——前端和 AI 拿到任务就知道能做什么：

- **认领制**：任务可配候选池（人/角色/部门），候选待办有专门的「我可认领」查询维度；
- **驳回**：可回退到指定节点并复活原办理人（多轮驳回名单不膨胀）；
- **转办**：票随人走，被转办人完成计一票，转办人不留「已参与」；
- **加签/协办/咨询**：加签人各占一票；协办不占票、随主任务同事务收口；咨询＝先收意见、
  原办理人最后拍板，意见未收齐主任务全动作拦截；
- **撤回**：本人已同意的审批票可撤回（一票一撤、追加留痕），流程回到本人节点重办，
  下游按重跑语义处理——**非直线路径**，外部系统补偿需自行幂等（优先 outbox 消费者）；
- **超时**：每任务可挂多级 `deadlines`，动作 notify / reassign / escalate /
  auto_approve / auto_reject，到期由 Job 调度兑现（独立 worker 或内置调度均可）。

## 版本与发布

- `deploy` 即发布：校验 → 落库 → 立即可发起，自动给出 major/revision 版本判定
  与**破坏性变更清单**（输入契约收紧、节点被删或改类型、连线拓扑变化等四类规则）；
- 同内容重复部署幂等去重；发布版本不可变，在途实例钉住部署时的定义快照——
  发新版不影响在跑的实例；
- `retire` 让定义停止接新单、在跑跑完；`purge` 物理清理（有实例引用则拒绝）；
  `drift` 对账 git 与库的差异（CI 发布管线的守门命令）。

## 审计与事件

- **48 种领域事件**（节点进出、任务创建/办结/转办/超时、路由、消息、实例终态、出错被接住……）
  统一经 outbox 落表，消费者按游标拉取、按事件 id 幂等去重；事件可排序即全序，可完整回放一笔业务；
- **路由决策逐边留痕**：每次选路记录命中了哪些条件边、公式结果、选了哪条边，
  快照当时的事实取值——「为什么走了这条线」永远可回答；
- **变量写入全留痕**：谁、什么时候、把哪个变量从什么改成什么；
- 已办、令牌链、轨迹时间线均有只读查询面（`history` 服务）。

## 模拟测试（发布前拿证据）

- **整图模拟**：引擎真跑一份草稿（不落生产数据）——你扮演办理人（`decisions`）、
  桩掉外部系统（`stubs`）、假设等待结果（`waits`）、推虚拟时钟（`clock`），
  输出终态/令牌时间线/路由轨迹/桩清单/停点说明；
- **场景回归**：一份脚本三类步骤（办理 / 等待 / 推钟）+ 六型断言，同一份脚本
  在设计器、CLI（`procedo scenario run`，退出码 CI 友好）、pytest 里都能跑；
  还支持**草稿与已发布版并排对比**——改了流程之后，老场景结论是否漂移一目了然；
- 超时改派这类「时间相关」语义在虚拟时钟下端到端可验证（不用真等一天）。

## 部署与运维

### 数据库与迁移

| 形态 | 说明 |
|---|---|
| 内存 SQLite | 零配置，试验/测试/设计器模拟用，进程结束即消失（单连接，并发命令在连接层串行化） |
| 文件 SQLite | 单文件即生产可用（WAL 模式），`PROCEDO_DB=/path/db.sqlite3` |
| PostgreSQL | 同一 URL 通道切换；多副本部署建议 PG |

```bash
uv run alembic upgrade head     # 建表/升级迁移（空库亦可直接由引擎建表）
```

### 并发与多副本

写命令乐观锁全覆盖（版本冲突＝可重试信号）；超时 Job 用 CAS 原子认领，
多副本同时跑 `procedo tick` 或共享内置调度也恰好执行一次；同步推进链路
零外部 I/O，SQLite WAL 下即可支撑单机多进程。

### 环境变量

| 变量 | 说明 |
|---|---|
| `PROCEDO_DB` | 数据库路径或 URL（REST / MCP 进程与 Alembic；嵌入式用 `EngineConfig`，设计器用 `PROCEDO_DESIGNER_DB`）；**CLI 不读它**，用 `--db`（缺省 `./procedo.db`） |
| `PROCEDO_JOBS` / `PROCEDO_JOB_INTERVAL` | web/REST 进程内置超时调度开关与轮询间隔 |
| `PROCEDO_ORG` | 组织目录 YAML（角色/委托/候选，取人词汇自动装配） |
| `PROCEDO_SETUP` | `模块名`：宿主四钩子（自定义节点 / 组织目录 / 表达式函数 / handler）带进独立进程 |
| `PROCEDO_VOCABULARY` | `模块:工厂`：仅表达式词汇的便捷装配 |
| `PROCEDO_DEFINITIONS_DIR` | 设计器文件事实源目录 |
| `PROCEDO_CORS_ORIGINS` | 显式开启跨域（默认不挂） |

### 安全边界（部署必读）

引擎**不做鉴权**——这是刻意的设计边界：引擎只忠实记录「谁做了什么」
（每个动作必须带 `actor`，归因字段 `acted_by`），「这个人是不是真的是他、
能不能办这个任务」由宿主的身份与权限系统把关。对接 REST 时，`X-Procedo-Actor`
头必须由宿主网关设置并校验，不能让客户端自带。详见
[docs/integration.md](docs/integration.md)。

## 架构分层

```
宿主应用 / 前端 / AI Agent
        │
┌───────┴────────────────────────────────────────────────┐
│投影与接入层（只做翻译，无业务逻辑）                    │
│CLI · REST /v2 · MCP · 设计器 web · 表达式词汇扩展      │
└───────┬────────────────────────────────────────────────┘
        │ 只准 import procedo.api
════════ procedo.api 公开门面（104 符号冻结，快照测试守卫）════════
        │
┌───────┴────────────────────────────────────────────────┐
│内核                                                    │
│definitions 定义+校验       runtime 注册表+节点行为     │
│expr CEL 沙箱+词汇目录       engine 推进/路由/汇聚/钩子 │
│tasks 任务动作/候选/表决     events 48 领域事件+outbox  │
│directory 组织/角色/委托     jobs 超时调度              │
└───────┬────────────────────────────────────────────────┘
        │ SPI 端口（可插拔）
        │ ExpressionFunctions 表达式函数 · OrgDirectoryLike 组织目录
        ▼
SQLAlchemy 2：SQLite / PostgreSQL · Alembic 迁移
```

分层纪律由 import-linter 强制：内核禁止 import 任何接入层与官方扩展包；接入层
只准经 `procedo.api` 使用内核。**扩展一种节点类型不需要改引擎**——注册 Spec（数据）+
Behavior（行为）即可，引擎核心没有节点 kind 的 if/else 分支：

```python
from procedo.api import FlowNode, NodeBehavior

class MySpec(FlowNode):
    kind: str = "my_node"
    my_field: str = ""

class MyBehavior(NodeBehavior):
    def on_enter(self, ctx):
        ctx.variables["my_result"] = "done"
```

## 仓库目录地图

```
procedo/     引擎内核 + 官方接入面（REST /v2 · MCP · 设计器 web · 表达式词汇）
designer/    流程信任面前端（React Flow：检视/调整/模拟；源码分发——拷进去改造）
skills/      AI coding agent 集成技能（procedo-integration/SKILL.md，集成首选入口）
examples/    可抄资产：流程模板 · 参考应用（todo_center）· 演练/场景剧本 · 引擎 demo
             （分类说明见 examples/README.md）
docs/        手册 12 章 · API 参考 · 集成部署指南 · 产品规格（docs/product/README.md 是产品文档地图）
tests/       质量防线：构造矩阵 / 随机生成 / 故障注入 / 竞态 / 黑盒验收 / 走查
migrations/  Alembic 迁移（基线 0001 起步）
AGENTS.md    工程约定与包结构地图（改代码必读）
llms.txt     AI 文档索引
```

README.md 与 README.zh-CN.md 内容同构（英文 / 简体中文），改其一时记得同步另一份。

## 文档地图

深入文档（手册、API 参考、集成指南）目前为中文；英文版会陆续补上。

| 文档 | 内容 |
|---|---|
| [skills/procedo-integration/SKILL.md](skills/procedo-integration/SKILL.md) | **AI/Agent 集成技能（集成首选入口）**：装配配方/定义 JSON/CEL 铁律/错误表/验收收尾 |
| [docs/manual/](docs/manual/README.md) | **内核手册（使用者视角，12 章）**：五分钟跑通 → 概念 → 定义 → 发布 → 表达式 → 任务 → 实例 → 异步 → 观测 → 扩展 → 部署 → FAQ；示例全部实跑验证 |
| [docs/API.md](docs/API.md) | Python API 速查字典（四服务 + 消息/Job + 扩展点） |
| [docs/integration.md](docs/integration.md) | 集成部署：表结构、超时调度、并发模型、运维 |
| [docs/product/README.md](docs/product/README.md) | 产品文档地图（范围权威：engine-v1 收敛版 + kernel-v2 spec；设计稿；归档） |
| [AGENTS.md](AGENTS.md) | 工程约定：构建测试命令、包结构地图、硬约束（改代码必读） |
| [llms.txt](llms.txt) | 文档索引（AI 友好入口） |

## 开发

```bash
uv run pytest                        # 全量测试（必须全绿才能提交）
uv run pytest -m randomized          # 随机结构生成测试（显式开门）
uv run pytest -m needs_postgres      # PostgreSQL 冒烟（自动 docker 起删容器）
uv run ruff check procedo tests examples migrations
uv run ruff format procedo tests examples migrations
uv run mypy procedo                  # strict
uv run lint-imports                  # 分层契约门禁
```

提交纪律五道门全绿：pytest / ruff check / ruff format --check / mypy / lint-imports。

当前质量水位：**1935 个测试全绿**（默认套件；另有随机结构、PG 冒烟等重测试档显式开门），
mypy strict 零错误，内核 `procedo/` 单文件 ≤300 行（examples 参考实现除外），覆盖率作照明指标不作门禁。
README 里出现的数字（公开面符号数、事件数、MCP 工具数与清单）由守卫测试对照代码钉死，漂移即红。
引擎经历过浸泡对打（多进程对同一文件库、922 实例账本逐实例核对）、kill -9 崩溃恢复、
NTP 回拨、PG 断连重连等混沌演练，以及不讲理客户端与多智能体对打。

## 项目状态

当前版本 **0.4.0**（1.0 之前）：内核语义已稳定，经过多轮对抗性测试；Python 公开面
`procedo.api` 由快照测试冻结。1.0 之前的小版本仍可能有不兼容调整。

**已完成**：内核 v2 全部范围（CEL 单轨、版本判定、消息/等待/子流程、候选认领、
多实例子流程、事件面全链路）；REST /v2 与 MCP 开放面；模拟测试套件（整图模拟 /
场景回归）；设计器（流程信任面，源码分发）；面向 coding agent 的集成技能、待办中心
参考实现与 Mermaid 导出——「AI 生成应用时把 procedo 引进来当 BPM」的配套资产就位。
0.4.0 一批新增：同步调用与流程响应契约、`assign` 赋值节点、流程内出错处理（`on_error` 与出错连线）、
CEL 整数与小数混算、按数据展开的多实例子流程。

**还没有**：

- 终端用户产品界面（待办页、管理台）——目前靠参考实现与设计器源码改造；
- 事件 webhook 推送——目前是拉取式；
- 英文版深入文档与 CLI 文案（手册、API 参考、集成指南、`--help` 输出均为中文）；
- 1.0 的 API 冻结与兼容策略成文。

设计器定位为**开发者的流程信任面**（检视 / 调整 / 模拟），源码分发、随宿主改造；
发布动作归 CI/CD 管线。

## License

[MIT](LICENSE)
