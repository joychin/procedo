# 同步调用 + 流程响应契约 设计稿【已实施 · 2026-12-30 ｜ 部分作废 · 2027-01-01】

> ⚠️ **作废声明（2027-01-01，同步 / 异步收口批 0，spec 第四十四轮）**：本稿中**定义顶层 `invocation`
> 声明**及其全部配套——`invocation.sync.*` 设计期校验、`check_sync_subprocesses` 部署期核验、
> `InvocationNotSupportedError`（REST 422）、R5「调用方式破坏」规则、`start_process_result(sync=...)`
> 参数、设计器「调用方式」节——**已整体删除**；写了 `invocation` 键的定义装载即报错。
> 保留本稿仅作历史设计留档。**仍然准确的部分**：`response` 响应契约（mappings / data_schema / code /
> message）、结果信封 `FlowResult` 与 `instance_result` 结果查询、REST `body.sync` 的 200/202 形态、
> 「同步调用不等待不开线程」的执行语义。现行口径以 `docs/manual/07-instance.md`「同步调用与流程响应」
> 和 `docs/API.md` 为准（`kernel-v2/spec.md` 本身也是带后续修订的历史基线）。
>
> **另补（2027-01-02）**：子流程是否「等它办完」属于节点级另一套属性——`call_activity` 的
> `wait_for_completion` 与 `independent`（见 `docs/manual/08-async.md`），与本稿已删的定义顶层 `invocation` 不是一回事。
>
> 2026-12-30。依据：飞书 aPaaS 帮助中心「流程」手册对拍（ae.feishu.cn/hc「流程节点」「流程属性与逻辑配置」两支），
> 借鉴对象＝「流程支持设置同步/异步调用方式」「流程的响应」「结束节点」「Webhook 同步回调」四篇。
> 定位：对「AI 生成应用」最自然的调用方式是「调一下，拿到结果」——此前 `start_process` 只返回实例 ID，
> 调用方要么轮询要么订阅事件再拼结果。范围变更记入《本期建设边界》backlog 附录。
> 状态：**已实施**（内核/校验/REST/MCP/CLI/设计器六面同步落地）→ invocation 线已于 2027-01-01 作废（见上）。

---

## 1. 一句话

**流程可以声明自己怎么被调用（auto/sync/async），并声明结束时返回什么（响应契约）；
同步调用不等待、不开线程——启动命令同步跑到静止，跑完就带结果返回，没跑完返回 202 交调用方轮询。**

## 2. 为什么这样设计（与飞书的三处同与不同）

| 维度 | 飞书 aPaaS | procedo | 理由 |
|---|---|---|---|
| 调用方式声明 | 触发器上勾「同步/异步」；含审批/填写/延时的流程不能选同步 | 定义顶层 `invocation: auto \| sync \| async`；`sync` 声明含人工任务/等待即设计期 ERROR | 同：声明是**承诺**，校验兜底。异：缺省 `auto`——存量流程零影响，同步请求「能跑完就返回结果」 |
| 同步上限 | 服务端最长 60 秒，超时失败 | **不设等待时长**——命令同步跑到静止，要么当次跑完、要么立刻 202 | 引擎模型本就是「单命令跑到静止」，纯自动流程一次命令内即 completed；等待 60 秒只是把异步包装成同步，不如把「仍在跑」如实返回 |
| 响应数据 | 「响应设置」选流程变量作响应数据，结束节点设响应码/描述，成功/失败各一套 | `response.mappings`（字段→CEL）+ 结束节点 `outcome/response_code/response_message` | 同：流程级默认 + 结束节点覆盖。异：映射是 CEL 表达式而非「选变量」，能算（`amount * 2`）、能取节点事实（`node("mgr").assignee`） |
| 业务失败 | 结束节点设「失败」→ 实例状态变失败 | `outcome=failure` 只进结果信封，**实例状态恒 completed** | 引擎里 `failed` 是技术故障语义（告警/故障单口径）；业务被拒是流程语义（spec §8 二分原则），不该触发运维告警 |
| 输出类型约束 | 无 | `response.data_schema`（JSON Schema 2020-12，可选） | 与 input 契约三边界同口径：图纸自己产出不合约的输出＝技术故障 |

## 3. 定义模型

### 3.1 `ProcessDefinition` 新增两字段

| 字段 | 类型 | 缺省 | 语义 |
|---|---|---|---|
| `invocation` | `"auto" \| "sync" \| "async"` | `"auto"` | **auto**：既能同步也能异步——同步请求下启动命令内跑完即返回结果，否则 202；**sync**：承诺可同步（设计期拦人工任务/等待，子流程可同步性部署期核验；**不禁止异步发起**——同步可用的流程没理由拒绝异步调用）；**async**：只接异步，同步请求 422（`InvocationNotSupportedError`）。与飞书「仅可同步/仅可异步/可同可异」的差别：不设「仅可同步」——它不是一个有用的约束 |
| `response` | `FlowResponse \| null` | `null` | 响应契约；`null`＝只有默认信封（success/0/success/data={}） |

`FlowResponse`：

| 字段 | 类型 | 语义 |
|---|---|---|
| `mappings` | `dict[str, str]` | 输出数据 `data`——字段名 → **CEL 值表达式**，结束时刻按实例上下文求值（变量 + `initiator`/`instance`/`now` + `node()`/`prev_task`）。裸标识符缺键得 `None`（数据缺失≠求值错，同子流程映射）；其余求值错＝技术故障 |
| `data_schema` | `dict \| null` | `data` 的 JSON Schema（2020-12）；有值时结果不合格＝技术故障（`EngineExecutionError`）。字段名不叫 `schema`——pydantic 保留字遮蔽告警 |
| `code` / `message` | `str` | 流程级**默认**响应码/描述（字面量；动态值放 data） |

### 3.2 `EndSpec` 新增三字段

| 字段 | 类型 | 缺省 | 语义 |
|---|---|---|---|
| `outcome` | `"success" \| "failure"` | `"success"` | 业务结果；进信封 `outcome`。流程状态不变（恒 completed） |
| `response_code` | `str` | `""` | 覆盖流程级默认响应码（空＝success→`"0"`、failure→`"1"`） |
| `response_message` | `str` | `""` | 覆盖流程级默认描述（空＝`"success"`/`"failure"`） |

多个结束节点各自表达不同业务出口：「通过」「驳回」各一个终点，分支按条件路由——
设计器 end 节点自此**不再单例**（调色板给「结束(成功)」「结束(失败)」两个预设；
一个终点都不留由 `structure.end.missing` 校验兜底）。

### 3.3 结果信封 `FlowResult`（实例 `result` 列）

```json
{"outcome": "failure", "code": "REJECTED", "message": "金额超限", "data": {"amount": 9000}}
```

- 落 `wf_process_instance.result`（JSON，迁移 0010）；**completed 实例恒有值**——结束节点求值写入，
  管理员强制完成（`finish_instance`，未经结束节点）由 `complete_instance` 按流程级默认补算；
- cancelled / terminated / suspended / running 为 NULL；
- 值经 `_jsonable` 归一（`now`→ISO 串、timedelta→秒、celpy 容器→原生 dict/list）；
- 三处消费同一份落库值：同步调用返回、`GET /v2/instances/{id}/result`、`process_completed` 事件载荷 `result`。

## 4. 求值语义（`engine/flow_result.py`）

```
context = expression_context(instance.variables,
                             start_user, instance=instance_facts, now=config.now,
                             prev_task=prev_task_snapshot)   # 一次装配钉一时刻
functions = attach_node(expression_functions_of(config), session, instance_id)
for target, expr in mappings:
    裸标识符且缺键 → None；否则 evaluate_formula_value → _jsonable
data_schema 有值 → validate_input_contract(schema, data, boundary="response")
```

- `FormulaError` / 不合 schema → `EngineExecutionError`（**技术故障**，与其它值位点同口径）：
  首节点即结束时启动命令整笔回滚（不留实例、留孤儿故障单）；人工任务办完触发的结束则
  该笔办理命令回滚、实例挂起+故障单；
- `task.*` 在响应位**不可用**（目录位点表驱动：只有 reassign/exit 注入快照）；
  `prev_task`/`node()` 在响应位可用（catalog 位点已登记）。

## 5. 同步调用语义

### 5.1 Python

- `RuntimeService.start_process_result(code, *, ..., sync=False) -> InstanceResult{instance_id, state, result}`
- `RuntimeService.instance_result(instance_id) -> InstanceResult`
- `start_process` 公开签名不变，内部是本面的薄壳（只取 `instance_id`）。

### 5.2 判定顺序（同一启动事务内）

```
装载定义快照 → sync_requested 且 invocation=="async" → InvocationNotSupportedError（建实例之前）
            → 幂等 existing 检查 → 变量写入口闸 → 建实例 → 激活 start → 命令返回时读实例状态
```

命令返回时：`state=completed` 带 `result`；含人工任务/等待的 auto 流程 `state=running`、`result=None`。

### 5.3 REST

| 请求 | 响应 |
|---|---|
| `POST /v2/instances`（缺省） | 200 `{instance_id}`——**形状不变** |
| `POST /v2/instances` + `body.sync=true`，命令内跑完 | 200 `InstanceResult` |
| `POST /v2/instances` + `body.sync=true`，仍在跑 | 202 `InstanceResult`（`result: null`） |
| `POST /v2/instances` + `sync=true`，定义 `invocation=async` | 422 `InvocationNotSupportedError` |
| `GET /v2/instances/{id}/result` | 200 `InstanceResult`；不存在 404 |

`sync` 非布尔 → 422（`RestRequestError`，形状守卫与全站一致）。幂等 `return_existing` 撞已有实例
时返回该实例的结果视图（已完成即带 result）。

### 5.4 MCP / CLI

- MCP `start_instance` 增入参 `sync`（工具数冻结 21 不变）；`query_instance` 返回增 `result`；
- CLI `procedo instance start <code> --as <user> --var K=V [--sync]`、`procedo instance result <id>`
  （`--sync` 仍在跑退出码 2，提示改用 result 查询）。

## 6. 校验

| 层 | 规则 | 级别 | 内容 |
|---|---|---|---|
| 设计时 | `invocation.sync.blocking_node` | ERROR | `sync` 声明含 user_task / wait |
| 设计时 | `invocation.sync.subprocess` | WARNING | `sync` 声明含 call_activity（可同步性交部署期） |
| 设计时 | `response.*` | ERROR | mappings 走全位点单轨：空公式/过长/语法错（`response.formula.*`）、未声明变量（`response.variable.unknown`）、未注册函数、保留词位点（`response.task_unavailable` 等） |
| 设计时 | `response.schema.invalid` | ERROR | `data_schema` 不是合法 JSON Schema |
| 部署期 | `invocation.sync.subprocess_async` / `subprocess_blocking` | ERROR | 子流程声明 async / 含人工任务或等待（逐层核到，环引用去重）——拦发布 |
| 部署期 | `invocation.sync.subprocess_unpublished` | WARNING | 子流程未发布无法核验（先发子后发父合法；strict 升 ERROR） |

部署期核验只读目标 `content` JSON 的顶层 `invocation` 与 `nodes[].kind`（本层拿不到 registry，判定也只需这两个字段）。

## 6.1 版本判定（破坏性规则 R5/R6）

响应契约是给调用方的承诺，改坏了要升 major（与 R1 input 契约保护发起方对称）：

- **R5 调用方式破坏**：`auto`/`sync` → `async`（既有 `sync=true` 调用方开始收 422）；反向不算；
- **R6 响应契约破坏**：`response.mappings` 的键被删、`data_schema` required 扩大或既有字段类型变化；
  加字段、放宽不算。`semantic_diff` 同步列出 invocation 与 mappings/code/message 的变化（设计器发布预览可见）。

## 7. 没做的（与边界）

- **不做等待/长轮询式的「同步」**：见 §2——引擎模型下「当次跑完」与「没跑完」是确定事实，直接如实返回；
- **响应码/描述只收字面量**：动态值放 `data`（mappings 是 CEL）；不为 code/message 再开表达式位点；
- **`failed` 实例状态不用于业务失败**：业务失败走 `outcome`；`failed` 留给技术故障语义；
- **每流程一个 Webhook 地址**（飞书「Webhook 触发 + 同步回调」）：通用 `POST /v2/instances?sync=true` 已覆盖能力，
  每流程 URL + 入参 schema 是插件层便利项，后置；
- `CallActivitySpec.is_synchronous` 字段**引擎零消费**（设计器可勾、运行期恒等待子实例结算）——
  本批发现、未动（与本批语义正交；删字段或实装属独立决策，记 backlog）。

## 8. 验证

- `tests/semantics/test_flow_result.py` 九例：信封形状与落库重读、业务失败恒 completed、async 声明拒绝且不留实例、
  auto 含人工任务返回 running→办完出结果、求值错/不合 schema 是技术故障、管理员强制完成默认信封、取消无结果、
  事件载荷带信封、设计期与部署期校验规则；
- `tests/test_rest_sync_invoke.py` 四例：200/202/422、结果端点、形状守卫、幂等复用；
- `tests/test_sync_invoke_projections.py` 五例：MCP sync 入参与 query result、CLI start --sync/result、JSON 往返；
- 守卫同步：公开面快照 +4 符号（`FlowResponse`/`FlowResult`/`InstanceResult`/`InvocationNotSupportedError`，
  API_VERSION 1.1→1.2）、REST 路由快照 +1、错误映射表 +1、目录位点快照、Alembic 元数据对比（迁移 0010）。
