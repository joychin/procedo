# 03 画流程：定义（完整参考）

本章是流程定义的**数据结构参考**：顶层字段、九种节点、连线、嵌套配置对象，
逐表给出字段含义与是否必填。定义的**发布与版本管理**（deploy 管线、破坏性
判定、更新策略）单独在第 4 章讲——本章只管「怎么把图画对」。

## 先说清楚：「必填」有三层

字段是否必填，引擎里分三层，表格里分别标注：

| 层 | 含义 | 缺了会怎样 |
|---|---|---|
| **装载必填** | pydantic 模型无默认值 | `load_definition` 直接抛错，模板根本读不进来 |
| **校验必填** | 设计期校验 ERROR | `deploy` 被拦，报规则编码与定位 |
| **事实必填** | WARNING 或运行期才爆 | 能发布，但跑起来会挂起出故障单，别依赖 |

另一个装载性质：**顶层与嵌套配置对象对未知字段报错**（拼写错误当场拦下），
但**节点对未知字段是收进扩展袋**（保留往返无损、引擎不解释）——所以把配置
写错位置（比如会签出口写在节点顶层）不会报错、只会静默不生效，校验器为此
设了 `user_task.exit.misplaced` 拦已知单点、`node.field.unknown`（WARNING）
点名全部声明外字段：拼错的键从「静默失效」变「发布期留痕」，宿主自定义
数据请放 `properties`（声明字段，不触发）。

## 两种写法，同一种东西

流程定义是一张**有向图**：节点（nodes）+ 连线（flows）。它有两种写法，产物完全同构：

- **JSON 模板**：一个 `.json` 文件就是一张图纸。适合放 git 管理、给设计器编辑、
  被 AI 生成。仓库 `examples/` 下有现成例子。
- **FlowBuilder**：Python 链式构建器。适合在代码里组装（尤其要参数化生成时），
  `build()` 出来就是 `ProcessDefinition`。

同一张图，两种写法对照。下面与 `examples/01_simple_approval.json` 的节点、连线编码完全一致
（文件里另有 `version: 1`、`status: "published"` 两个字段，装载时会被版本模块接管，此处略去）：

```json
{
  "code": "simple_approval",
  "name": "串行审批（示例 01）",
  "nodes": [
    { "code": "start",   "name": "发起",     "kind": "start" },
    { "code": "manager", "name": "经理审批", "kind": "user_task", "assignee": "'u_manager'" },
    { "code": "finance", "name": "财务复核", "kind": "user_task", "assignee": "'u_finance'" },
    { "code": "end",     "name": "结束",     "kind": "end" }
  ],
  "flows": [
    { "source": "start",   "target": "manager" },
    { "source": "manager", "target": "finance" },
    { "source": "finance", "target": "end" }
  ]
}
```

```python
from procedo.api import FlowBuilder

definition = (
    FlowBuilder("simple_approval", "串行审批（示例 01）")
    .start("start", "发起")
    .user_task("manager", "经理审批", assignee="'u_manager'")
    .user_task("finance", "财务复核", assignee="'u_finance'")
    .end("end", "结束")
    .connect("start", "manager")
    .connect("manager", "finance")
    .connect("finance", "end")
    .build()
)
```

> 直接读仓库文件最省事：`load_definition_file("examples/01_simple_approval.json", create_registry())`
> 读进来的就是这份定义（上面 `.build()` 产出的模型字段默认值与文件装载结果一致，只是文件里显式写了 `version`/`status`）。

注意 `assignee: "'u_manager'"` ——取人字段的值是 **CEL 表达式**，字面量的人名要带引号
（`'u_manager'` 是字符串字面量，`u_manager` 是变量引用）。第 5 章专门讲表达式。

两条装载路径：

```python
from procedo.api import create_registry, load_definition, load_definition_file

definition = load_definition_file("examples/01_simple_approval.json", create_registry())
definition = load_definition(json_dict_or_text, create_registry())   # 内存态 / CI 生成
```

装载时未知 kind 直接抛 `UnknownNodeKind`（设计期拦截）；`version` 字段被忽略
（版本由 deploy 判定，不靠手填）；老模板里的 `status: "draft"` 视同 published。

## 顶层字段全表（ProcessDefinition）

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `code` | str | **装载必填** | — | 定义代码，业务身份——版本与实例都挂在它下面 |
| `name` | str | 可选 | `""` | 显示名 |
| `major` / `revision` | int | 可选 | 1 / 1 | 版本号。**deploy 时自动覆写**，手填不算数 |
| `status` | str | 可选 | `published` | 只读状态（published / retired）；draft 已取消 |
| `input` | JSON Schema 对象 | 可选 | 无契约 | 输入契约，三边界把关（见下文） |
| `deadline` | 对象 | 可选 | 无时限 | 实例级时限（子字段见下表） |
| `start_on_message` | 列表 | 可选 | `[]` | 消息启动声明（子字段见下表；第 8 章细讲） |
| `response` | 对象 | 可选 | 无 | 流程响应契约——流程结束返回什么（子字段见下表） |
| `nodes` | 节点列表 | 校验必填非空 | `[]` | 必须恰好一个 start（`structure.start.count`）且至少一个 end（`structure.end.missing`） |
| `flows` | 连线列表 | 可选 | `[]` | 连线（见下文「连线与路由」） |
| `variables` | 列表 | 可选 | `[]` | 流程变量声明（见下文「变量声明」） |
| `layout` | 映射 | 可选 | `{}` | 画布坐标 `{节点code: {x, y}}`——纯展示，引擎不消费，**不参与内容哈希**（挪画布不算新版本） |

三个嵌套配置对象的字段：

**实例级时限（`deadline`）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `after_minutes` | int | **装载必填**（>0） | — | 整单最大存活分钟数，发起时物化 deadline_at |
| `strategy` | str | 可选 | `mark` | 到点处置：`mark` 打标继续跑 / `cancel` 作废 / `terminate` 终止 |

**消息启动声明（`start_on_message` 的每一项）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `name` | str | **装载必填** | — | 消息名——发布同名消息即发起实例 |
| `correlation_key` | str | 可选 | `""` | 关联键（空＝消息名命中即启动；配了则发布方须带相同关联键，防串单） |
| `input_mappings` | 映射 | 可选 | `{}` | 载荷 → 启动变量（右侧表达式在 `payload.*` 上下文求值） |
| `start_user` | str | 可选 | `""` | 发起人表达式；缺省合成 `message:{name}` |
| `business_key` | str | 可选 | `""` | 业务键表达式 → 实例 business_key |

**流程响应契约（`response`）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `mappings` | 映射 | 可选 | `{}` | 返回数据：字段名 → CEL 表达式，**流程结束那一刻**按当时的变量求值（可用 `now`/`initiator`/`instance.*`/`node("code")`/`prev_task`，不可用 `task.*`）；裸变量名缺键得 `null`，其余表达式求值失败＝技术故障 |
| `data_schema` | JSON Schema 对象 | 可选 | 无 | 返回数据的契约；不合格＝技术故障 |
| `code` / `message` | str | 可选 | `""` | 流程级默认响应码/描述（字面量；空＝成功 `0`/`success`、失败 `1`/`failure`） |

结果形状：`{"outcome": "success"|"failure", "code": …, "message": …, "data": {…}}`，
completed 实例恒有（取消/终止为 `null`）；`process_completed` 事件载荷也带 `result`。

**流程变量声明（`variables` 的每一项）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `name` | str | **装载必填** | — | 变量名（不可与保留标识符重名） |
| `type` | str | 可选 | `"string"` | string / number / boolean / list / object（object＝JSON 对象，按数据展开的子流程接收「当前这一条」时常用） |
| `label` | str | 可选 | `""` | 显示名 |
| `sample` | 任意 | 可选 | 无 | 示例值（设计器试算的取样默认值，由前端装配；引擎侧不消费，与 type 的一致性无校验） |
| `searchable` | bool | 可选 | `false` | 值同步进检索索引（**仅 string/number/boolean 可标**）；集合变化＝破坏性变更（R2） |

## 所有节点共有的字段（FlowNode 基类）

`nodes` 数组里的每个对象，无论什么 kind，都有这些基类字段：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `code` | str | **装载必填** | — | 节点代码，图内唯一——事件、任务、路由审计都用它定位 |
| `kind` | str | **装载必填** | — | 节点类型（九种内置或已注册的自定义类型），未知值装载即抛 `UnknownNodeKind` |
| `name` | str | 可选 | `""` | 显示名 |
| `advance_policy` | str | 可选 | `null`（行为等同 any） | 汇聚策略：`any`＝任一入边到达即激活（同批兄弟臂竞速取消）；`all`＝全部到齐才激活。只在多入边节点上有意义；`cc_task` 缺省 any（显式配置同样生效） |
| `hooks` | 对象 | 可选 | 空对象 | 声明式钩子 `{on_enter/on_exit/on_cancel/on_fail: {handler, params}}`（第 10 章）；`handler` 名必填 |
| `properties` | 映射 | 可选 | `{}` | 扩展袋——放 UI / 外部系统的附加配置，引擎不解释 |

## 九种内置节点逐个讲

### start / end：起终点

```json
{ "code": "start", "name": "发起", "kind": "start" }
```

```json
{ "code": "end", "name": "结束", "kind": "end", "outcome": "failure", "response_code": "REJECTED" }
```

`end` 有三个可选字段：`outcome`（业务结果 `success`/`failure`，缺省 success——**实例状态恒为
completed**，业务被拒不是系统故障）、`response_code` / `response_message`（覆盖流程级默认响应码/
描述）。多个结束节点可以各表示一种结局（「通过」「驳回」各一个终点）。
结构规则（都是**校验必填**级）：恰好一个 start（`structure.start.count`）、
start 不允许有入边、至少一个 end（`structure.end.missing`）、end 不允许有出边。
**到达 end 即完成实例**——end 缺省 `any`：首支到达即完成，其余在途令牌（汇聚到 end
的竞速臂，以及走向另一个结束节点、分流后未汇聚的分支）一并收尾取消
（`node_cancelled` 的 `by` 分别为 `racing` / `instance_completed`）；实例完成后路由
不再继续激活。想让所有分支到齐再完成，给 end 配 `advance_policy: "all"`。

### user_task：人工审批（最常用）

人工节点，进入时按取人字段生成待办。**四个取人槽位**（每项都是 CEL 表达式）：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `assignee` | str | 四槽**至少配一个**（全空＝WARNING `user_task.no_participant`，运行期按 `no_participant_policy` 兜底） | 无 | 单人办理（一个表达式；运行期解析出多人＝技术故障挂起，表达式在设计期数不出人头） |
| `assignees` | 列表 | 同上 | `[]` | 多人列表（配合 `multi_instance` 做会签） |
| `candidate_users` | 列表 | 同上 | `[]` | 候选人池——求值出的人可 `claim` 认领（第 6 章） |
| `candidate_groups` | 列表 | 同上 | `[]` | 候选组池——组引用（如 `'role:finance'`）认领时按目录判归属 |

其余字段全表：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `multi_instance` | 对象 | 可选 | 无（＝单任务） | 会签配置（子字段见下表；第 6 章细讲） |
| `reject_target` | str | 可选 | 无（解析顺序：显式 target > reject_target > 来源节点） | 驳回回退的目标节点 code（不可指向不存在的节点或 `wait` 节点） |
| `priority` | int | 可选 | `50` | 待办优先级，范围 `0–100`（仅 `user_task` 有这个字段，其他 8 种节点没有） |
| `auto_pass_originator` | bool | 可选 | `false` | 发起人自己是办理人时自动通过 |
| `auto_pass_previous` | bool | 可选 | `false` | 上一站办理人再次遇到时自动通过 |
| `auto_pass_participated` | bool | 可选 | `false` | 本节点已办过的人（重回合）自动通过 |
| `originator_to_manager` | bool | 可选 | `false` | 发起人在办理人名单里时，这一席交给其上级（**换人**，不是跳过）；与 `auto_pass_originator` 互斥；上级查无或已在名单＝该席位撤销；需要组织目录（含 `manager_of`） |
| `no_participant_policy` | str | 可选 | `"raise"` | 取人解析为空：`raise`（挂起+故障单）/ `to_admins`（目录 admin 兜底） |
| `deadlines` | 列表 | 可选 | `[]` | 超时动作（子字段见下表；上限 8 条，超出＝ERROR） |
| `timeout` | 对象 | 可选 | 无 | **旧形态**单条超时（`{due_minutes, strategy}`）——新图请用 `deadlines`；两处都配时 deadlines 优先。旧形态仅 `notify` / `auto_approve` / `auto_reject` 三种策略生效，其余取值不报错但超时不动作（设计期 WARNING `user_task.timeout.strategy_ineffective` 提示） |

**会签配置（`multi_instance`）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `mode` | str | 可选 | `"parallel"` | `parallel` 并签（全员同时待办）/ `sequential` 串行（逐人依次办） |
| `approve_exit` | str | 可选 | 全员同意 | 通过口径：CEL 布尔公式，上下文注入 `task.approve_count` / `task.item_count` / `task.disapprove_count` 三计数 |
| `disapprove_exit` | str | 可选 | 全员否决 | 否决口径：同上 |

**超时动作（`deadlines` 的每一项）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `after_minutes` | int | **装载必填**（>0） | — | 进入节点多少分钟后触发（自进入起算，自然分钟） |
| `action` | str | 可选 | `"notify"` | 五枚举：notify / reassign / escalate / auto_approve / auto_reject |
| `reassign_to` | str | **action=reassign 时校验必填**（ERROR） | 无 | 改派目标，CEL 表达式（fire 时求值，`task.*` 可用） |
| `escalate_to` | str | **action=escalate 时校验必填**（ERROR） | 无 | 升级目标，CEL 表达式——引擎不含组织模型，科层组织写 `manager_of(task.assignee)` |

一个带代表性的完整写法（JSON）：

```json
{ "code": "directors", "name": "总监会签", "kind": "user_task",
  "assignees": ["'u_alice'", "'u_bob'"],
  "multi_instance": {
    "mode": "parallel",
    "approve_exit": "task.approve_count * 100 >= task.item_count * 51",
    "disapprove_exit": "task.disapprove_count >= 1"
  },
  "reject_target": "manager",
  "auto_pass_originator": true,
  "deadlines": [
    { "after_minutes": 25, "action": "notify" },
    { "after_minutes": 240, "action": "escalate", "escalate_to": "manager_of(task.assignee)" }
  ]
}
```

### service_task：系统节点

执行一个注册过的动作（handler）。**注意：`service_task` 没有 `mode` 字段**——写 `mode: "worker"` 不会被当成合法配置。
它默认在流程事务里**同步执行** handler；想做「交给后台 worker 慢慢做」，标准写法是在 handler 里调
`engine.worker_jobs.create_worker_job(...)` 派一张后台活单，然后流程走到 `wait` 节点等外部完成回调（第 9 章有完整闭环代码）。
若配置 `retry` 当场重试：只在数据库事务（DBAPI 事务）内生效，内层默认 `max_retries=3`（首次失败后额外重试 3 次，
总尝试 4 次；`0` 表示不重试）、`backoff_seconds=1.0`（每次翻倍，单次最多 60 秒）。

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `action` | str | 可选 | `""` | 动作名——`engine.register_handler(action, fn)` 注册的键。未注册：部署期 WARNING（先部署后注册合法），运行期解析不到＝技术故障挂起；空 action＝节点静默直通（设计期与运行期都不报） |
| `params` | 映射 | 可选 | `{}` | 静态参数，原样传给 handler 的 `params` 参数 |
| `on_error` | str | 可选 | `"fail"` | 出错时怎么办：`fail`＝挂起并出故障单（缺省）；`continue`＝忽略并继续走普通出边（节点等于没做成）；`route`＝走出错连线 |
| `error_mappings` | 映射 | 可选 | `{}` | 出错被接住那一刻写入的变量（字段名 → CEL，可用 `error.code`/`error.message`） |
| `retry` | 对象 | 可选 | 无（不重试） | 失败当场重试：`{"max_retries": 3, "backoff_seconds": 1}`。动作失败时在**同一命令内**原地重试（每次尝试包存档点，失败尝试不留痕），全部失败才走 `on_error`。等待逐次翻倍、单次最多 60 秒；等待期间流程事务不提交——只治「几秒内能完」的抖动 |

```json
{ "code": "payment", "name": "执行打款", "kind": "service_task",
  "action": "make_payment", "params": { "channel": "default" } }
```

**出错处理**（`on_error`，子流程节点同样支持）：调外部的动作可能失败——支付网关超时、
消息服务不可达。缺省行为是整单挂起、出故障单等人修；声明了 `on_error` 就按图纸画的
兜底分支走：

```json
{ "code": "payment", "kind": "service_task", "action": "make_payment",
  "on_error": "route", "error_mappings": { "pay_error": "error.code" } }
```

```json
{ "source": "payment", "target": "pay_later", "trigger": "error",
  "condition": "error.code == \"GATEWAY_DOWN\"" }
```

要点：动作**写了一半的变量会回滚**（出错那一刻之前写的全部撤销，不会带着半截状态往下走）；
节点不算正常完成（不跑 `on_exit` 钩子）；被接住的错误**不落故障单**，落 `node_error_handled`
事件与一行路由决策；出错连线无一命中＝没接住，照常挂起。handler 想带错误码就抛
`NodeError(code, message)`，出错连线按码分流；其它异常的错误码是异常类名（如 `TimeoutError`）。
非关键步骤（发通知、记日志）用 `on_error: "continue"`——记得配 `error_mappings`，否则下游
不知道出过错。

**当场重试**（`retry`）：网络抖动这类「再试一次就好了」的失败，不值得直接挂起等人修。
配了 `retry` 的动作失败时在同一命令内重试：第 1 次失败等 `backoff_seconds` 秒再试，
之后每次翻倍（1 → 2 → 4 …，单次最多 60 秒），首次之外再试 `max_retries` 次（总尝试
＝ `max_retries + 1` 次），全部失败才算真失败、交给 `on_error`。每次失败尝试写的变量、发
的事件全部回滚，成功那次的结果才留下。耗尽后错误类型不变：handler 抛 `NodeError` 的，
码照旧可用于出错连线 / `error_mappings` 分流；其它异常的错误码仍是异常类名；消息带
「已当场重试 N 次」（故障单同）。两条边界：等待走真实时间（不推进引擎时钟）；重试期间
流程事务一直不提交，发起方请求会挂着——长耗时或可能跨进程重启的活别用它，走 handler
内 `create_worker_job` 派活 + `wait` 等回执。

### branch：条件分支

纯路由锚点，本身不做任何事——它的价值是给「按条件选路」一个明确的决策落点
（第 9 章的路由审计每行都锚在某个节点上）。

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `route_mode` | str | 可选 | `"first_match"` | `first_match`：按出边顺序取**第一条**条件为真的走；`all_match`：条件为真的出边**全部**激活。全不中走默认边 |

结构规则：最多一条默认边（`branch.default.duplicate`＝ERROR）；出边少于 2 条
给 WARNING（仅作透传，提醒你可能放错了节点）。

**同时进行（并行）不需要 branch**：任何节点有多条无条件出边即并行分流。

### cc_task：传阅

进入即给收件人每人生成一条传阅件，随即推进——传阅不阻塞流程。

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `recipients` | 列表 | 可选（空列表＝没人收到，通常非本意） | `[]` | 收件人 CEL 表达式列表（`initiator` / `'u_archive'` / 取人函数） |
| `advance_policy` | str | 可选 | `"any"` | 缺省 any（CcTaskSpec 覆写基类默认，多入边不等待）；显式配 `all` 亦生效（等全部入边到齐） |

```json
{ "code": "notify", "name": "结果传阅", "kind": "cc_task",
  "recipients": ["initiator", "'u_archive'"] }
```

### call_activity：子流程

调用另一个已发布的流程定义（第 8 章细讲行为）：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `process_code` | str | 可选 | `""` | 被调定义的 code。查无（binding=latest）：部署期 L3 WARNING，运行期启动子流程时报未发布错（命令回滚，**无故障单**）；空：设计期不报，运行期同样报未发布错 |
| `binding` | str | 可选 | `"latest"` | `latest`：运行期解析最新已发布版；`deployment`：部署父时子必须已发布（L3 ERROR 硬拦）。注意 binding **不锁运行期版本**——deployment 也只是部署期校验加严，进节点时仍解析最新 published |
| `wait_for_completion` | bool | 可选 | `true` | 父节点等不等子实例结算。`false`＝发起即走、不回传结果（不能配 `output_mappings`；必须配 `independent: true`）。四组合与后果见第 8 章「子流程」 |
| `independent` | bool | 可选 | `false` | 父被终止 / 取消 / 撤回时子实例是否一并结算。`false`＝绑树（父死子死）；`true`＝独立，子不参与父级联、跑完无人收口（`parent_id` 仍可查）。不能配多实例提前收工（`completion`） |
| `input_mappings` | 映射 | 可选 | `{}` | 进入子流程时求值（**父上下文**），结果注入子实例变量 |
| `output_mappings` | 映射 | 可选 | `{}` | 子流程完成时求值（**子上下文**），结果回写父实例变量 |
| `multi_instance` | 对象 | 可选 | 无（＝单次调用） | 多实例配置（子字段见下表） |

**多实例子流程配置（`multi_instance`）**

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `subjects` | 列表 | 与 `items` **至少配一个**（都空＝ERROR `call_mi.source_missing`；同时配＝ERROR `call_mi.source_conflict`） | `[]` | **按人展开**：取人表达式（CEL）——每人解析出一个子实例；输入映射按子求值时注入 `subject`。表达式**求值结果为空**＝节点立即完成（等价跳过） |
| `items` | 列表 | 同上 | `[]` | **按数据展开**：数据表达式（CEL，每个须返回数组，按书写顺序拼接）——每条数据开一个子流程；输入映射按子求值时注入 `item`（当前这一条）与 `index`（序号，从 0 起）。数据不去重；求值错/非数组/超 `max_participants` ＝技术故障 |
| `completion` | str | 可选 | `"all"` | 完成公式：`"all"`＝全员结算；CEL 布尔公式＝提前收工（注入 `child_total` / `child_completed` / `child_failed` 三计数） |
| `output_mode` | str | 可选 | `"collect"` | `collect`：输出按迭代序对齐聚合为列表（失败位补 null）；`merge`：逐子覆写——**仅限单子**，配了多实例 validator 直接拦 |

```json
{ "code": "sub_check", "name": "合规子流程", "kind": "call_activity",
  "process_code": "compliance_check",
  "input_mappings": { "amount": "amount" },
  "output_mappings": { "compliance_result": "compliance_result" } }
```

### wait：等待

流程在这里停住，等外部事件或时间到了再走（第 8 章细讲行为）：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `message` | 对象 | `message` 与 `timeout` **至少其一**（双缺＝ERROR `wait.mode.required`） | 无 | 等消息：`{name: 必填, correlation_key: 可选 CEL}`——关联键进入时求值一次定格 |
| `timeout` | 对象 | 同上 | 无 | 等时长：`{after_minutes: 必填(>0)}`——进入起算，暂停冻结恢复顺延 |
| `output_mappings` | 映射 | 可选 | `{}` | 载荷 → 变量（右侧在 `payload.*` 消息上下文求值）；**不声明＝全量合并**（payload 顶层键直接进变量） |

```json
{ "code": "gate", "name": "等合同回传", "kind": "wait",
  "message": { "name": "contract_signed" },
  "timeout": { "after_minutes": 1440 },
  "output_mappings": { "signed_at": "payload.signed_at" } }
```

### assign：变量赋值

走到这里「算一下」：把若干变量按公式赋值，随即继续。金额换算、拼单号、按金额推标志位
这类简单计算不用再注册 handler。

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `mappings` | 映射 | 可选（空＝WARNING） | `{}` | 变量名 → CEL 值表达式，**进入节点那一刻**按当时的变量求值（可用 `initiator`/`instance.*`/`now`/`node("code")`/`prev_task`）；裸变量名缺键得 `null`，其余表达式求值失败＝技术故障 |

```json
{ "code": "quota", "name": "算额度", "kind": "assign",
  "mappings": { "limit": "5000", "over_limit": "amount > 5000", "summary": "'报销 ' + string(amount)" } }
```

公式写**派生计算**（由当前变量推目标变量）——撤回重做会重算，`x = x + 1` 这类会重复生效。
赋值目标写进 input 契约的校验范围（不合格＝拒绝写入）；变量血缘里写方记 `node_assign`。

## 连线与路由

连线（`flows` 数组里的每个对象）的完整字段：

| 字段 | 类型 | 必填 | 默认 | 含义 |
|---|---|---|---|---|
| `source` | str | **装载必填** | — | 起点节点 code（不存在＝ERROR `flow.endpoint.missing`） |
| `target` | str | **装载必填** | — | 止点节点 code（同上） |
| `name` | str | 可选 | `""` | 显示名（如「大额」） |
| `condition` | str | 可选 | 无（＝恒真） | CEL 布尔公式，≤2048 字符。**没有条件的边恒为真** |
| `is_default` | bool | 可选 | `false` | 默认边——其他条件边全不中时走它（branch 节点的默认边至多一条＝ERROR；其他节点多条默认边不拦，命中时**全部激活**） |
| `on_take` | 对象 | 可选 | 无 | 连线被走过时触发的声明式钩子 `{handler, params}`（第 10 章） |
| `trigger` | str | 可选 | 无 | `"error"`＝出错连线：只在起点节点出错并被接住（`on_error: "route"`）时按条件优先求值（可用 `error.code`/`error.message`）：条件边按声明顺序先匹配、命中取第一条，全未命中才走无条件兜底边（与兜底边位置无关）；节点正常完成时不走 |

结构规则：同源同目标两条连线＝ERROR（`structure.flow.duplicate`，平行重边禁止）。

路由的完整规则（引擎自动做，你只需要理解）：

1. 节点办完，引擎对它的**每条出边**按声明顺序求值条件；
2. **普通节点（非 branch）缺省是 `all_match`（命中的都走）**：非默认的无条件出边与所有条件为真的
   条件出边**全部一起激活**（多条条件同时成立就同时走多路，不是二选一）；两者皆空才走 `is_default`
   默认边（没有条件边、纯无条件出边时全部激活）。`branch` 节点按 `route_mode` 选路：`first_match`
   （缺省）按声明顺序只走第一条为真的条件边、全不中走默认边；`all_match` 同普通节点的全走规则；
3. 目标节点多条入边时，它的 `advance_policy` 决定何时激活：
   `any`＝任一入边到达即激活（同批到达的兄弟臂竞速取消）、`all`＝到齐才激活。
   **汇聚语义写在目标节点上，不在连线上**——互斥分支绕路后汇到一处只会来一支、配 `any`；
   无条件并行分叉后要全部走完才继续、配 `all`。

一个典型组合——「金额分流，大额走总监会签，小额直接传阅」：

```python
.branch("route", "金额分流", route_mode=RouteMode.FIRST_MATCH)
.flow("route", "directors", condition="amount > 5000")
.flow("route", "notify", default=True)
```

三个容易想偏的点：

- **并行不需要网关**：多条无条件出边就是并行；想「二选一」必须用条件边；
- **默认边建议配**：branch 全不中且没有默认边＝**技术故障**（命令回滚、实例
  挂起、出故障单），不是安静等待——除非你确实想「算不出就走人」，否则配上
  兜底边；真要「等某个条件成立再走」，用 wait 节点（第 8 章）。
- **改图注意拓扑**：任何节点**入边集合**的变化都算破坏性变更（第 4 章 R4），
  往中间插一个节点会把前后两个节点的入边都改掉。
- **出错连线不是普通出边**：节点正常完成时看不见它；它也不能是节点唯一的出边
  （`flow.error.only_exit`），更不能同时是默认边。只有服务任务和子流程能配出错处理。

## 输入契约（input）

比变量声明更硬的一道门：JSON Schema（2020-12 子集），三处边界把关——

1. **发起边界**（start）：`start_process` 传的变量不合 schema，拒绝发起；
2. **提交边界**（complete）：`complete(..., variables=...)` 带的变量不合 schema，拒绝办结；
3. **输出边界**（`node_output`）：`assign` 节点映射写入结果、`output_mappings`（子流程/等待等输出映射）的结果，
   以及 `complete`/`reject` 任务提交侧携带的变量。不合 schema 时统一抛 **`InputContractError`**（`ProcedoError` 子类），
   **当前命令整笔回滚、不产生故障单、实例不会挂起成 `suspended`**。
   - 在 `complete` 里触发的输出边界不合规：A 的这次 `complete` 回滚、A 的原待办仍在，调用方改对变量后重新提交即可。
   - 在 `start_process` 首步自动走到 `assign` 触发不合规：本次发起整笔回滚，库里不留实例，只抛 `InputContractError`。

**注意 `start_process` 与 `update_variables` 的差异**：`input` JSON Schema 默认 `additionalProperties` 为允许，
所以 `start_process` 发起时多传 schema 没列出的业务键是放行的；但 `complete` 之外的运行期外部改值
`update_variables` 还额外要求「键在已声明变量 ∪ input 属性 ∪ 既有键白名单里」且单次变更 ≤256KB（见第 7 章）。
所有写入口共用「13 个保留标识符拒写」这条闸。

schema 本身的字段就是标准 JSON Schema：`type: "object"`、`properties`
（各字段 `type` / `enum` 等）、`required`（必填键列表）、`additionalProperties`
（默认容忍多余键，`false`＝拒收）。实测（`amount` 必填 number）：

```text
缺必填   -> ProcedoError: input 契约校验失败（边界=start，位置=<root>）：'amount' is a required...
类型错   -> ProcedoError: input 契约校验失败（边界=start，位置=amount）：'很多' is not of type...
多余键   -> 放行（additionalProperties 默认容忍）
```

```json
"input": {
  "type": "object",
  "properties": { "amount": { "type": "number" }, "title": { "type": "string" } },
  "required": ["amount"]
}
```

收紧契约（required 扩大、类型变化——无论收紧或放宽、enum 收窄、关闭多余字段
容忍、契约从无到有）都是**破坏性变更**（第 4 章 R1）——老调用方会突然被拒，
所以强制升 major。

## 设计期校验规则总表

`validate_definition`（以及 deploy 内置的同款强校验）的常见规则速查：

| 规则编码 | 级别 | 拦什么 |
|---|---|---|
| `structure.start.count` / `structure.end.missing` | ERROR | start 不是恰好一个 / 一个 end 都没有 |
| `structure.start.incoming` / `structure.end.outgoing` | ERROR | start 有入边 / end 有出边 |
| `structure.flow.duplicate` | ERROR | 同源同目标平行重边 |
| `structure.node.deadend` | ERROR | 非 end 节点没有出边（含既无入边也无出边的孤立节点） |
| `structure.node.unreachable` | WARNING | 不可达节点（从 start 走不到——常是删线漏了半截；`reject_target` 引用算可达转移边，驳回进专用重报/驳回 end 节点不报） |
| `flow.endpoint.missing` | ERROR | 连线端点节点不存在 |
| `condition.variable.unknown` | ERROR | 条件引用未声明变量 |
| `variables.reserved_name` / `input.reserved_name` / `mapping.reserved_name` | ERROR | 变量声明、input 契约字段或映射目标名用了保留标识符（同名会遮蔽引擎注入） |
| `participant.group_in_subjects` | ERROR | 人员位写了组引用 `role:` / `org:`——组只属于候选槽 |
| `user_task.exit.misplaced` | ERROR | 会签出口公式写在节点顶层（应写在 `multi_instance` 里） |
| `user_task.originator_policy_conflict` | ERROR | 同时声明 `auto_pass_originator` 与 `originator_to_manager`（发起人那一席是跳过还是换人只能选一） |
| `user_task.originator_to_manager_without_org` | WARNING | 声明了 `originator_to_manager` 但组织目录未配置（运行期取不到上级＝技术故障） |
| `node.field.unknown` | WARNING | 节点声明外字段（拼错的键被扩展袋静默收下——就地改名，或放 `properties`） |
| `call_activity.detached_bound` | ERROR | 子流程同时设 `wait_for_completion=false` 与 `independent=false`（不等 + 绑树非法：父会很快走完并把刚发起的子实例一并取消） |
| `call_activity.output_without_wait` | ERROR | 子流程不等子流程办完（`wait_for_completion=false`）却配了 `output_mappings`（不等就没有结果回传） |
| `call_activity.mi_completion_without_wait` | ERROR | 子流程不等却配了多实例提前收工公式（父不等时阈值无意义） |
| `call_activity.mi_completion_with_independent` | ERROR | 子流程独立（`independent=true`）却配了多实例提前收工公式（提前收工会砍掉要求独立的子实例） |
| `call_activity.legacy_is_synchronous` | ERROR | 子流程写了已删除的字段 `is_synchronous`（从未被引擎消费；`true` / `false` 一律拒绝——它已被 `wait_for_completion` / `independent` 取代） |
| `response.formula.invalid` / `response.variable.unknown` / `response.task_unavailable` | ERROR | 响应映射表达式语法错 / 引用未声明变量 / 用了该位点不可用的保留词 |
| `response.schema.invalid` | ERROR | `response.data_schema` 不是合法 JSON Schema |
| `on_error.kind_unsupported` | ERROR | 服务任务/子流程之外的节点声明了出错处理（其它节点的失败是图纸缺陷，兜底救不了） |
| `on_error.route_without_flow` / `continue_with_error_flow` / `mappings_without_handling` | ERROR | route 没有出错连线 / continue 或 fail 配了出错连线 / fail 配了 error_mappings |
| `flow.error.is_default` / `flow.error.only_exit` | ERROR | 出错连线同时是默认边 / 出错连线是节点唯一出边 |
| `flow.error.unconditional_first` | WARNING | 无条件出错连线排在条件边前面（仅作兜底提示：条件边命中时即使写在后面也先走，与位置无关） |
| `error.condition.*` / `error.mapping.*` / `assign.*` | ERROR | 出错连线条件、error_mappings、赋值表达式的语法/未声明变量/位点检查（与其它表达式位同款） |
| `assign.mappings_empty` | WARNING | 赋值节点没配任何赋值 |
| `user_task.deadlines.too_many` | ERROR | 超时动作超过 8 条 |
| `user_task.deadline.reassign_to_missing` / `escalate_to_missing` | ERROR | reassign/escalate 动作没带目标 |
| `wait.mode.required` | ERROR | 等待节点既没 message 也没 timeout |
| `user_task.no_participant` | WARNING | 审批节点一个取人槽都没配 |
| `user_task.timeout.strategy_ineffective` | WARNING | 旧形态 timeout 的 strategy 不在 notify/auto_approve/auto_reject 内（超时静默失效） |
| `branch.single_outgoing` | WARNING | 分支节点出边少于 2 条（仅作透传） |
| `exit.bare_threshold` | WARNING | 会签出口写裸数字门槛（建议乘法形式） |
| `graph.subgraph.no_exit` / `join.arm.unreachable` | WARNING | 封闭子图 / all 汇聚死臂（图级 lint） |

部署期还有第二层「引用完整性」检查（L3：handler 注册与子流程可解析；L4：取人
字面量的目录存在性），见第 4 章。

## 本章小结

- 「必填」分三层：装载必填（缺了读不进来）、校验必填（ERROR 拦发布）、
  事实必填（WARNING/运行期才爆）——每张表都标了层。
- 顶层结构与嵌套配置对象对未知字段报错；节点未知字段进扩展袋
  （`node.field.unknown` WARNING 点名——拼错的键从静默失效变发布期留痕）。
- 人工节点的取人四槽 + 会签 + 驳回目标 + 超时是配置密度最高的地方；
  wait 双缺、escalate 无目标、平行重边这些都是设计期硬拦。
- 并行靠多无条件出边；汇聚语义在目标节点的 advance_policy；入边集合变化＝
  破坏性变更（插节点要小心）。

图画对了，下一章讲怎么把它发出去、改起来、退役掉——deploy 管线与版本管理。
