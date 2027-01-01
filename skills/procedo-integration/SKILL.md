---
name: procedo-integration
description: 帮开发者把审批需求变成能跑的流程——从一句话需求生成流程定义（JSON），把 procedo 引擎接进你正在开发或生成的 Python 应用，并验证每条路都走得通。当应用需要审批链、会签数票、条件路由、驳回重报、超时改派、传阅通知、审批留痕，或用户提到 procedo、流程引擎、BPM、审批流时使用。含需求到定义的生成步骤与实例、装配配方、CEL 取人与条件规则、场景回归、错误处理表、验收与收尾清单。也覆盖周边工程获取与复用（待办中心、流程图 designer、scaffold 脚手架、conformance 契约套件、procedo assets fetch）。
---

# procedo 集成

procedo 是可独立部署的审批流程引擎（Python 包，SQLite 起步）。分工：你的应用管业务数据（单据、表单、展示），procedo 管流程状态（该谁办、办没办、走到哪、谁批的）。两边靠 `instance_id` 关联。本文每条配方都经实跑验证。

拿到一句审批需求时，按「[从需求到流程](#从需求到流程一句话--定义-json)」三步走：从需求里认信息 → 拼成定义 JSON → 每条路用场景脚本走一遍。

## 什么时候用 / 不用

**用**：多人审批链、会签数票、按金额等条件分流、驳回回到指定环节、超时自动改派/提醒、传阅知会、要「谁在什么时候批了」的审计证据（涉及「撤回」时先读下方[非直线路径必读](#非直线路径必读撤回--驳回重跑--回滚)）。
**不用**：一个状态字段就够的开关型需求；纯定时任务；不需要人参与编排的一次性调用链。

## 黄金路径：装配（可直接抄）

核心包只有 7 个基础依赖，不含后台调度库 / Web 框架 / Alembic；按运行形态先装对应 extras：

```bash
pip install procedo                       # 核心引擎 + CLI + hostkit + 21 工具 MCP 契约核
pip install "procedo[jobs]"               # 用 engine.jobs.start() 进程内轮询才需要（APScheduler）；外部跑 procedo tick 可不装
pip install "procedo[migrations]"         # 用 Alembic 增量迁移才需要（migrations/ 与 alembic.ini 在 sdist/源码内，不进 wheel）
pip install "procedo[callers]"            # 用预置 http_request 调用器例子才需要（httpx）；sql_execute 只要核心依赖
# 跑 Web 示例另装 fastapi + "uvicorn[standard]"（examples/rest 缺 procedo[jobs] 时会降级告警启动、HTTP 照跑）
# 跑 MCP stdio 示例另装 "mcp>=1.10.1,<2"（契约核在 wheel，stdio 壳 examples/mcp/server.py 在 sdist/源码内）
```

```python
from pathlib import Path
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory, create_registry, load_definition_file
from procedo.contrib import cel_vocabulary  # 官方取人词汇：manager_of / users_with_role / users_in_org

org = StaticOrgDirectory.from_yaml("org.yaml")  # 用户/部门/主管/委托/管理员（写法见 examples/org.yaml）
engine = ProcessEngine(EngineConfig(
    db_file="data/procedo.db",           # 必须是文件库；:memory: 每个连接都是全新空库
    org=org,
    expression_functions=cel_vocabulary(org),  # 不配它，取人函数发布期无法静态核对
))
engine.repository.deploy(load_definition_file("flows/expense.json", create_registry()))
# 关停时：engine.close()
```

**deploy 是幂等的，应用每次启动都执行**：同内容重复发布自动去重（`VersionVerdict.identical_to` 指回已有版本），改了内容自动升版本，破坏性变更在 `verdict.breaking` + `triggered_rules` 里点名。非法定义 deploy 直接抛 `InvalidDefinition`（附逐条错误清单），不会带病发布。定义发布后不可变：在途实例继续走当时的快照，新实例才用新版。

## 定义 JSON（唯一格式，只有 JSON）

```json
{
  "code": "expense_claim", "name": "费用报销",
  "variables": [
    {"name": "amount", "type": "number", "label": "金额"},
    {"name": "reject_reason", "type": "string", "label": "驳回理由"}
  ],
  "input": {"type": "object", "properties": {"amount": {"type": "number"}}, "required": ["amount"]},
  "nodes": [
    {"code": "start", "name": "提交", "kind": "start"},
    {"code": "manager", "name": "经理审批", "kind": "user_task",
     "assignee": "manager_of(initiator)", "reject_target": "start"},
    {"code": "route", "name": "金额分流", "kind": "branch", "route_mode": "first_match"},
    {"code": "finance", "name": "财务会签", "kind": "user_task",
     "assignees": ["'u_fin1'", "'u_fin2'"],
     "multi_instance": {"mode": "parallel",
       "approve_exit": "task.approve_count * 2 > task.item_count",
       "disapprove_exit": "task.disapprove_count * 2 > 0"},
     "reject_target": "start"},
    {"code": "notify", "name": "结果知会", "kind": "cc_task", "recipients": ["initiator"]},
    {"code": "end", "name": "结束", "kind": "end"}
  ],
  "flows": [
    {"source": "start", "target": "manager"},
    {"source": "manager", "target": "route"},
    {"source": "route", "target": "finance", "condition": "amount > 5000"},
    {"source": "route", "target": "notify", "is_default": true},
    {"source": "finance", "target": "notify"},
    {"source": "notify", "target": "end"}
  ]
}
```

要点（全部实测）：
- `kind` 九种：start / end / user_task / service_task / branch / cc_task / call_activity / wait / assign。
- 单人节点用 `assignee`（一个公式）；多人用 `assignees`（公式数组）+ `multi_instance.mode=parallel`（每人一票）。单人节点解析出多人是运行期错误，别靠它做并行。
- 会签出口：`approve_exit` / `disapprove_exit` 是 CEL 布尔公式；`task.approve_count * 2 > task.item_count` 即严格过半。缺省＝该侧全票达成。
- branch 出边带 `condition`（CEL，读 variables 里声明的变量），一条出边写 `is_default: true` 兜底。
- `reject_target` 指驳回回到哪个节点（发起人重报）；运行期 `reject(..., target=...)` 可覆盖。
- 变量须在顶层 `variables` 或 `input` 契约的 `properties` 声明（两处都算声明，公式里才能用；未声明的标识符发布期报错）；`input` 是启动入参契约（JSON Schema），不符直接拒。
- 发起只过 `input` 契约：未声明的额外变量与超大值会原样落库——变量白名单/256KB 上限只在事后 `update_variables` 生效。要严就把 schema 写严（`additionalProperties: false` / `maxLength`）或在应用层校验。
- 未知字段会被点名（`node.field.unknown` WARNING）——字段拼错不是静默的。

## 从需求到流程：一句话 → 定义 JSON

开发者往往只给一句话，例如：

> 「做个采购申请审批：员工提交申请；5 万以内经理批完就结束；5 万以上经理批完还要总监和
> 财务会签，两人都同意才算过；任何人驳回都退回员工重填；经理 3 天没处理提醒一下，5 天没处理
> 转给总监；办完知会发起人；金额必填。」

分三步把它变成可发布的定义。

### 第一步：从需求里认信息

| 需求里的说法 | 落到定义的哪里 |
|---|---|
| 「员工 / 申请人提交」 | 第一站 `user_task`，`assignee: "initiator"`（保留词，不加引号） |
| 「A 审完给 B」 | 两个节点之间连一条无条件 flow |
| 「经理审批」（指定的人） | `assignee: "'u_manager'"`——CEL 字符串，引号必带 |
| 「直属主管审批」（跟着发起人走） | `assignee: "manager_of(initiator)"`——要先装配组织目录（见「黄金路径」） |
| 「超过 X 走这边，否则走那边」 | `branch` 节点 + 出边 `condition` + 一条 `is_default: true` 兜底 |
| 「几个人一起签 / 都同意 / 过半 / 任一人」 | `assignees` 列表 + `multi_instance`，出口公式见第二步 |
| 「清单每条都要单独走一遍（含审批/等待），每条单独追踪」 | `call_activity` + `multi_instance.items`，输入映射用 `item` / `index`（见「清单每条都要走一遍」节） |
| 「驳回退回谁」 | 审批节点上的 `reject_target`（必须是已存在的节点） |
| 「N 天没处理提醒 / 转给谁」 | `deadlines` 列表，`after_minutes` 从短到长（1 天＝1440） |
| 「办完知会谁」 | `cc_task` + `recipients`（只通知，不占票） |
| 「金额 / 部门这类判断依据」 | 顶层 `variables` 声明（公式用了没声明的变量＝发布期 ERROR）；必填的再进 `input` 契约 |

需求里没说、但必须问清的三件事（不问必返工）：**分流的「否则」走哪**、**驳回到哪一站**、
**会签几个人里几票算过、几票算不过**。

### 第二步：照骨架拼装

顺序：先拉主干（提交 → 各审批 → 结束），再加分流，再加会签 / 驳回 / 超时 / 传阅，最后声明变量。
上面那句需求全部落位后的定义（零配置可发布；指定人先用字面量，要按组织取人再换成第一步的函数写法）：

```json
{
  "code": "purchase_request", "name": "采购申请",
  "variables": [{"name": "amount", "type": "number", "label": "金额"}],
  "input": {"type": "object", "properties": {"amount": {"type": "number"}}, "required": ["amount"]},
  "nodes": [
    {"code": "start", "name": "发起", "kind": "start"},
    {"code": "submit", "name": "提交申请", "kind": "user_task", "assignee": "initiator"},
    {"code": "manager", "name": "经理审批", "kind": "user_task", "assignee": "'u_manager'", "reject_target": "submit",
     "deadlines": [{"after_minutes": 4320, "action": "notify"},
                   {"after_minutes": 7200, "action": "reassign", "reassign_to": "'u_director'"}]},
    {"code": "route", "name": "按金额分流", "kind": "branch", "route_mode": "first_match"},
    {"code": "sign", "name": "总监与财务会签", "kind": "user_task", "assignees": ["'u_director'", "'u_finance'"],
     "reject_target": "submit", "multi_instance": {"mode": "parallel", "disapprove_exit": "task.disapprove_count != 0"}},
    {"code": "notify", "name": "知会发起人", "kind": "cc_task", "recipients": ["initiator"]},
    {"code": "end", "name": "结束", "kind": "end"}
  ],
  "flows": [
    {"source": "start", "target": "submit"},
    {"source": "submit", "target": "manager"},
    {"source": "manager", "target": "route"},
    {"source": "route", "target": "sign", "condition": "amount > 50000"},
    {"source": "route", "target": "notify", "is_default": true},
    {"source": "sign", "target": "notify"},
    {"source": "notify", "target": "end"}
  ]
}
```

取法（全部实测）：

- 会签出口缺省＝「该侧全票」：两人会签不写 `approve_exit` 就是两人都同意才过，不写
  `disapprove_exit` 就是两人都驳回才退。
- 「任一人驳回就退回」写 `"disapprove_exit": "task.disapprove_count != 0"`；「严格过半」写
  `"approve_exit": "task.approve_count * 2 > task.item_count"`；「全票」写 `task.approve_count >= task.item_count`。
- 两级超时＝`deadlines` 里放两个对象：`action: notify` 只发 `timeout_warned` 事件、不改待办；
  `action: reassign` 配 `reassign_to` 换人。

### 第三步：每条路走一遍（拿证据，别只看图）

一份场景脚本走一条路。发布后 `procedo scenario run <定义> <场景> --deploy`，全绿退出码 0。
最值得先写的是「驳回重报」这条（一路走到会签）：

```json
{"name": "驳回重报：经理驳回 → 员工重报 → 会签通过", "start_user": "u_zhang", "variables": {"amount": 80000},
 "steps": [
   {"node": "submit", "by": "u_zhang", "action": "complete"},
   {"node": "manager", "by": "u_manager", "action": "reject", "comment": "预算不足"},
   {"node": "submit", "by": "u_zhang", "action": "complete", "variables": {"amount": 60000}},
   {"node": "manager", "by": "u_manager", "action": "complete"},
   {"node": "sign", "by": "u_director", "action": "complete"},
   {"node": "sign", "by": "u_finance", "action": "complete"}],
 "assertions": [
   {"type": "final_state", "equals": "completed"},
   {"type": "task", "node": "manager", "outcome": "reject", "count": 1},
   {"type": "task", "node": "submit", "outcome": "agree", "count": 2},
   {"type": "variable", "name": "amount", "equals": 60000}]}
```

```bash
uv run procedo scenario run flows/purchase_request.json scenarios/resubmit.json --deploy
# ✓ 全绿（终态 completed）＋ 覆盖照明：节点 7/7（全覆盖）
```

- 上例至少五份脚本：小额直通、大额会签、驳回重报、会签一人驳回、超时改派（推钟步
  `{"clock": {"advance_minutes": 7200}}`，断言 `{"type": "task", "node": "manager", "outcome": "transfer",
  "by": "system:timeout", "count": 1}`）。
- 脚本走完时实例没到终态也算通过（退出码 0）——「会签一人驳回」这条路本来就停在员工的待办上，
  靠 `pending` 断言钉住；输出末行会写明「终态 running」。
- 输出末尾的**覆盖照明**告诉你哪个节点还没被测到——出现「未覆盖 sign」就补一份走到会签的脚本。
- 命令行细节：`--db` 指定库文件（不带＝当前目录的 `procedo.db`）；`-v` 先打印逐步执行表；
  `notify` 类超时没有断言可证（只发事件），证据是输出里的
  `⚠ 虚拟时钟兑现 task_deadline@manager strategy=notify` 一行。
- 改了流程重跑旧脚本，结论变了就是改坏了。发布前想先看草稿：
  `engine.runtime.simulate(code, spec=<草稿 JSON>, variables={...}, controls={"decisions": [...]})`——
  不查库、不落真实实例；给了 `decisions` 就禁用机器人，没覆盖到的待办停在「待决策点」。

断言六型（`type` 决定含义，其余键是条件）：

| `type` | 写法 | 断的是什么 |
|---|---|---|
| `final_state` | `{"type": "final_state", "equals": "completed"}` | 脚本走完后实例的状态 |
| `visited` | `{"type": "visited", "contains": ["sign"]}`／`"not_contains": ["sign"]` | 这条路走过／没走过哪些节点 |
| `task` | `{"type": "task", "node": "sign", "outcome": "agree", "count": 2}` | 已办行；`node` / `outcome` / `by` / `count` 给几个按几个筛 |
| `variable` | `{"type": "variable", "name": "amount", "equals": 60000}` | 变量终值；比较写 `{"op": ">", "value": 50000}` |
| `route` | `{"type": "route", "node": "route", "selected": "route->sign"}` | 某节点选中了哪条边；边 id＝`起点->终点` |
| `pending` | `{"type": "pending", "node": "submit"}`／`{"type": "pending", "empty": true}` | 脚本走完后还停着哪个节点的待办／一个待办都不剩 |

### 生成流程最常见的错法（后果都实测过）

| 错法 | 后果 |
|---|---|
| 分流的出边全带条件、没写兜底边 | 发布只给一条警告（`branch.first_match.all_conditional`）；金额落进条件缝隙的单，经理点同意即报错，**实例挂起＋故障单** |
| 会签只写通过条件、不写驳回条件 | 一人同意一人反对的分裂票：`会签出口不可达`，**实例挂起＋故障单**，发布期零提示 |
| 会签「任一人」写成 `task.disapprove_count > 0` | 发布期 `exit.bare_threshold` 警告；改 `!= 0` |
| 单人节点的 `assignee` 写成会解析出多人的公式 | 运行期 `ParticipantCountMismatchError`；多人用 `assignees` + `multi_instance` |
| 人名没加引号 / 条件用了没声明的变量 / `reject_target` 指向不存在的节点 | 发布期 ERROR（`expression.variable.unknown` / `user_task.reject_target.missing`） |
| 配了超时但没起调度 | 超时永远不触发也不报错（见「定时与后台」） |

## 业务数据怎么摆（参考蓝图）

业务单据建在你自己的库里，流程状态归引擎，两边**只靠 `instance_id` 关联**。参考建表语句：

```sql
CREATE TABLE claims (
  id          INTEGER PRIMARY KEY,
  claim_no    TEXT UNIQUE NOT NULL,           -- 业务单号：唯一性归业务库（UNIQUE 约束）
  applicant   TEXT NOT NULL,                  -- 人＝裸 id，与 procedo 主体同一命名空间
  amount      REAL NOT NULL,
  reason      TEXT NOT NULL,
  instance_id TEXT UNIQUE,                    -- 与引擎实例一对一（唯一索引）
  status      TEXT NOT NULL DEFAULT 'draft',  -- 冗余投影列：只放粗粒度业务结论
  created_at  TEXT NOT NULL
);
```

四条纪律（每条都有真实翻车案例）：

1. **单据本体在业务库，流程变量只放路由判断需要的字段**（金额、部门这类进条件的）。
   变量是流程的「判断输入」，不是业务档案——把整张单塞进变量，改单据就得动引擎。
2. **两边只靠 `instance_id` 一对一关联**，别自造第二关联键。
3. **「现在轮到谁、办没办」永远查引擎**（`list_tasks` / `task_history`），不要在业务表
   冗余办理人状态——双写必漂移。`status` 投影列只放粗结论（draft/approved/rejected），
   由引擎终态驱动更新（终态查询或终态事件）。
4. **业务唯一性归业务库，请求幂等归引擎，两道闸都要有**：单号唯一用 `UNIQUE` 约束；
   「同一请求别开两个实例」用 `start_process(idempotency_key=..., reuse=...)`。
   引擎管不了「同一笔费用别报两次」，你的表管得了。

## CEL 表达式四条铁律

1. **人名/组名字符串要包 CEL 引号**：`"'u_fin1'"`、`"'role:finance'"`（组引用放 `candidate_groups`）。裸名＝发布期 ERROR（`expression.variable.unknown`），错误消息会把可用保留词列给你。
2. **函数调用不加引号**：`"manager_of(initiator)"`、`"users_with_role('finance')"`、`"users_in_org('d_eng')"`。可用函数=引擎注入 + `procedo.contrib.cel_vocabulary`（装配后才可静态核对）。
3. **保留标识符**（引擎注入，别声明同名变量）：`initiator` `instance` `now` `task` `prev_task` `subject` `item` `index` `wait` `child_completed` `child_failed` `child_total` `error`（`error.code` / `error.message` 只在出错连线条件与 `error_mappings` 里有值；`subject` 按人展开、`item`/`index` 按数据展开，只在子流程输入映射里可用）。
条件位还能读 `prev_task`（上一站）、`node("code")`（任意节点事实）、`instance.*`。逐位点的可用词汇见 `docs/manual/05-expression.md`。
4. **整数和小数直接混算，不用转类型**：`"amount * 0.8"`、`"amount > 1000.5"`、`"minutes / 60.0"` 都成立（标准 CEL 要写 `double(amount)`，这里不用）。除零、小数取余是运行期报错；两边都是整数时 `/` 仍是整数除法（`minutes / 60` 得 1），要小数就把一侧写成小数。

## 纯自动流程：调一下拿结果（同步调用 + 响应契约）

「算个额度、判个风险、校个库存」这类**没有人工节点**的流程，应用最自然的用法是函数调用——
发起后当场拿结果。做法两步：

**① 定义里声明响应契约**（顶层 `response`，每个结束节点可带 `outcome`/`response_code`）：

```json
{
  "code": "credit_check",
  "variables": [{"name": "amount", "type": "number"}, {"name": "limit", "type": "number"}],
  "response": {
    "mappings": {"approved": "amount <= limit", "reason": "amount > limit ? '超额' : '正常'"},
    "data_schema": {"type": "object", "properties": {"approved": {"type": "boolean"}}}
  },
  "nodes": [
    {"code": "start", "kind": "start"},
    {"code": "ok",  "kind": "end", "outcome": "success", "response_code": "PASS"},
    {"code": "no",  "kind": "end", "outcome": "failure", "response_code": "FAIL", "response_message": "超额"}
  ],
  "flows": [
    {"source": "start", "target": "ok",  "condition": "amount <= limit"},
    {"source": "start", "target": "no",  "is_default": true}
  ]
}
```

**② 同步发起**（Python / REST 二选一）：

```python
view = engine.runtime.start_process_result("credit_check", start_user=user_id,
                                           variables={"amount": 1200, "limit": 5000})
view.state            # "completed"——纯自动流程当次跑完
view.result.outcome   # "success" | "failure"（业务结果，不是引擎故障）
view.result.code      # "PASS" / "FAIL"（结束节点上的 response_code）
view.result.data      # {"approved": true, "reason": "正常"}（mappings 求值结果）
```

```
POST /v2/instances   {"code": "credit_check", "start_user": "...", "variables": {...}, "sync": true}
→ 200 {"instance_id": "...", "state": "completed", "result": {...}}   跑完了
→ 202 {..., "state": "running", "result": null}                      还在跑，稍后 GET /v2/instances/{id}/result
```

两条边界（都实测过）：

- **含人工任务 / 等待节点的流程拿不到同步结果**：同步请求会如实返回 `running` + `result: null`
  （HTTP 202），不会等——之后按 `instance_id` 轮询或订阅 `process_completed` 事件拿结果。
  定义里**不需要**（也不能）写顶层 `invocation` 声明——该字段已删除，写了装载即报错。
- **mappings 是 CEL 表达式**，只能引用已声明变量（发布期检查）和 `now`/`initiator`/`instance.*`/
  `node("code")`/`prev_task`；写错是 ERROR 不是警告。`task.*` 在这里不可用。
  业务失败（`outcome: "failure"`）时实例状态仍是 `completed`——它是流程语义，不是故障，
  不要按 `failed` 去告警。

## 该算的算、该兜底的兜底（赋值节点 + 出错处理）

- **简单计算不写 Python**：`assign` 节点进入即按 `mappings`（变量名 → CEL 表达式）写入变量。
  公式写派生计算（由当前变量推目标变量，别写 `x = x + 1`）；目标变量先在 `variables` 里声明
  （发布期检查引用，未声明＝ERROR）。整数变量直接乘小数即可（`"amount * 0.8"`）。
- **调外部的动作会失败**：`service_task` / `call_activity` 可声明 `on_error`——
  `"continue"`＝忽略并继续走普通出边（非关键步骤，如发通知；配 `error_mappings` 让下游知道出过错）；
  `"route"`＝走出错连线（连线标 `"trigger": "error"`，条件用 `error.code` / `error.message` 分流，
  无条件出错连线是兜底）。缺省 `fail`＝挂起并出故障单——关键步骤就该这样，别乱兜。
  动作写了一半的变量会回滚；被接住的错误不落故障单，落 `node_error_handled` 事件。
  其它节点不能声明出错处理（它们的失败是图纸缺陷，兜底救不了，发布期 ERROR）。
- **handler 想带错误码**：`raise NodeError(code, message)`（`from procedo.api import NodeError`），
  出错连线按码分流；不带的错误码是异常类名（如 `TimeoutError`）。
- **抖动用当场重试，别急着兜底**：`"retry": {"max_retries": 3, "backoff_seconds": 1}`——动作失败时
  在同一命令内原地重试（等待逐次翻倍、单次最多 60 秒；`max_retries` 是首次之外再试的次数），
  每次失败尝试写的变量 / 发的事件都回滚，全部失败才走 `on_error`。耗尽后错误类型不变：handler 抛
  `NodeError` 的码照旧可用于出错连线分流，其它异常的错误码仍是异常类名，消息带「已当场重试 N 次」。
  只治「几秒内能完」的抖动：等待期间流程事务不提交、调用方请求挂着，
  长耗时或可能跨进程重启的活走 handler 内 `create_worker_job` + `wait`。不写 `retry`＝不重试。
- **试跑时验兜底**：模拟控制面 `stubs` 里写 `{"节点": {"$error": {"code": "...", "message": "..."}}}`
  注入故障——Python `engine.runtime.simulate(..., controls={"stubs": ...})` 的报告 `errors_handled`
  列出被接住的出错与走的分支；设计器里写场景脚本（`controls.stubs` 同一写法 + 选路断言
  `{"type": "route", "node": "pay", "selected": "pay->fallback"}`）。注入到没声明 `on_error` 的节点
  会直接报错（422）——那正是要发现的图纸缺陷。

```json
{
  "code": "notify_then_calc",
  "name": "通知失败不卡单",
  "variables": [
    {
      "name": "amount",
      "type": "number"
    },
    {
      "name": "notify_failed",
      "type": "boolean"
    },
    {
      "name": "total",
      "type": "number"
    }
  ],
  "nodes": [
    {
      "code": "start",
      "name": "开始",
      "kind": "start"
    },
    {
      "code": "notify",
      "name": "发通知(非关键)",
      "kind": "service_task",
      "action": "notify",
      "on_error": "continue",
      "error_mappings": {
        "notify_failed": "true"
      }
    },
    {
      "code": "calc",
      "name": "算折后总额",
      "kind": "assign",
      "mappings": {
        "total": "amount * 0.8"
      }
    },
    {
      "code": "end",
      "name": "结束",
      "kind": "end"
    }
  ],
  "flows": [
    {
      "source": "start",
      "target": "notify"
    },
    {
      "source": "notify",
      "target": "calc"
    },
    {
      "source": "calc",
      "target": "end"
    }
  ]
}
```

## 调数据库 / 调 HTTP：两个可抄的调用器例子

`procedo.contrib.callers` 里有 `sql_execute` / `http_request` 两个**实现例子**（不是引擎契约，
按需拷改）。它们是普通 handler，经 `engine.register_handler` 注册后节点上写 `action` 即可：

```python
from procedo.contrib.callers import http_request, sql_execute
engine.register_handler("sql_execute", sql_execute(target_engine))              # 宿主在引擎侧建好 Engine
engine.register_handler("http_request", http_request(httpx.Client(headers=AUTH)))  # 凭据只在 Client 上
```

```json
{ "code": "mark_paid", "kind": "service_task", "action": "sql_execute",
  "params": { "sql": "update orders set status = :status where id = :id",
              "params": {"status": "paid", "id": "$order_id"}, "write_to": "db" } }
```

- 参数里以 `$` 开头的字符串按变量名取实例变量（`"$order_id"`）；SQL 的 `:name` 走驱动绑定，别拼接。
- 结果写进 `write_to` 指定的变量：`sql_execute` 是 `{"rows": [...], "rowcount": n}`（列值归一成 JSON
  能装的形态：时间 → ISO 字符串、`NUMERIC` → 整数 / 小数、UUID / 字节 → 字符串；要精确金额在 SQL 里
  `cast(... as text)`），`http_request` 是 `{"status_code", "headers", "body"}`（非 2xx 缺省算失败——
  不跟随跳转，3xx 也算——交给 `on_error`）。
- **`sql_execute` 的事务形态看传入物**：传 `Engine`＝目标库上的**独立事务**，SQL 提交即生效，之后流程
  失败回滚不了它——节点配了 `retry` 时，失败的尝试可能已经提交，非幂等的 UPDATE 会重复执行（调用器
  不做幂等）；要与流程同生共死就传 `lambda ctx: ctx.session.connection()`。流程库是默认 SQLite 文件库
  且目标就是它自己时，传独立 `Engine` 做写操作会撞外层未提交事务的写锁（`database is locked`）——
  同库一律走 `ctx.session.connection()`。
- **凭据只从宿主配置来**：流程定义里只有业务参数，密码 / Token 不进流程图；宿主 Client 上的
  请求头优先于流程参数里的同名头。`http_request` 需要 `pip install "procedo[callers]"`（httpx）。
- **不做留痕**：引擎与调用器都不发事件、不写审计——要审计就在自己的 handler 里做。
  `sql_execute` 允许任意 SQL（含增删改）：生产用独立账号 + 最小权限，把「能部署流程定义」
  当「有数据库写权限」管。`http_request` 不限制出网：SSRF 风险归宿主，建议在网络层限制引擎进程出网。

## 子流程：等不等、独不独立（两个开关各管一件事）

`call_activity` 把另一个已发布流程当一个节点用。两个布尔字段决定父和子的关系，
**都不写＝经典同步调用**（父等子办完再往下走；父被终止 / 撤回时子一并取消）：

| 想要 | 写法 | 后果 |
|---|---|---|
| 父等结果，父死子死 | 不写（缺省） | `output_mappings` 回写父变量 |
| 父等结果，但父被终止 / 撤回时子照跑 | `"independent": true` | 父撤回重建会**再起一个**子实例，旧的那个还在跑——要重跑干净就别选它 |
| 发起即走、不等结果 | `"wait_for_completion": false, "independent": true` | 子实例一建出来父就继续；**没有结果回传**（配 `output_mappings` 发布报错） |
| 通知 / 催办类「发出去就行」 | 同上 | 子跑完无人收口，查它靠子实例的 `parent_id` 与 `sub_process_started` 事件 |

发布期会拦的四种错配（都实测过）：`wait_for_completion=false` 却没写 `"independent": true`
（`call_activity.detached_bound`——父会很快走完并把刚发起的子取消）；不等却配了
`output_mappings`（`output_without_wait`）；不等却配了多实例提前收工 `completion`
（`mi_completion_without_wait`——不等就是发起即走，没有「等到够数就收工」这回事）；`independent=true`
却配了多实例提前收工 `completion`（`mi_completion_with_independent`——提前收工会砍掉你要求独立的子）。

**旧字段 `is_synchronous` 已删除，写了发布报错**（`call_activity.legacy_is_synchronous`）——它从未被
引擎消费过，别再生成它。

## 清单每条都要走一遍（按数据展开的子流程）

「名下资产逐项交接」「订单行逐条审核」这类需求：清单长度不固定，但每一条都要走同一套
步骤（可含审批/等待），每条还要单独追踪——用 `call_activity` 的 `multi_instance.items`，
**不要**在一个节点里写循环，也**不要**给每条复制一个节点：

- `items` 每项一个 CEL 表达式，须返回数组，多个表达式按书写顺序拼接；数据不去重。
- 输入映射里用 `item`（当前这一条）和 `index`（第几条，从 0 起）；子流程的审批人可以写
  `asset.keeper` 这种字段选择（子流程把 `asset` 声明成 `type: "object"`）。
- 输出按条目顺序收回成列表（失败/未完成位是 null）；空数组＝节点直接跳过。
- 某一条出错其余照跑；整体算不算失败由 `completion` 公式决定——`"child_failed > 0"`＝一有失败
  就提前收工（终止其余）；缺省 `all` 等全部结算。
- `items` 与按人展开的 `subjects` 二选一；按人只有 `subject`、按数据只有 `item` / `index`，
  交叉用发布期就拦。

子流程（`asset_confirm`，保管人确认自己名下的一项）：

```json
{
  "code": "asset_confirm",
  "name": "资产确认子流程",
  "variables": [
    {
      "name": "asset",
      "type": "object"
    },
    {
      "name": "seq",
      "type": "number"
    }
  ],
  "nodes": [
    {
      "code": "start",
      "name": "开始",
      "kind": "start"
    },
    {
      "code": "confirm",
      "name": "保管人确认",
      "kind": "user_task",
      "assignee": "asset.keeper"
    },
    {
      "code": "end",
      "name": "结束",
      "kind": "end"
    }
  ],
  "flows": [
    {
      "source": "start",
      "target": "confirm"
    },
    {
      "source": "confirm",
      "target": "end"
    }
  ]
}
```

父流程（`assets` 有几项就开几个子流程，结果按条目顺序收回）：

```json
{
  "code": "asset_handover",
  "name": "离职资产交接",
  "variables": [
    {
      "name": "assets",
      "type": "list",
      "label": "名下资产"
    },
    {
      "name": "receipts",
      "type": "list"
    }
  ],
  "nodes": [
    {
      "code": "start",
      "name": "开始",
      "kind": "start"
    },
    {
      "code": "each",
      "name": "逐项资产确认",
      "kind": "call_activity",
      "process_code": "asset_confirm",
      "multi_instance": {
        "items": [
          "assets"
        ]
      },
      "input_mappings": {
        "asset": "item",
        "seq": "index"
      },
      "output_mappings": {
        "receipts": "asset.code"
      }
    },
    {
      "code": "end",
      "name": "结束",
      "kind": "end"
    }
  ],
  "flows": [
    {
      "source": "start",
      "target": "each"
    },
    {
      "source": "each",
      "target": "end"
    }
  ]
}
```

## 非直线路径必读：撤回 ≠ 驳回，重跑 ≠ 回滚

在给用户开放「撤回」或编写带外部副作用的流程前，**必须**把这一段讲给开发者听（这是最容易出线上事故的非直线情况）：

- **语义边界**：撤回 = **已经办理过的人手动收回自己的那次 `approval + agree`**，流程回到他自己的节点重办。例如 `A→B→C→D`，已办的 A 或 B 可撤回；C 没办过不能撤到 A/B（C 要回退走 `reject` 驳回）。不支持「撤回 reject」，系统节点也不提供单独撤回入口。
- **下游会重跑，不是只取消未完任务**：宿主在业务代码里判断某人有没有撤回权限，引擎不再用「下游已进展」替业务拦截。撤回后，下游在途待办被取消，流程再次走到下游时已办过的节点**也会重跑**；`replay_safe` 已弃用不再拦截。变量快照不回滚，重跑读取当前变量。
- **外部副作用与补偿**：付款、扣库存、调第三方接口、已发传阅件不会因为数据库事务或撤回而自动回滚；重做时可能执行第二次。**首选方案**是让外部补偿走 **outbox 事件消费者**（订阅撤回相关事件、按 event_id 幂等消费、异步执行冲正/补偿）。不禁止在自定义行为的 `on_withdraw(ctx, reason)` 钩子里直接调外部接口，但它只是 **best-effort**。
- **撤销钩子失败不阻断撤回**：`on_withdraw` 抛错时，引擎在保存点里回滚该钩子的库内修改并截断其事件，**撤回本身照常完成、源节点照常重新激活**，同时落一条 `node_withdrawal_failed` 事件（详细错误在 payload 里），交开发者或管理员排查处理。不要假设「撤回失败=什么都没发生」或「撤回成功=外部已冲正完毕」。`performs_external_work=True` 的自定义节点未覆写 `on_withdraw` 时，注册时会收到 WARNING。模拟实例不执行 `on_withdraw`。
- **留痕与一票一撤**：撤回不会改写原 `agree` 行，而是追加一条 `outcome="withdrawn"` 历史行（关联原历史行），所以历史时间线能完整看到「同意→撤回→再同意→再撤回」。有效表决和 `prev_task` 会排除已撤票；同一张原票只能撤一次，但重办产生新票后可以继续撤。
- **串行会签与等待节点**：串行会签允许撤回——撤回人重新成为当前棒，其后席位（含已办的后缀）按 `serial_roster` 快照在新令牌上依次重办，上游不重办。等待节点重跑会开启新轮次订阅：旧订阅置为 `superseded`（保留行但不再参与 `message_id` 防重），旧 `message_id` 回调在新轮次仍可正常送达；正常未撤回的 `matched` 订阅仍防重。`call_activity` 在途被取消会连带取消其未完结子实例树（`"independent": true` 的子实例除外——它不跟父死，见「子流程：等不等、独不独立」节）。

## 任务动作：别自己写状态机

服务端已算好每个任务此刻能做什么：`task.available_actions`（complete / reject / transfer / assist / add_countersigner / consult / unclaim）。UI 按这个列表渲染按钮，不要自己从 state 推断。

```python
tasks = engine.task.list_tasks(assignee="u_bob")        # 也可 instance_id= / candidate=（认领池）/ state=
t = tasks[0]
engine.task.complete(t.id, actor="u_bob", comment="同意", variables={"k": "v"})
engine.task.reject(t.id, actor="u_bob", comment="缺发票", variables={"reject_reason": "缺发票"})
engine.task.get_task(t.id)      # 查不到/已办结 → 返回 None（先判 None 再用！）
```

- `actor` 每次都要传——这是审计链的根，历史行、事件、通知都归因到它。
- 驳回理由这类「下游还要读」的字段走 `variables` 写进流程变量，重报后仍可读。
- 候选池任务（`candidate_groups` 配了组引用；组引用放这里，`assignees` 位写组引用是发布期错误）先 `claim` 认领再办；`list_tasks(candidate="u_bob", assignee="")` 查「仍在池内可认领的」（候选维度默认含已被认领的任务，见下方契约 1）。
- 实例被暂停或挂起（故障单待处理）时，该实例待办的 `available_actions` 是空集（动作表与
  入口守卫同判据，照表渲染按钮不会出现必报错项）——UI 显示「暂无可做动作」；要区分原因，
  查实例状态（`engine.runtime.get_instance(iid).state`）给「已暂停／待管理员处理」的说明。

## 待办中心契约（有可挂载参考实现可抄）

> 周边工程（本参考实现、designer、脚手架模板）不在 wheel 里：用 `procedo assets fetch` 取 sdist 再拷改，详见下方「[周边工程怎么取](#周边工程怎么取待办中心--designer--脚手架)」。

参考实现：`examples/todo_center/`——`todo_center.py`（**H 宿主面**：登录、单据表、发起、表单模型与实例详情、页面壳）+
同目录 `procedo_host.py`（**E 待办路由模块**：与脚手架模板 `app/procedo_host.py` 逐字节一致，纯 JSON 端点、
支持 `api_prefix`，可 `app.include_router(...)` 挂载）+ `static/`（外置页面壳与共享 PUI 基座）。
`uv run uvicorn examples.todo_center.todo_center:app --port 8021` 直接跑（经理审批→大额进财务候选池→知会）。
默认脚手架模板的主应用 `/` 也已内置这套富待办页面（E 路由在 `app/procedo_host.py`、页面壳在 H 的
`app/main.py` 与 `static/todo-center/`），直接 `scaffold new` 即可使用；移动端入口 `/m`
（`static/todo-center/mobile.{html,css,js}`）与桌面端共用同一 BOOT 与 JSON 端点（同源数据）。
无论生成还是抄改，都必须满足六条契约：

1. **待办按登录人过滤**：`list_tasks(assignee=当前用户)`，候选池用
   `list_tasks(candidate=当前用户, assignee="")`——`assignee=""` 才是「仍在池内」；
   不传会把别人已认领的任务也列出来。永远服务端过滤，前端不自行筛选。
2. **动作按钮只从 `available_actions` 渲染**——包括「空集」：任务被软挂起时（如等咨询
   意见交回）动作表是空的，UI 显示「暂无可做动作」，不要自己猜该显示什么。
3. **候选池任务先 `claim` 再办**。「没认领就办」让引擎的候选守卫答（409，文案指路）；
   「办别人的任务」应用层答 403。
4. **驳回理由必填**，且经 `variables` 回写（如 `reject_reason`）——重报后申请人要能看到。
5. **`actor` 取自你的登录态**（参考实现的 `?as=` 是演示假登录），绝不收客户端裸传。
6. **办事的人≠被指派的人一律 403**——引擎按设计不做这个校验（见下方安全前置条件），
   你的应用必须拦。

## 流程图怎么看（轻=Mermaid，重=designer 源码嵌入）

**轻选项——Mermaid 文本导出（零依赖，默认先用这个）**：

```bash
uv run procedo graph flows/expense.json     # 直接输出 flowchart 文本
```

或代码里 `export_mermaid(definition)`（`from procedo.api import`）拿到文本，粘进任何
Mermaid 渲染器（GitHub Markdown 原生渲染）。形状：start/end 圆角、branch 菱形、
条件边带公式标签、缺省边虚线、多实例/候选池有标注。**它是只读投影**——改图必须改
定义 JSON，Mermaid 不可回导。

**重选项——designer 源码嵌入（要交互审图/实例审计/模拟时才上）**：

designer（React Flow 画布：流程图、实例令牌链、时间线、路由决策、模拟）按
**源码分发**——仓库 `designer/` 目录就是全部源码，直接拷进你的应用改造（它是给
开发者改的，不是装的黑盒）。接法两步：

1. 后端把设计器 API 挂成独立子应用：
   设计器后端为示例工程（不在 wheel）：先 `procedo assets fetch` 取 sdist 或拷 `examples/web/` 进宿主，再
   `from <拷贝包>.app import create_designer_app; app.mount('/designer', create_designer_app(engine))`
   （与你装配好的引擎同源——自定义函数/节点全跟着走；路由 / `app.state` / 错误处理器隔离在 `/designer`
   子树内，不覆盖宿主自己的错误映射与 state；直接 `register_designer_routes(宿主 app, ...)` 会覆盖它们）；
2. 前端 `mountProcedoDesigner('#el', { apiBase: '/designer', mode: 'readonly', definitionCode: 'expense_claim' })`
   （`designer/src/embed.tsx`；`readonly` 是缺省安全态）。**`apiBase` 是 `/api` 之前的前缀**——`api.ts`
   各 URL 自带 `/api/...`：同域根路径留空 `''`，API 挂在 `/designer` 就传 `'/designer'`（实际请求
   `/designer/api/...`），传 `'/api'` 会拼成 `/api/api/...`。

三条边界须知（`register_designer_routes` docstring 同文）：设计器的**模拟实例写宿主库**，
不想要就传一个内存引擎给它；CORS 与鉴权归宿主中间件（`readonly` 是 UI 模式不是鉴权）；
前端产物用 `npm run build:lib`（或 sdist 内预构建的 `designer/dist-lib/`）由宿主**显式**挂静态目录。
脚手架模板的 `app/procedo_designer.py` 已把「子应用 + 产物挂载 + 只读页面 `/designer-view?code=<code>` +
待办详情入口」收成一个 `mount_designer`，产物目录用 `PROCEDO_DESIGNER_LIB` 指定；参考实现
`examples/todo_center` 的详情页即带「查看流程图」链接。


## 周边工程怎么取（待办中心 / designer / 脚手架）

引擎本体和**无头周边助手**在 wheel 里（`pip install procedo`）；但**参考实现、脚手架模板、前端画布源码不进 wheel、随 sdist（源码包）分发**。分界原因：辅助工程大概率要被你定制修改，打进包收进 `site-packages` 就不好改了（完整拍板见 `docs/product/surrounding-delivery-design.md`，手册见 `docs/manual/13-surrounding-assets.md`）。

### 版本对齐与取回（一条命令）

`procedo assets fetch` 会自动按**你已安装的 `procedo` 版本**（`importlib.metadata.version("procedo")`）去 PyPI 或内网镜像下载对应 sdist 并解包（**只下载解包，绝不安装**；取包链三级回退：PyPI JSON API → PEP 503 simple HTML 直链 → `pip download --no-deps --no-binary :all:`）：

```bash
# 1. 取与当前引擎同版本的周边源码到 ./vendor/procedo-src（目录须不存在或为空）
uv run procedo assets fetch --dest ./vendor/procedo-src
#    离线锁版本 / 内网镜像：--version 0.5.1 --index-url https://<你的镜像>/simple

# 2A. 直接用脚手架生成项目（推荐：自带锁文件，以后可 check / apply）
uv run procedo scaffold new ./my-flow-app --from ./vendor/procedo-src --with todo-center
#    --with designer 只在锁文件记 designer 来源并打印取法，不拷前端源码

# 3. 引擎升级后：重取新 sdist → check 看差异 → apply 快进（先 dry-run）
uv run procedo assets fetch --dest ./vendor/procedo-next --version 0.5.1
uv run procedo scaffold check ./my-flow-app --from ./vendor/procedo-next
uv run procedo scaffold apply ./my-flow-app --from ./vendor/procedo-next --dry-run
```

### 解包目录路径表（相对 sdist 根目录）

| sdist 内路径 | 是什么 | 怎么用 |
|---|---|---|
| `examples/todo_center/` | 可挂载 Web 待办中心参考实现（H `todo_center.py` + E `procedo_host.py` + 外置 `static/` 页面，调 `hostkit`） | 默认脚手架模板 `/` 已内置同源页面；单独拷改参考或 `scaffold new --with todo-center` 拷入 `reference/` 对照 |
| `examples/org_directory/` | 组织目录参考实现（6 张 org 表独立 Base，`open_directory(url)` 装配，实现 `OrgDirectoryLike` 四方法） | 直接实现 `EngineConfig.org` 端口或拷改此示例（宿主有自己的组织表时实现端口即可）；`--with org-directory` 拷入 `reference/org_directory` |
| `examples/rest/` | 对外 `/v2` REST 传输面参考实现（FastAPI，自带鉴权头约定与内置轮询开关） | 拷 `examples/rest/` 改路由与鉴权，或把路由逻辑移植到非 FastAPI 框架；`--with rest` 拷入 `reference/rest`（运行另装 fastapi/uvicorn，内置轮询另装 `procedo[jobs]`） |
| `examples/web/` | 设计器后端与试算 API 参考实现（草稿用文件型 `DraftStore`，不写宿主库草稿表） | 拷 `examples/web/` 进宿主挂载 `register_designer_routes`；`--with web` 拷入 `reference/web`（运行另装 fastapi/uvicorn） |
| `examples/mcp/` | MCP stdio 服务壳参考实现（调 wheel 内 `procedo.contrib.mcp` 的 21 工具契约） | 自研 MCP 传输/会话治理时照壳改或重写；`--with mcp` 拷入 `reference/mcp`（运行另装 `mcp>=1.10.1,<2`） |
| `scaffold/templates/` | 脚手架模板源（`python-fastapi`：`manifest.json` 标 E 引擎接线面 / H 宿主业务面） | 一般不手拷，走 `procedo scaffold new --from <解包目录>` |
| `designer/` | 流程图可视化与实例审计设计器源码（另含免 Node 构建的 `dist-lib/` 预构建产物；sdist 已排除 `node_modules`/`dist`/`.vite`） | 拷 `designer/` 进仓库改造，或用 `dist-lib` 直接挂载；后端挂 `register_designer_routes`（见上一节） |
| `conformance/` | 契约套件 world 测试夹具的仓库镜像（与 wheel 内 `procedo/contrib/conformance/world/` 逐字节一致） | 仅作查看对照；跑套件直接用包内 world，无需先取 sdist |

### 三条纪律 + 一条禁令

1. **拷进自己项目再改，不 import 解包目录**：参考实现和模板是「给你改的起点」，运行代码里不要 `import examples.*` 或依赖 `vendor/` 里的文件路径。
2. **保留首行版本戳**：参考实现文件第一行形如 `# procedo-reference: todo_center@0.5.1`（只写版本；内容 sha256 由 `.procedo/scaffold.lock.json` 记）。删了版本戳，日后就不知道这份副本对应哪个上游版本。
3. **改完跑契约套件验收**：改了接线面或抄了待办面之后，跑 `procedo conformance run`（见下）绿了才算接好。
- ❌ **禁令**：不要执行 `pip install --no-binary :all: procedo`（或 `uv pip install --no-binary`）来「装周边资产」——`--no-binary` 只是把 sdist 现场构建成 wheel 再装进 `site-packages`，**装进去的仍是纯净 wheel，周边工程照样不在包里**。要周边资产就用 `procedo assets fetch`。

### 脚手架与契约套件命令速查（均已实测）

- `procedo scaffold new <目录> [--from <sdist解包目录>] [--template python-fastapi] [--with todo-center|designer|org-directory|rest|web|mcp]`（`--with` 可重复或逗号分隔；拷入项均落 `reference/<目录>` 且不含 tests，`designer` 只记版本来源）：不传 `--from` 时从 PyPI 自动取当前版本 sdist；会写 `.procedo/scaffold.lock.json`（`procedo` 记引擎包版本、`source.version` 读源 `pyproject.toml`、`designer.version` 读源 `designer/package.json`（缺失记 `unknown`）、`template` 记 `{name,version}`、`files` 表记 `owner: engine|host` 与 sha256、`project` 记项目名供占位重渲）。`assets fetch` 按完整文件名精确匹配目标版本并在每级回退中核验包内版本，损坏或版本不符自动进下一级。
- `procedo scaffold check [目录] [--from <新sdist目录>] [--format text|json]`：四态 `unchanged`（未变）/ `upstream_changed`（上游变了）/ `local_modified`（本地已改）/ `conflict`（两边都变了，或本地改过但上游已删），另报上游增删两态 `upstream_added`（上游新增）与 `upstream_removed`（上游已删）；不给 `--from` 时离线只查本地改动（全标 `upstream_unknown=True`，绝不误报增删）。
- `procedo scaffold apply [目录] --from <新sdist目录> [--dry-run]`：**只自动快进 E 文件中的 `upstream_changed` / `upstream_added` / `upstream_removed`（上游修改、上游新增、上游删且本地未改的项）**；H 文件（含 H 的新增/删除）和一切冲突只给 diff 报告绝不写盘增删改。**只有未处理清单为空时才推进锁内 `template.version`**（有未解决项时保留原版本号、仅更新已快进文件的哈希记录）。真跑要求项目已 git 初始化且工作区干净（`--dry-run` 不要求），跑完提示执行契约套件。
- 契约套件先装额外依赖：`uv pip install "procedo[conformance]"`（或 `pip install "procedo[conformance]"`，含 pytest + httpx + fastapi）。然后写 `procedo-conformance.json` 指向你的宿主：
  - `app`：`base_url`、`auth`（四型 `query`/`header`/`bearer`/`login`，如 `{"type":"query","name":"as"}` 或 `{"type":"header","name":"X-Actor"}`）、`routes`（`todos`/`act`/`evidence` 默认已有路径，可按宿主改写；`done`/`withdraw`/`page` 按需补配）、`fields`（返回 JSON 字段映射：`items`/`task_id`/`actions`/`claimable`/`instance_id`）；
  - `oracle`（也接受别名 `engine`）：`{"mode":"db","db_file":"..."}`（套件直连同一 SQLite 库核对引擎真值，**测试库专用**；另有 `python` 模式配 `factory="pkg.mod:fn"` 返回引擎，或 `rest` 模式走 REST `/v2` 面取真值）；
  - 顶层 `hidden_actions`（宿主有意隐藏的已知动作列表，C3 剔除）与 `allow_withdraw`（默认 `true` 跑 C12；宿主不开撤回则设 `false` 并在 `waivers` 写理由豁免 C12）；
  - `world`：`{"start":"engine"|"host"}`（`host` 档配 `host_start` 指向你的业务发起接口，默认 body `{"amount":8000,"reason":"conformance"}`）；
  - `waivers`：`unavailable` **默认算失败**；只有 `waivers` 里为判例 id 写了非空理由才豁免——报告显示 `waived`（未覆盖数）但 `ok=True`。豁免是显式债务，写明理由并尽快补端点销账。
- 执行入口二选一：`procedo conformance run -c procedo-conformance.json`（有失败或未豁免 unavailable 退出码 1；加 `--format json -o report.json` 出结构化报告）；或 CI 里 `PROCEDO_CONFORMANCE_CONFIG=... pytest --pyargs procedo.contrib.conformance`。
- 套件自检：`procedo conformance selftest` 跑 BadHost（8 个坏味道开关：7 个精确打红对应单判例，`everything_500` 精确打红 C8 与 C12），证明判例不是永远绿的橡皮图章。13 条判例明细见 `docs/manual/13-surrounding-assets.md`。

## 错误处理表

| 异常 | 含义 | 应用怎么接 |
|---|---|---|
| `TaskNotAvailableError` | 任务不存在/已办结/已转移 | 当 409。重复提交的幂等重放会命中它，属正常 |
| `LockConflictError` | 并发写冲突 | **可重试**：稍候重试同一命令即可 |
| `DefinitionConflictError` | 并发 deploy 撞版本 | 重试 deploy |
| `InputContractError` | 启动变量不符 `input` 契约 | 当 422，修请求参数 |
| `ParticipantCountMismatchError` | 单人节点解析出多名 | 定义错误：改用 `assignees` + `multi_instance` |
| `EngineExecutionError` | 运行期技术故障（公式求值错、handler 炸） | 实例已自动挂起并留故障单；用 resolve 族动作恢复，别重新发起 |
| `InstanceNotFoundError` | 实例不存在 | 当 404 |
| `DuplicateStartError` | 启动 `idempotency_key` 重复 | 当「已启动」处理，改查原实例 |

所有命令是原子的：失败整体回滚，库里不会留半成品。

## 安全前置条件（引擎不做，你必须做）

引擎按设计**不校验「办事的人＝被指派的人」**——它如实归因（`acted_by`）但不拦截。你的应用必须：

1. 任务动作入口校验当前用户与 `task.assignee` 一致，不一致回 403；
2. `actor` 取自可信的登录态，绝不直接收客户端裸传；
3. 展示层按 assignee 过滤待办（`list_tasks(assignee=当前用户)`）。

## 定时与后台（超时类功能的前提）

deadline 提醒/超时改派/等待到期由 Job 驱动，需要有人在跑调度：

- 嵌入式应用：启动时 `engine.jobs.start()`（需先装 `procedo[jobs]`；不想装 APScheduler 可用外部 `procedo tick` 定时器），关停时 `engine.jobs.stop()`；
- 或旁路进程跑 `procedo tick`（独立 worker，多副本安全）。

没有它在跑，超时类 Job 只会排队不动，且**不会报错**——「超时没生效」九成是这个。

## 发布前校验与验收闭环

命令行一行就够（不碰库）：`uv run procedo validate flows/purchase_request.json`——零警告零错误时输出
「✓ … 校验通过」、退出码 0；有任何警告或错误就逐条列表（级别 / 规则 / 位置 / 说明）、退出码 1。
要拿结构化结果用 Python：

```python
issues = validate_definition(spec, create_registry(),
                             org_configured=True,
                             expression_functions=cel_vocabulary(org))
# 注意：registry 是第二个位置参数，必传！
# ValidateIssue 读 .level / .rule / .message / .node / .flow（没有 .code 属性）
```

验收三步，做完才算集成完成：
1. **单测**：直接用引擎 API 走剧本——发起、逐任务按人办结、断言终态与变量。
2. **e2e**：起真实服务走 HTTP 把两笔典型单（走不同分支）办完；用 `engine.history` 三面出证据——`task_history`（谁几点办的）、`route_decisions`（每个条件边求值结果与选中边）、`events`（事件流）。这就是「流程真跑通」的证据文件。
3. **场景回归**：每个分流一份场景脚本，`procedo scenario run` 全绿才算过（写法见「从需求到流程」
   第三步，退出码 CI 友好）；或 `engine.runtime.simulate(code, controls=...)` 不落真实实例预演一遍。

## 收尾清单（集成最后一公里，最容易断）

- [ ] 测试全绿
- [ ] e2e 证据文件已生成并可复查
- [ ] README 写了怎么起服务、怎么造数据
- [ ] `git commit`（哪怕演示项目）

## 反模式（每条都有真实事故）

- ❌ 应用里自己维护「现在轮到谁」的状态字段——引擎就是干这个的，双写必漂移。
- ❌ import `procedo` 内部模块——只准用 `procedo.api` 与 `procedo.contrib.cel_vocabulary`，内部路径随时重排。
- ❌ 定义写 YAML 或手画图——只有 JSON；画布产物（Mermaid）只可读不可回导。
- ❌ 把流程变量当业务数据库——单据本体放你自己的库，流程变量只放路由/判断需要的字段。
- ❌ 以为改了定义会影响在途实例——在途走旧快照；要收场用管理员动作，别改定义。
- ❌ 用事件做强一致联动——事件至少一次投递且可能延迟；权威状态永远查 `history`/`runtime` 面。
- ❌ 把撤回当成「撤回消息/撤销事务」——撤回会让下游重跑，外部动作可能已经发生两次；没想好幂等键和 outbox 补偿就不要开放撤回按钮。
- ❌ 跳过 `org` 或 `expression_functions` 装配——取人全部会在运行期才炸，发布期毫无提示。

## 深读入口（按需展开）

- `docs/manual/`：03 定义 / 05 表达式 / 06 任务 / 07 实例 / 08 异步消息 / 09 观察审计 / 11 部署
- `docs/API.md`：四服务全 API 参考
- `docs/product/kernel-v2/behavior-withdraw-redesign.md`：撤回与节点撤销契约重构方案（重跑语义、追加留痕、钩子隔离、`superseded` 防重）
- `docs/product/kernel-v2/sync-invocation-design.md`：同步调用 + 响应契约的设计稿（**部分作废**：顶层 `invocation` 声明、`InvocationNotSupportedError` 与 `invocation.sync.*` 校验已随同步异步收口批删除；`response` 契约与结果信封部分仍准确）
- `docs/product/kernel-v2/assign-and-error-handling-design.md`：赋值节点与出错处理的完整语义（回滚范围、`on_exit` 不跑、校验规则、模拟故障注入）
- `docs/integration.md`：部署、运维、日志接入
- `examples/`：可抄模板——`04_expense_claim.json`（报销全要素：分支+会签+驳回+传阅）、`05_timeout_reassign.json`（超时改派）、`todo_center/`（可挂载待办中心参考实现，见上方契约）
