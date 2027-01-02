# procedo API 参考

本文对照当前代码（`API_VERSION = "3.0"`，`procedo.api.__all__` 共 **107** 个公开符号）整理。
写作原则是：先告诉你「调用它会做什么、什么情况下会报错」，再给参数表；不拿内部批次代号解释接口。

## 1. 怎么用才不算「用歪」

- **只从 `procedo.api` 和 `procedo.contrib` 导入。** 例如
  `from procedo.api import ProcessEngine, EngineConfig`。`procedo/engine/...`、
  `procedo/definitions/...` 这类内部路径随时会调整，不属于对外承诺。
- **发起人、办理人、操作人都传裸 id**（如 `"u_1001"`）。引擎不区分人和 AI，也不做登录和权限判断。
  「张三能不能点这个按钮」「这张单是不是张三的」，必须由你的应用（宿主）在调引擎前拦住。
- **所有时间都是不带时区后缀的 UTC 时间（naive UTC）。** 如果你给 `EngineConfig.now`
  传自定义时钟，它必须返回 naive UTC 的 `datetime`，否则构造引擎时直接报错。
- **同步接口不等于「流程一定走完」。** Python 门面里的 `start_process` / `start_process_result`
  会把当前命令一路推进到「没有立即能做的事」才返回：纯自动流程通常当场 `completed`；中间遇到人工审批、
  等待消息或等待定时，就会返回 `running`。只有 REST 参考实现的 `POST /v2/instances` 在
  `body.sync=true` 且没走完时，额外提供 HTTP `202 + instance_id` 的状态码包装。
- **流程响应里的 `outcome` 和业务成败是两回事。** 实例状态 `state` 实际会落库的 6 种值是：
  `running`（运行中）、`paused`（人工暂停）、`suspended`（技术故障挂起）、`completed`（正常办完）、
  `cancelled`（取消）、`terminated`（终止）。`InstanceState` 枚举里虽然还有第 7 个值 `failed`，
  但**当前代码从不把实例写成 `failed`**：故障处置里的 `fail` 动作实际把实例置为 `terminated`。
  走到声明了 `outcome="failure"` 的结束节点时，实例状态也是 `completed`（流程跑完了），
  只是 `result.outcome == "failure"`（业务没通过）——不要用 `state` 当业务审批结果。

## 2. 装配与 `EngineConfig`

最小例子：

```python
from pathlib import Path
from procedo.api import EngineConfig, ProcessEngine, create_registry, load_definition_file

Path("data").mkdir(parents=True, exist_ok=True)
engine = ProcessEngine(EngineConfig(db_file="data/procedo.db"))
engine.repository.deploy(
    load_definition_file("flows/approval.json", engine.config.node_registry)
)
# 用完后释放连接池与调度器：engine.close()
```

常用装配（带组织目录与取人词汇）。注意 `StaticOrgDirectory` 在 `procedo.api`，
`cel_vocabulary` 在 `procedo.contrib`：

```python
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory
from procedo.contrib import cel_vocabulary

org = StaticOrgDirectory.from_yaml("org.yaml")
engine = ProcessEngine(EngineConfig(
    db_file="data/procedo.db",
    org=org,
    expression_functions=cel_vocabulary(org),
))
```

> 内存库说明：不配 `db_file` / `db_url` 时默认 `sqlite:///:memory:`。引擎对内存 SQLite 使用单连接共享
> （`StaticPool`），所以**同一个引擎对象内**的多次查询看到的是同一个库；引擎关闭后数据消失。进程之间
> 或不同引擎对象之间不共享 `:memory:`。正式使用请写 `db_file="data/procedo.db"` 或 PostgreSQL 连接串。
>
> 接外部 worker 租约任务时，若把租约参数传给宿主 handler，建议在 handler 外显式传 `engine` 闭包，
> 并参考本文「外部 worker（`engine.worker_jobs`）」一节把「交货」和「唤醒流程」两步都写上。

### `EngineConfig` 字段全表

`EngineConfig` 是普通 Python `dataclass`，全部字段都有默认值：

| 字段 | 默认值 | 大白话解释 |
|---|---|---|
| `db_url` | `"sqlite:///:memory:"` | SQLAlchemy 连接串，例如 `"postgresql+psycopg://user:pass@host/db"`。 |
| `db_file` | `None` | 便捷写法：填文件路径（`"data/procedo.db"`）或完整连接串；**一旦设置就覆盖 `db_url`**。 |
| `node_registry` | 自动调 `create_registry()` | 节点类型注册表。自定义节点类型注册到这里。 |
| `history_level` | `"full"` | 事件写入粒度：`none` 不写 outbox 事件；`activity` 只写 `process_` / `node_` / `incident_` 开头的事件（任务级 `task_`、消息级 `message_`、定义级 `definition_` 事件不写）；`audit` 与 `full` 目前都是全记。拼错值在构造时直接报错。注意：`none` 会让依赖 `process_completed` 回写业务状态的做法失效。 |
| `max_node_loops` | `50` | 同一个节点最多完成多少次，用来拦住忘加退出条件的死循环；超限按技术故障处理。 |
| `max_participants` | `None`（不限人数） | 单个节点的参与人规模上限（会签名单、传阅收件人、加签后的名单、按人展开子流程都受它管）。超限时绝不偷偷截断名单，而是报错或挂起出故障单。 |
| `strict_deploy_validation` | `False` | 部署期引用检查（L3 子流程/handler 引用、L4 取人名单在组织目录里是否存在）默认只报 `WARNING`；设为 `True` 后这些 `WARNING` 升为 `ERROR`，直接拦发布。注意：设计时校验（图结构、表达式语法与位点）永远是 `ERROR` 拦发布，跟这个开关无关。 |
| `lock_retries` | `3` | 遇到乐观锁冲突（`LockConflictError`）时引擎自动重试命令的次数。 |
| `pool_size` / `max_overflow` | `5` / `10` | 数据库连接池大小与允许临时多开的连接数；内存 SQLite 固定单连接，不受这两个值影响。 |
| `now` | `utc_now` | 时钟函数，必须返回 naive UTC `datetime`。测试里常换成可手动推进的假时钟。 |
| `org` | `None` | 组织目录。内核只调用 4 个方法（见下文「组织目录接口」）。 |
| `expression_functions` | `None` | 自定义 CEL 函数集合（`ExpressionFunctions`）。 |
| `withdraw_strategies` | 默认四种撤回重建策略 | 撤回重做时怎么重排参与人的策略注册表（`WithdrawRebuildRegistry`）。 |

### `ProcessEngine` 上的入口

`engine = ProcessEngine(config=None)`（不传 config 等价于 `EngineConfig()`）上常用的属性和方法：

- 四服务：`engine.repository`（定义）、`engine.runtime`（实例）、`engine.task`（任务）、`engine.history`（只读历史）。
- 其他三组门面：`engine.jobs`（内部定时 Job 调度）、`engine.messages`（消息与订阅）、`engine.worker_jobs`（外部 worker Job）。
- `engine.register_handler(name, fn, *, replace=False)`：注册 `service_task` 动作和钩子 handler。
  handler 签名固定为 `fn(ctx, params)` 两个参数（`params` 就是节点 `params` 字典）。重名默认拒绝，
  换实现时传 `replace=True`。
- `engine.handlers`：已注册 handler 的名字集合视图（部署期 L3 检查用它核对 `action` 名）。
- `engine.session_factory`：SQLAlchemy `sessionmaker`，供 `OutboxConsumer` 或宿主自定义查询使用。
  日常业务操作请走上面的服务面，不要自己直接改 `wf_*` 表。
- `engine.close()`：停止调度并释放数据库连接。

下面表格列的是宿主日常要调的方法。个别类上还能看到 `*_in_ctx`、`complete_in_ctx` 这类方法，
它们是给引擎内部命令在已有事务里复用的，宿主业务代码不要直接调。

## 3. 定义与发布：`engine.repository`（`RepositoryService`）

### 3.1 装载、校验、预演、发布

| 方法 | 作用与注意点 |
|---|---|
| `deploy(definition, *, published_by="system", target_major=None, force_major_reason="", allow_minor_reason="") -> VersionVerdict` | 校验通过后发布新版本。`major` / `revision` 由引擎比较内容自动推进，定义文件里手填会被覆盖。`target_major` 用来往指定的旧主版本分支续发维护版；`force_major_reason` / `allow_minor_reason` 用来人工覆盖自动版本判定（两者互斥，理由会写进 `definition_deployed` 事件）。内容完全相同（按内容哈希比较，忽略 `layout` 画布坐标）时不落新行，直接返回上次判定并带 `identical_to`。 |
| `verdict(definition, *, target_major=None) -> VersionVerdict` | 只做版本判定预演，不发布、不落库。 |
| `validate(definition) -> list[ValidateIssue]` | **设计时校验**（图结构、连线、表达式语法/未知变量/位点、会签配置等）。不落库、不查库里有没有子流程或 handler。 |
| `validate_deploy_preview(definition) -> list[ValidateIssue]` | **部署期引用预演**（L3 handler/子流程引用 + L4 取人存在性），结果严格度受 `strict_deploy_validation` 影响（默认这些引用问题报 WARNING）。只读。 |
| `pre_deploy_issues(definition) -> list[ValidateIssue]` | 把上面两层合并并去重，发布时可能报出的提醒一次看全。只读。 |
| `assert_deployable(definition) -> None` | 只要存在设计时 `ERROR` 就抛 `InvalidDefinition`。 |

`ValidateIssue` 有五个字段：`level`（`IssueLevel.ERROR` / `WARNING`）、`rule`（规则编码，如
`structure.flow.duplicate`）、`message`（给人看的原因）、`node`（相关节点 code，可空）、
`flow`（相关连线标识，可空）。

`VersionVerdict` 的字段：`next_major`、`next_revision`、`breaking`（是否破坏性变更）、
`triggered_rules`（命中的版本规则列表，如 `R1`/`R4`）、`content_hash`、`identical_to`
（非空表示与某个已发布版本完全相同）、`override`（人工覆盖理由）。

**版本规则一句话版**（详细规则与例子见[第 4 章](manual/04-publishing.md)）：

- 破坏性变更升 `major`、`revision=1`：例如 input 契约收紧或变更、`variables` 里 `searchable`
  集合变化、`nodes` 的节点集合或类型变化、**任意节点的入边集合**变化（往中间插一个节点也会改入边）、删除节点等。
- 非破坏性变更升同 major 下的 `revision`：改条件公式、改办理人表达式、改文案、加新入边以外的非破坏性调整等。
- 当前启用规则编号是 **R1、R2、R3、R4、R6**（R5 预留给任务结构扩展，当前未启用）。

### 3.2 查询、退役、清除、对账

| 方法 | 作用与注意点 |
|---|---|
| `get_definition(code, major=None, revision=None) -> ProcessDefinition` | 取已发布定义对象。都不传：取最高 `major` 下最高 `revision`；只传 `major`：取该 `major` 下最高 `revision`（代码按 `revision.desc()` 排序）；传了 `revision` 就必须同时传 `major`。 |
| `get_definition_json(code, major=None, revision=None) -> dict` | 同上，返回可 JSON 序列化的字典。版本未发布抛 `DefinitionNotPublishedError`；已退役抛 `DefinitionRetiredError`（在途实例不受影响，它们各自存了当时的定义快照）。 |
| `list_definitions(*, code_prefix="", latest_only=True) -> list[dict]` | 定义清单。默认每个 `code` 汇总成一行（返回 `code/name/major/revision/breaking/status/versions`）。**会包含 retired 状态**：若该 code 还有任一 published 版本，汇总行 `status` 为 `published`；全退役了才是 `retired`。`latest_only=False` 则逐版本平铺列出（含 `retired` 行），不返回 `versions` 字段。 |
| `published_versions(code) -> list[dict]` / `latest_row(code) -> dict \| None` / `list_summaries() -> list[dict]` | 面向界面/工具的定义查询辅助：`published_versions` 列出某 code 的全部已发布版本；`latest_row` 取最新一行原始信息；`list_summaries` 按 code 给最新摘要。 |
| `retire(code, actor="admin", reason="") -> int` | 把该 `code` 下所有 `published` 行改为 `retired`，返回改动行数。在跑实例照常办完；新发起报 `DefinitionRetiredError`。**重新 `deploy` 一个新版本即可恢复接单。** |
| `purge(code, actor="admin", *, force=False) -> int` | 物理删除该 code 的定义版本。存在关联实例时默认拒绝；`force=True` 强删前请务必明白：已发布定义不可变、物理删除不可恢复。日常下线优先用 `retire`。 |
| `definition_drift(directory) -> dict` | 对比一个目录里的 `.json` 定义文件与数据库里的定义内容，列出两边不一致项（键为各类差异分组，值为明细列表），用于「配置即代码」对账。 |

发布与校验的 Python 例子：

```python
issues = engine.repository.pre_deploy_issues(definition)
errors = [i for i in issues if str(i.level) in ("IssueLevel.ERROR", "error") or getattr(i.level, "value", i.level) == "error"]
if errors:
    raise SystemExit("\n".join(f"{i.rule}: {i.message}" for i in errors))
verdict = engine.repository.deploy(definition, published_by="ops_bot")
print(verdict.next_major, verdict.next_revision, verdict.breaking)
```

## 4. 实例：`engine.runtime`（`RuntimeService`）

### 4.1 发起、查询与结果

- `start_process(code, *, start_user, variables=None, business_key=None, major=None, revision=None, idempotency_key=None, reuse="reject", simulated=False) -> str`
  - 返回新实例的 `instance_id`（字符串）。定义快照在发起时固定到实例上，之后改定义不影响这单。
  - `start_user` 必填；`business_key` 通常放业务单据号（如报销单号），方便反查。
  - `idempotency_key` 是**发起级幂等键**：同一个幂等键再次发起时，`reuse` 决定怎么办——
    `"reject"`（默认，抛 `DuplicateStartError`）、`"return_existing"`（返回第一次的 `instance_id`）、
    `"allow_duplicate"`（允许另开一个新实例）。引擎只按你给的键去重，不替客户派生业务唯一键。
  - `simulated=True` 表示走正式发起入口但落 `simulated=True` 标记的试跑数据（普通查询默认看不到）。
    要完整模拟编排请优先用 `simulate()`。
  - 变量先过两道闸：① 不能写保留标识符（`initiator`/`now`/`prev_task`/`task`/`instance`/`wait` 等 13 个），
    写了抛 `InputContractError`；② 若定义声明了 `input` JSON Schema，则校验变量全集。
    **注意白名单差异**：`update_variables` 有键白名单和大小/类型限制，而 `start_process` 在
    `input` schema 没写 `additionalProperties: false` 时会容忍未声明的额外字段。想禁止额外字段，
    就在 `input` 里加 `"additionalProperties": false`。

- `start_process_result(code, *, start_user, variables=None, business_key=None, major=None, revision=None, idempotency_key=None, reuse="reject", simulated=False) -> InstanceResult`
  - 参数与 `start_process` 完全一样，返回 `InstanceResult(instance_id, state, result)`。
  - 不额外开线程、也不轮询等待人工审批：把发起这条命令同步跑到静止后立刻返回。
  - 自动流程当场走到 `end`：`state == "completed"`，`result` 是 `FlowResult`。
  - 停在人工/等待节点：`state == "running"`，`result is None`。
  - `instance_result(instance_id)`：单独查询某实例当前的 `InstanceResult`（不存在抛 `InstanceNotFoundError`）。
  - `FlowResult` 四个字段：`outcome`（`"success"` 或 `"failure"`，由到达的结束节点 `end.outcome` 决定）、
    `code`、`message`、`data`。定义顶层 `response.mappings` 决定 `data` 里返回哪些字段；
    `response.data_schema` 用来校验返回结构。结束节点上的 `response_code` / `response_message`
    可覆盖流程级 `response.code` / `response.message`（默认 `code=0, message="success"`；业务失败默认 `1, "failure"`）。

- `get_instance(instance_id) -> InstanceInfo`：实例概要，字段包括 `id / definition_code /
  definition_major / definition_revision / business_key / state / start_user / started_at /
  finished_at / parent_id / simulated`。
- `list_instances(*, definition_code=None, major=None, revision=None, state=None, include_simulated=False) -> list[InstanceInfo]`
  ：按条件列出实例，默认隐藏模拟实例。与 `history.instances` 口径一致。

### 4.2 暂停、终止、取消、变量与故障处置

| 方法 | 大白话解释 |
|---|---|
| `pause_process(instance_id, actor, reason="")` / `resume_process(instance_id, actor, reason="")` | 暂停（`paused`）/ 恢复（`running`）。暂停期间不能办理任务（`available_actions` 为空）、冻结定时与超时动作、缓冲消息不消费；恢复时按暂停时长顺延任务 `due_at` 与定时到期时间并补消费缓冲消息。 |
| `terminate_process(instance_id, actor, reason="")` / `cancel_process(instance_id, actor, reason="")` | 终止（`terminated`，管理员强杀）/ 业务取消（`cancelled`）。都撤掉未完成令牌与待办，终态事件不同；取消/终止后的 `instance_result` 返回 `result=None`。对已是终态的实例再 cancel 会抛 `InstanceNotFoundError`（消息写明已终态）。独立子流程（`independent=true`）不随父级联。 |
| `move_token(token_id, target_activity, actor="admin") -> str` | 管理员把指定 `unfinished` 令牌取消并**新建一枚令牌**激活到目标节点，返回**新令牌 ID 字符串**；原令牌已非 `unfinished` 时抛 `InstanceNotFoundError`。属于运维手术，不走条件与汇聚判定。 |
| `update_variables(instance_id, updates, *, actor, reason="") -> dict` | 从外部改流程变量（合并 PATCH 写，不删键，返回改后全集）。限制：不能写 13 个保留标识符；键必须在「已声明变量 ∪ input schema 字段 ∪ 实例已有变量」内（否则抛 `InputContractError`）；类型要符合声明；单次序列化大小 ≤256KB；终态或 `paused` 拒绝（抛 `InstanceNotFoundError`，**`suspended` 允许改**）；若 `input` 契约限制也会一并校验。每次修改都写 `variables_updated` 事件和变量血缘。 |
| `variables_of(instance_id) -> dict` | 读取当前变量全集（只读副本）。 |
| `variable_history(instance_id, *, name=None, limit=50, offset=0) -> list[VariableChangeInfo]` | 查变量改过什么：字段 `name / old_value / new_value / source / acted_by / created_at`（精确字段名以模型定义为准），按时间倒序。外部修改 `source` 记为 `external_update`，任务办理/驳回写变量记 `task_complete`/`task_reject` 等。 |
| `list_incidents(instance_id=None)` | 查故障单列表（返回字典含 `id / instance_id / message / error_class / activity_code / state(open/resolved) / resolution`）。 |
| `resolve_incident(incident_id, action="resume", actor="admin") -> None` | 处置故障单（必须存在且 `open`，否则抛 `InstanceNotFoundError`）：`resume` 把 `suspended` 改回 `running`、补消费挂起期消息并补推进可完成令牌；`retry` 先重置该实例 `dead_letter` Job 为待执行再做同样恢复（两者**都不会当场重跑已回滚的同步 handler**，需恢复后重新提交现场留下的上游待办）；`skip` 跳过故障节点推进（会取消相关未完待办）；`cancel` 取消整张实例（终态 `cancelled`）；`fail` **终止整张实例**（终态 `terminated`，不是 `failed`）。`resume`/`retry` 只对 `suspended` 实例生效——实例已是 `running`（含补消息已自动恢复）或 `paused`、终态都会抛 `InstanceStateError`。孤儿故障单（实例随失败发起回滚不存在）用 `resume`/`retry` 只关闭单据、不重建实例。 |

**模拟试跑**：`simulate(code, *, variables=None, start_user="simulator", major=None, revision=None, spec=None, controls=None) -> SimulationReport`

- 适合「图纸还没发布先预演一遍」：传 `spec=`（定义字典）可以直接试跑草稿；传 `code=` 跑库里已发布版本。
- `controls` 用 `parse_controls(raw)` 归一，支持四个键：`decisions`（指定某节点的判断结果；
  一旦给了它就不再自动替人做决定）、`stubs`（给服务任务/子流程指定桩返回值）、`waits`（指定等待结果）、
  `clock`（虚拟时钟推进规则）。
- **故障注入**：`stubs` 里写 `{"节点code": {"$error": {"code": "GATEWAY_DOWN", "message": "模拟网关故障"}}}`。
  被测节点声明了 `on_error` 就会按真实出错路径走并记入报告 `errors_handled`；没声明则抛
  `SimulationFaultError`。另外，多分支没给 `decisions` 又没条件命中且没有默认边时，模拟会停在卡点
  （报告 `stalled_at` 非空），或触发未处置节点错误抛 `SimulationFaultError`。
- **副作用边界（重要）**：模拟实例在数据库里确实会落行，只是全部带 `simulated=True` 标记，
  `list_instances` / `list_tasks` / `task_history` / `paged_tasks` 等普通查询默认不返回它们。
  模拟不会向真实 outbox 投递事件、不会建真实定时 Job、外部动作一律用桩（stub）代替而不真正执行、
  失败不会生成真实故障单。需要彻底清掉模拟痕迹时可定期清理带 `simulated=True` 的记录。
- `start_simulation(...)`：参数与 `simulate` 相同，但只启动模拟实例而不自动推进，返回 `(instance_id, 解析后的控制参数对象)`；之后可用 `engine.runtime` 或推进函数手动驱动。
- `drive_simulation(engine, instance_id, controls=None)`：对已经建好的模拟实例继续按控制参数推进。

`SimulationReport` 主要字段：`instance_id` / `definition_code` / `final_state`（试跑结束时状态）/
`visited`（走过的节点）/ `stubbed`（被桩掉的外部节点）/ `stalled_at`（卡点，正常走完为 `None`）/
`route_decisions`（路径轨迹）/ `decisions` / `pending`（还需要人来决定的项）/ `stubs_applied` /
`advanced_minutes`（虚拟时钟推进了多少分钟）/ `errors_handled` / `notes`。

## 5. 任务：`engine.task`（`TaskService`）

### 5.1 查任务、按钮与传阅

- `list_tasks(*, instance_id=None, assignee=None, candidate=None, state="ready", include_simulated=False, limit=None, flow_code=None, priority=None, due_before=None) -> list[TaskInfo]`
  - 默认只列 `ready`（待办）状态的任务；结果按 `(created_at, id)` 稳定排序。
  - `assignee`：精确查某个人的待办；非空时裸 id（`"u1"`）和 `"user:u1"` 写法互认；
    `assignee=""` 精确匹配「还没被认领（assignee 为空）的任务」。
  - `candidate`：查「和这个候选用户/组有关的任务」。**注意默认也会带出已被别人认领的任务**；
    只想要「还在池子里、没人认领」的，要组合 `candidate="u1", assignee=""`（或按应用层过滤 `assignee`）。
  - 默认隔离模拟任务；只有指定 `instance_id` 定向查或显式 `include_simulated=True` 才会带出模拟任务。
  - `flow_code` 按流程定义编码过滤；`priority`（0–100 整数，仅 `user_task` 节点支持配置，默认 50）按优先级精确匹配；
    `due_before` 参数类型是 **`datetime`（naive UTC）**，筛首条时限到期时间早于该时刻的任务。
- `get_task(task_id) -> TaskInfo | None`：不存在时返回 `None`（不是抛异常）。
- `TaskInfo.available_actions`：**当前这张任务允许执行的动作列表**。页面按钮必须严格按这个列表渲染
  （例如暂停中的实例、会签已满足退出条件但尚有剩余任务时，列表会收窄或变空）。
  `procedo.api.KNOWN_TASK_ACTIONS` 是引擎动作全集的 frozenset。
- `procedo.contrib.hostkit` 提供 `describe_actions` 等帮手，把动作 key 翻成中文按钮名与所需参数说明。
- `list_cc_tasks(*, recipient=None, instance_id=None)`：查传阅件。
- `mark_cc_read(cc_id, user)`：把某条传阅标记为已读。传阅不会阻塞流程。

`TaskInfo` 字段：`id / instance_id / token_id / activity_code / name / assignee / task_type /
state / context_payload / priority / due_at / created_at / available_actions`。

### 5.2 办理、协作与撤回

| 方法 | 关键参数与行为 |
|---|---|
| `complete(task_id, actor, *, comment="", variables=None, idempotency_key=None) -> TaskCompleteResult` | 同意/提交办结。`variables` 与发起走同一套保留键与 input 契约校验；`idempotency_key` 防重复提交。 |
| `reject(task_id, actor, *, comment="", target=None, variables=None) -> TaskCompleteResult` | 驳回退回。目标优先取显式 `target`，其次取节点 `reject_target`，再退回来源节点。目标必须是前序可达人工节点；`variables` 可在驳回时一并修正。 |
| `claim(task_id, user)` / `unclaim(task_id, user)` | 候选任务认领 / 放弃认领。**坑提醒**：`unclaim` 当前按原字符串核对认领人——如果 `claim` 用的是 `"user:u1"`，后面 `unclaim` 传 `"u1"` 会被拒；建议全程统一传裸 id `"u1"`（`person_key` 归一已在 backlog）。 |
| `transfer(task_id, to_user, actor, comment="")` | 转办给别人。票/席位交给 `to_user`，自己不再占席；已办里记 `transfer`。 |
| `assist(task_id, users, actor, comment="")` / `complete_assist(task_id, actor, comment="")` | 协办：请别人帮忙看，协办人交回后**流程不推进**，决定权回到原办理人；协办不占会签票。 |
| `consult(task_id, users, actor, comment="")` / `complete_consult(task_id, actor, opinion="agree", comment="")` | 咨询：请别人给意见。`opinion` **只能是 `"agree"` 或 `"reject"`**（缺省 `"agree"`，写进已办 `outcome`），具体意见文字放 **`comment`**。意见不齐时主任务不能办结；意见全交回后发 `task_consult_finished` 事件，由主办理人拍板。咨询本身不产生否决票。 |
| `add_countersigner(task_id, users, actor, comment="") -> list[TaskInfo]` | 会签中途加签，总席位数 `item_count` 随之增加。 |
| `withdraw(task_id, actor, comment="") -> TaskInfo` | 撤回**本人已办的同意票**（仅限当前仍有效的那一轮，已被后续驳回/循环覆盖的旧票不能撤）。做法是追加一条 `outcome="withdrawn"` 历史记录（不改原票）、取消后续已生成的下游并重跑本节点。外部系统已经做过的动作引擎不会自动回滚，钩子和补偿失败也不阻断撤回。 |
| `anticipate(task_id, outcome="agree") -> AnticipateResult` | 只读预演：假如这张任务现在以 `outcome` 提交，节点会不会出（`node_exit`）、整张实例会不会走完（`instance_complete`）。不改任何数据。 |
| `activate_node(instance_id, activity_code, actor, participants=None) -> str` / `cancel_node(instance_id, activity_code, actor)` | 管理员手工激活/取消指定节点。 |

`TaskCompleteResult` 字段：`task_id`、`outcome`、`instance_state`（这次操作后实例的状态）、
`next_tasks`（本次操作后实例状态仍为 `running` 时，实例当前**全部** `ready` 待办——并行分支上早已存在但未办的待办也会包含；若实例已非 `running` 则为 `[]`）。另有 `dispatch_task_action(engine, task_id, action, *, actor, step)`
帮助按 `hostkit` 的 step 描述分发动作。

### 5.3 管理员直接干预实例/节点

- `finish_instance(instance_id, actor)`：强制完成实例。撤销在跑令牌、把在办的子实例连带置为 `cancelled`、
  补发节点退出事件，最后发 `process_completed` 与 `process_finished_by_admin` 事件。属于管理员兜底收场，慎用。
- `remove_instance(instance_id, actor)`：物理删除运行时数据（含子实例树）；outbox 里**已投递**的事件行才删，
  未投递事件保留给消费端处理。非运维清理不要调。

## 6. 历史与审计：`engine.history`（`HistoryService`）

全部只读，不修改流程状态：

| 方法 | 返回内容与排序 |
|---|---|
| `events(instance_id=None, *, limit=200, offset=0) -> list[EventInfo]` | 事件 outbox 记录（`EventInfo` 字段：`id / event_name / instance_id / payload / occurred_at`）。按 `(occurred_at, id)` 正序返回——这就是事件的稳定投递顺序；`limit=None` 取全量。 |
| `task_history(instance_id=None, assignee=None, *, limit=200, include_simulated=False) -> list[TaskHistoryInfo]` | 已办记录（只增不改）。指定 `instance_id` 时按时间线升序；不按实例时最近优先。`assignee` 裸 id 与 `user:<id>` 互认。`limit=None` 取全量。 |
| `paged_tasks(*, assignee=None, instance_id=None, offset=0, limit=50, include_simulated=False) -> Page` | 已办分页，返回 `Page(items, total, offset, limit)`。 |
| `instances(*, state=None, definition_code=None, major=None, revision=None, limit=100, offset=0, include_simulated=False) -> list[InstanceInfo]` | 分页列实例（默认不含模拟实例，`limit=None` 全量）。 |
| `tokens(instance_id) -> list[TokenInfo]` | 令牌轨迹。含 `token_no`（第几张令牌）、`activity_code`、`source_activity_code`、`state`、会签计数 `item_count/approve_count/disapprove_count`、`reject_flag`、`created_at/finished_at` 等。 |
| `route_decisions(instance_id) -> list[RouteDecisionInfo]` | 路由审计：每次节点做完选路一行，含 `source_activity`、`mode`（路由模式）、`edges`（各条件边公式与 true/false/no_fact 结果）、`selected`（实际选中的连线）、`snapshot`（当时的变量与注入事实快照）、`created_at`。无条件边不列在 `edges` 明细里。 |
| `trace_instance(instance_id, *, limit=None) -> list[TraceEntry]` | 把令牌、已办、事件合并成按时间排序的时间线（`TraceEntry(time, kind, title, detail)`）。`limit` 是对每类来源分别取数的条数上限，缺省全量。 |
| `archive_instance(instance_id) -> dict` | 把实例信息、令牌、已办、路由审计等导出成一个字典，方便落档或交接。 |

## 7. 消息与等待：`engine.messages`（`MessageService`）

先分清两个最常用入口（`publish_message` 与 `correlate_message`）：

| 方法 | 行为对比 |
|---|---|
| `publish_message(name, correlation_key="", payload=None, *, message_id=None, ttl_seconds=86400) -> bool` | **可缓冲的消息**。此刻有实例在等（`wait` 订阅或 `start_on_message` 声明）就立刻送达并返回 `True`；此刻没人等就先放进消息缓冲表（默认保留 24 小时），后面进入等待的订阅可以消费它并返回 `False`（返回 `False` 表示「这次没当场命中等待者」，不是发送失败）。相同 `message_id` 重复发布只处理一次。 |
| `correlate_message(name, correlation_key="", payload=None, *, message_id=None, instance_id=None) -> dict \| None` | **不缓冲的同步关联**。此刻有人等就立即推进并返回签收字典（含 `matched/duplicate/instance_id/node_id/message_name/business_key/definition_code`）；没人等就返回 `None`，消息不存库。重复 `message_id` 返回上次结果并带 `duplicate=True`。传 `instance_id` 时只在指定实例内找订阅（防止两张单同时等同一个信号时串单），此时不再触发 `start_on_message`。 |

其余方法：

- `signal(name) -> int`：广播信号，唤醒所有正在等同名消息且无需特定关联键的订阅，返回唤醒数量。
- `waiting(name=None, correlation_key=None) -> list[dict]`：反查现在哪些实例/节点正在等消息（含流程 code、业务键、开始等待时间）。
- `list_messages(*, name=None, correlation_key=None, kind=None, state=None, offset=0, limit=50) -> list[dict]`：合并查询未消费的消息缓冲与订阅记录。
- `subscribe(...)` 与 `close_subscriptions(instance_id, *, node_id=None)`：订阅的底层登记/关闭接口，通常由 `wait` 节点自动调用，宿主很少手工调。

`wait` 节点的匹配细节：进入节点时把 `message.name` 和 `correlation_key` 求值一次固定下来；
收到消息后按 `output_mappings` 把 `payload.*` 映射进流程变量（不配 `output_mappings` 就把 payload 顶层键合并进变量）；
同时配了 `timeout` 时先到先生效。等消息结果出来后，出边可用 `wait.result`（`"matched"` 消息到了 / `"elapsed"` 时间到了）
区分走哪条路。暂停中的实例不消费消息，暂停期间到期的 `wait` 时限在恢复后顺延。

## 8. 两类 Job：`engine.jobs` 与 `engine.worker_jobs`

这两套机制名字像，其实完全独立，也别跟 `service_task` 节点混为一谈：

1. **`engine.jobs`（`JobScheduler`）管引擎内部的定时任务**：节点超时 `deadlines`、实例 `deadline`、
   `wait.timeout` 都靠它触发。
   - 不启动后台轮询时，定时任务**不会自动触发**。生产环境二选一：`engine.jobs.start(interval_seconds=30)`
     在进程内起后台调度（需要 `pip install "procedo[jobs]"`），或者外部 cron/宿主定时循环调用 `procedo tick` 或
     `engine.jobs.tick()`。
   - `engine.jobs.tick(*, now=None, limit=None) -> int`：手动执行一轮到期定时任务，返回处理条数。
     积压很多时用 `limit` 分批消化（`limit` 必须是正整数）。
   - `engine.jobs.requeue(job_id)`：把已经进 `dead_letter` 的内部 Job 重新排入待执行队列。
   - `engine.jobs.run_virtual(job_id, moment)`：按指定虚拟时间执行一个定时 Job（测试/模拟用）。
   - `engine.jobs.stop()`：停止后台调度。
2. **`engine.worker_jobs`（`JobService`）管交给外部进程干的活**（`service_task` 没有 `mode="worker"` 这种字段，
   下面方法属于独立的外部任务队列）。

### 外部 worker Job 的真实契约（已实测）

```python
# 1) 建一个外部活，挂在某实例名下；返回 job_id
job_id = engine.worker_jobs.create_worker_job(
    job_type="send_email", instance_id=instance_id, payload={"to": "u_zhang"},
    max_retries=3,
)

# 2) 外部 worker 进程领取活：领到即上租约，默认 300 秒租约（visibility_timeout_seconds）
claims = engine.worker_jobs.activate_jobs(
    ["send_email"], worker_id="worker-1", max=10, visibility_timeout_seconds=300
)
for claim in claims:  # JobClaim 有 job_id / job_type / payload / max_retries
    print(claim.job_id, claim.payload)

# 3a) 干完了：保存结果并把 Job 状态改成 done（注意：这只改 Job 表！）
engine.worker_jobs.complete_job(job_id, worker_id="worker-1", output={"sent": True})

# 3b) 干砸了：汇报失败；还有剩余失败额度就退避后重新可领，额度用完进 dead_letter 并挂起实例
result = engine.worker_jobs.fail_job(job_id, worker_id="worker-1", error="SMTP 超时")
# result 是 "scheduled"（安排稍后重试）或 "dead_letter"（重试耗尽）
```

必须记住的四条规则：

- **`complete_job` 不会推进流程、不会自动把 `output` 写进流程变量。** 它只把 Job 标为 `done` 并把
  `output` 存进 Job 的 `result_payload`。要让流程继续走，必须再调用 `correlate_message` / `publish_message`
  唤醒对应的 `wait` 节点（见下面完整例子）。
- **`max_retries` 是「允许失败的总次数」，不是「额外重试几次」。** 默认 `max_retries=3` 表示：第 1、2 次失败
  退避后重排（`retry_count` 分别变 1、2），第 3 次失败就进 `dead_letter`；所以 `max_retries=1` 表示**第一次失败就进死信**。
  `fail_job(..., retries=...)` 可让 worker 显式告诉引擎还剩几次机会；不传则按 `max_retries - retry_count` 算。
- **退避与租约**：失败退避默认首次 1 秒、每次翻倍、上限为初始值的 100 倍；也可在 `fail_job` 传
  `backoff_seconds` 指定本次等待秒数。退避没到的 Job 别的 worker 领不走。租约一旦过期（`lease_until < now`），
  即使还没被别人领走，原持有者再调 `complete_job` / `fail_job` 也会被拒绝（抛 `JobStateError`）——引擎不自动续租。
- **进 `dead_letter` 后的处理**：`fail_job` 进 `dead_letter` 会同时生成一条 open 故障单、把实例置为
  `suspended` 并发出 `job_dead_lettered` 事件。修好外部问题后：先把故障 Job 重派（例如运维调 `requeue` 或重新建 Job），
  再调 `resolve_incident(incident_id, action="resume")` 恢复实例。注意 `requeue` 不会自动关掉旧故障单。
- `list_jobs(*, state=None, job_type=None, instance_id=None, job_kind="worker", offset=0, limit=50)`
  默认只查 `job_kind="worker"` 的外部 Job（内部定时 Job 请用 `job_kind="timer"` 等对应类别查询）。

### 推荐且已跑通的闭环写法：service_task 派活 + wait 等回调

```python
import json
from procedo.api import EngineConfig, ProcessEngine, create_registry, load_definition

engine = ProcessEngine(EngineConfig())

# handler 固定两个参数 (ctx, params)；通过闭包拿到 engine 往外派活
def enqueue_bill(ctx, params):
    return engine.worker_jobs.create_worker_job(
        job_type="sync_bill",
        instance_id=ctx.instance.id,
        payload=dict(params or {}),
    )

engine.register_handler("enqueue_bill", enqueue_bill)

spec = {
    "code": "worker_recipe",
    "nodes": [
        {"code": "s", "kind": "start"},
        {"code": "dispatch", "kind": "service_task",
         "action": "enqueue_bill", "params": {"order_id": "A-1"}},
        {"code": "wait_result", "kind": "wait",
         "message": {"name": "bill_synced"},
         "output_mappings": {"receipt": "payload.receipt"}},
        {"code": "e", "kind": "end"},
    ],
    "flows": [
        {"source": "s", "target": "dispatch"},
        {"source": "dispatch", "target": "wait_result"},
        {"source": "wait_result", "target": "e"},
    ],
}

engine.repository.deploy(load_definition(json.dumps(spec), create_registry()))
iid = engine.runtime.start_process("worker_recipe", start_user="u_1001")
assert engine.runtime.get_instance(iid).state == "running"  # 停在 wait_result

# —— 下面是外部 worker 进程里干的事 ——
claim = engine.worker_jobs.activate_jobs(["sync_bill"], worker_id="w-1")[0]
# ... 真正调用外部系统同步账单 ...
engine.worker_jobs.complete_job(claim.job_id, worker_id="w-1", output={"ok": True})
# 关键一步：主动发消息把流程叫醒
engine.messages.correlate_message("bill_synced", payload={"receipt": "R-001"}, instance_id=iid)

assert engine.runtime.get_instance(iid).state == "completed"
assert engine.runtime.variables_of(iid)["receipt"] == "R-001"
engine.close()
```

> 想给 `correlate_message` 加上防串单关联键时，把 `wait.message.correlation_key` 设成 CEL（例如
> `instance.business_key`），发消息时传同一个 `correlation_key`。

## 9. 组织目录与表达式

### 组织目录接口（三层协议）

- `CoreOrgDirectory`（内核最低要求，**4 个成员**）：
  - `is_member(user, group) -> bool`：判断人是否在组里（组格式 `role:xxx` 或 `org:xxx`）。
  - `snapshot(subject) -> dict`：办理人身份快照（定格任务当时的归属信息）。
  - `delegation_of(user_id, when=None) -> str | None`：某人某天是否把审批权委托给别人；无委托返回 `None`。
  - `admins`（**属性**，`list[str]`）：无人办理时的兜底管理员名单。
- `RichOrgDirectory`（宿主取人词汇用的扩展面，在 Core 之上再加 **8 个方法**，合计 11 个方法 + `admins` 属性 = 12 个成员）：
  - `subjects_in(group)`、`manager_of(user_id)`（吃用户 id 返回直属上级；吃 `org:部门` 返回部门负责人）、
    `user_exists(user_id)`、`department_of(user_id)`、`department_head(department)`、`parent_department(department)`、
    `users_with_role(role, *, within=None)`、`users_in_department(department, *, recursive=False)`。
- `OrgDirectoryLike` 是 `RichOrgDirectory` 的别名，方便老代码类型标注继续用。
- `StaticOrgDirectory.from_yaml(path)` / `.from_dict(dict)` 是自带实现；要接数据库用户/部门表，自己写个类实现
  上述方法（最小实现 Core 四个成员）传给 `EngineConfig.org` 即可。数据库版参考代码在 `examples/org_directory/`
  （`from examples.org_directory.store import DirectoryStore`，只在源码/sdist 或拷入宿主后可用，不在 wheel 里）。

### 官方取人词汇与表达式函数

```python
from procedo.contrib import cel_vocabulary
engine = ProcessEngine(EngineConfig(org=org, expression_functions=cel_vocabulary(org)))
```

`cel_vocabulary(org)` 注册 6 个纯读函数：`manager_of`（人 id → 其 `manager`；`org:xxx` → 部门负责人；不接受 `role:` 开头参数）、
`manager_chain`（上溯 n 级组成的上级链；`n<0` 表示一路取到顶，遇到自指或环路自动截断）、
`manager_at`（第 n 级上级，层数不够返回 `None`）、`users_with_role`、`users_in_org`、`has_role`。

自定义词汇：实现 `ExpressionFunctions` 端口，或直接用 `ExpressionFunction(FunctionSignature(params, returns), fn)`
配合注册表包装。`fn` 必须是纯函数（不依赖当前事务上下文、不修改流程变量）。

表达式里引擎自己注入的事实（位点限制由 `identifier_entries()` / `engine_functions()` 给出，权威清单在
`procedo/expr/catalog.py`）：

- 全位点或大部分位点可用：`now`（当前时间）、`initiator`（发起人）、`instance`（实例概要信息）。
- `prev_task`：**最近一条有效的审批表决**（`task_type=approval` 且 `outcome` 为 `agree` 或 `reject`，
  且未被撤回）。自动通过 `auto_pass`、协办/咨询交回、转办记录都不算；已撤回票也不算。没有任何有效表决时不注入
  `prev_task`，条件里引用会按「无事实」处理（条件不成立），直接访问 `.assignee` 会报空值错误——所以稳妥写法是
  `prev_task != null && prev_task.assignee == ...`（注意 CEL 变量缺省预检行为见第 5 章）。
- `task`：当前任务计数与标识（`task.assignee` / `task.item_count` / `task.approve_count` / `task.disapprove_count` 等）。
- `node("节点code")`：查询某个节点的事实（`runs` 已结束轮数、`skipped`、`assignee`/`outcome`/`comment`/
  `finished_at`/`used_time` 最近一条有效表决的人物快照、`item_count`/`approve_count`/`disapprove_count`）。
  只在 7 个位点可用：`condition` / `subjects`（含候选槽）/ `wait_correlation` / `response` / `assign` /
  `error_condition` / `error_mapping`。
- `wait.result` 只在 `wait` 节点出边条件里可用；`child_total` / `child_completed` / `child_failed` 只在子流程
  多实例 `completion` 公式里可用；`error.code` / `error.message` 只在出错处理位点可用。

## 10. 事件与 outbox 消费

- 引擎自发事件的名字集合就是 `DomainEvent` 枚举（**48 个成员**）。自定义节点里用 `ctx.emit(...)` 发出的业务自定义事件名
  不会强行限制在枚举内，但建议同样走稳定字符串并自带幂等消费。
- 事件按 `(occurred_at, id)` 顺序落 outbox，投递至少一次；消费方**必须按事件 `id` 幂等去重**。
- 官方帮手：
  - `IdempotentSink(emit, *, memory=100000)`：包装你的回调 `emit(event_dict)`，用有容量上限的内存集合按事件 `id`
    去重（重启后不保留这份内存去重表——跨重启去重要靠业务库唯一键或你自己的表）。它也实现了 `ExpressionFunctions` 无关，
    只是可调用 sink。
  - `OutboxConsumer(factory, sink, *, engine_id="default", batch_size=100)`：`factory` 传 `engine.session_factory`，
    `sink` 传可调用对象（如 `IdempotentSink(handle)`）。`poll()` 拉一轮返回投递条数，`drain(max_batches=100)` 连续拉直到清空，
    `purge_delivered(retention_days=None)` 清理已投递事件（默认不自动删历史，必须显式传保留天数）。
  - 多副本同时跑 `OutboxConsumer` 时，引擎没有用数据库 `SKIP LOCKED` 独占拉取，同一条事件可能被投给多个消费者——
    这在契约内，最终业务去重请落库（如消费记录表唯一键）。

## 11. 扩展点：自定义节点、钩子与撤回策略

- **自定义节点**：定义一个 `FlowNode` 子类（字段继承 `code/name/kind/advance_policy/hooks/properties`），
  再写 `NodeBehavior` 子类并声明 `spec_cls`；通过 `config.node_registry.register(kind, spec, behavior, ui=...)` 注册。
  - `NodeRegistry()` 方法：`kinds()`、`register(kind, spec, behavior=None, *, replace=False, ui=None)`、
    `spec_cls(kind)`、`behavior_cls(kind)`、`registration(kind)`。`create_registry()` 返回内置 9 种节点已注册好的注册表。
  - 行为实例应当无状态（引擎按节点临时构造，不要往 `self` 上存跨命令数据）；逻辑写在 `on_enter(ctx)`、
    `try_complete(ctx)`、`on_exit(ctx)`、`on_cancel(ctx)`、`on_fail(ctx)` 等方法里。
  - `NodeContext` 提供 `variables`（返回内部可变字典本身，直接 `ctx.variables.update({...})` 即可写变量，
    随当前命令事务一起提交/回滚；同时会自动进变量血缘）、`session`、`instance`、`token`、`emit(event_name, payload)`、
    `create_task`、`complete_instance`、`complete_and_route` 等。钩子（hooks）**只观察和写变量，不直接决定路由**；
    自定义节点行为（`NodeBehavior`）通过 `try_complete(ctx)` / `on_task_completed(...)` 返回或调用推进原语控制本节点推进。
  - 行为标志：`owns_pending_tasks`（是否有自己的待办）、`performs_external_work`（是否调外部动作；
    模拟时会用桩替代；若没覆写 `on_withdraw` 注册时会给出一次提示）、`advances_on_message`（消息命中即推进）。
  - 撤回：`on_withdraw(ctx, reason)`（`reason` 是 `WithdrawReason.SOURCE_WITHDRAWN` 或
    `UPSTREAM_WITHDRAWN`；best-effort，失败只记日志不阻断撤回）；`plan_withdraw_rebuild(ctx, actor=...)`
    返回 `WithdrawRebuildPlan(strategy=..., participants=...)`。内置策略枚举 `RebuildStrategy`：
    `default` / `serial_suffix` / `resubmit` / `parallel_inherit`（`serial_suffix` 只在串行会签场景，
    其余自定义策略名对应在 `EngineConfig.withdraw_strategies` 注册的 `WithdrawRebuildStrategy` 实现）。
    `replay_safe` 已弃用，仅为兼容保留，不再拦截撤回。
  - `InMemoryNodeContext(node, variables=None)` 供脱离数据库单测行为类使用。
- **声明式钩子**：写在节点 `hooks`（`on_enter` / `on_exit` / `on_cancel` / `on_fail`）或连线 `on_take`：
  `{"handler": "已注册的handler名", "params": {...}}`。handler 未注册或抛错按技术故障处理（会影响命令回滚与故障单），
  但撤回路径中的 `on_withdraw` 钩子除外（它只记日志）。
- **预置调用器例子**：`from procedo.contrib.callers import sql_execute, http_request`。它们只是普通 handler 例子：
  `sql_execute(sa_engine)` 执行 SQL，`http_request(httpx_client)` 发 HTTP 请求（需安装 `procedo[callers]` 与 SQL 驱动）。
  它们不做业务审计留痕、不保证业务幂等——鉴权、重试、`Idempotency-Key` 或去重键都从 `params` / 业务变量里由你的
  handler 自己处理。详见[第 10 章](manual/10-extend.md)。

## 12. 其他公开函数、数据模型与常量（107 符号全索引）

### 12.1 定义、图与校验函数

- `load_definition(data, registry)` / `load_definition_file(path, registry)`：从 dict/JSON 字符串或文件装载定义；
  未知节点 `kind` 抛 `UnknownNodeKind`，结构类型不合法抛 `InvalidDefinitionData` / pydantic 校验错误。
- `validate_definition(definition, registry, *, org_configured=None, expression_functions=None) -> list[ValidateIssue]`：不连库的纯设计时校验。
- `create_registry() -> NodeRegistry`：创建含 9 种内置节点的注册表。
- `FlowBuilder(code, name="")`：链式构建定义。节点方法 `start / end / user_task / service_task / branch / assign / cc_task / wait / call_activity / node`；
  连线方法 `connect(source, target)`（无条件直连）和 `flow(source, target, *, name="", condition=None, default=False, on_error=False, **fields)`；
  `.build(registry=None, *, major=1, revision=1, status=..., variables=None, response=None)` 生成 `ProcessDefinition`。
- `export_mermaid(definition) -> str`：把定义导出为 Mermaid 流程图文本（只读展示，不是定义格式）。
- `semantic_diff(base, target) -> list[dict]`：对比两份定义的语义差异列表。
- `FlowNode` / `MultiInstance` / `FlowResponse` / `ProcessVariable` / `ProcessDefinition`：核心定义模型
  （顶层字段表见[第 3 章](manual/03-definition.md)；顶层连线数组叫 `flows`，每项 `source` / `target`）。
- 枚举：`RouteMode`（`first_match` / `all_match`）、`IssueLevel`（`ERROR` / `WARNING`）、`InstanceState`
  （`running / suspended / completed / terminated / cancelled`）、`TokenState`、`RebuildStrategy`、`WithdrawReason`。

### 12.2 表达式、模拟与剧本辅助

- `evaluate_condition(condition, variables, functions=None) -> bool`：按引擎 CEL 护栏求布尔表达式。
- `evaluate_formula_value(formula, variables, functions=None) -> Any`：求任意值表达式（支持整数小数混算）。
- `reserved_identifiers() -> frozenset`：13 个不可被流程变量占用的保留标识符集合。
- `identifier_entries()` / `engine_functions()`：返回保留标识符与引擎注入函数（`node`）的目录项元组/映射。
- `port_function_entries(port)`：从 `ExpressionFunctions` 端口读取已注册函数的目录项映射。
- `expression_functions_of(config)`：从 `EngineConfig` 提取可调用的函数名字典（供自定义求值调用）。
- `simulate_route(definition, variables, *, functions=None, assumptions=None)`：不连库、不写数据的静态路径推演（返回 `DryRunResult`）。
- `parse_controls(raw)`：把字典归一为 `SimulationControls`。
- `drive_simulation(engine, instance_id, controls=None)`：推进已创建的模拟实例。
- `parse_scenario(raw) -> dict` / `run_scenario(engine, code, scenario, *, spec=None, major=None, revision=None) -> ScenarioReport`
  / `ScenarioReport`：流程测试剧本解析、执行与报告（CLI 用法见[第 11 章](manual/11-deploy.md)）。
- `find_pending_task(engine, instance_id, *, node, by=None) -> TaskInfo`：在剧本/测试断言里找指定节点的待办任务。

### 12.3 常用返回模型

`InstanceInfo`、`TokenInfo`、`TaskInfo`、`TaskHistoryInfo`、`EventInfo`、`RouteDecisionInfo`、
`TraceEntry`、`VariableChangeInfo`、`Page`、`VersionVerdict`、`ValidateIssue`、`TaskCompleteResult`、
`AnticipateResult`、`InstanceResult`、`FlowResult`、`SimulationReport`、`SimulationControls`、
`ScenarioReport`、`FunctionSignature(params, returns, label="")`、`FunctionEntry(name, params, returns, label="", positions=..., note="")`。
这些模型的字段名与第 3–9 节正文中说明一致，可直接用属性访问，也可 `.model_dump()` 转字典。

### 12.4 错误族（都可 `from procedo.api import ...`）

所有引擎业务/运行异常都继承自 `ProcedoError`。常用错误对照表（HTTP 映射以参考实现为准，见 `procedo.contrib._http_errors`）：

| 错误类 | 什么时候抛出 | 调用方怎么办 |
|---|---|---|
| `InvalidDefinition` | 发布/校验时有设计时 `ERROR`（或严格模式下部署期 ERROR） | 读 `issues` / 消息里的规则编码改定义 |
| `InvalidDefinitionData` | JSON 装载后字段类型、取值范围不合法 | 修正定义字段 |
| `UnknownNodeKind` | `kind` 未在 `node_registry` 注册 | 检查 `kind` 拼写或先注册自定义节点 |
| `DefinitionError` | 定义操作通用基类（下面几个具体错误继承它或同属定义族） | 按具体子类处理 |
| `DefinitionNotPublishedError` | 指定 `code` / 版本未发布 | 先 deploy 或改对版本号 |
| `DefinitionRetiredError` | 流程已 `retire`，不能再发起新单 | 重新 deploy 新版本或换流程 |
| `DefinitionConflictError` | 并发部署撞唯一约束 | 重试 deploy（相同内容会命中幂等判定） |
| `DuplicateStartError` | `start_process` 幂等键重复且 `reuse="reject"` | 查原实例或改 `reuse` 策略 |
| `InstanceNotFoundError` | 实例 id 不存在 | 核对 id |
| `InstanceStateError` | 当前实例/故障单状态不允许该操作（如暂停或终态实例办任务、对孤儿故障单用 `skip`） | 先查实例状态再选动作（REST 映射 409） |
| `TaskNotAvailableError` | 任务不在可办状态、已被他人领走、无权认领、或调用动作不在 `available_actions` | 重新拉任务列表和按钮 |
| `InputContractError` | 写入保留标识符、变量不在白名单、超 256KB、类型不符、或违反 input JSON Schema（含 `complete` / `update_variables` / `node_output` 边界） | 修正输入。**这是业务校验失败，不产生故障单**：当前命令回滚（人工提交时原任务仍可修改后重交；若纯自动 `start_process` 里节点输出违约，整张发起回滚且不落实例）。 |
| `LockConflictError` | 并发修改同一行触发乐观锁冲突，重试次数用完 | **唯一明确建议调用方重试的信号** |
| `NodeError(code, message)` | 宿主 handler 主动抛出的带业务码故障 | 若节点配了 `on_error` 可接住分流；未接住按技术故障挂起出故障单 |
| `EngineExecutionError` | 节点或内部命令未处置的技术故障（已挂起或命令回滚并视阶段出故障单） | 查故障单与日志，修好 handler/环境后 `resolve_incident` |
| `UnknownHandler` | 引用了未注册的 handler（运行期硬触发场景） | 先 `register_handler` |
| `ConditionError` / `FormulaError` | CEL 条件或公式语法/求值失败（除零、非法函数参数、类型不匹配等） | 修正表达式；运行期未处置按技术故障处理 |
| `NoParticipantError` / `ParticipantLimitError` / `ParticipantCountMismatchError` | 取人为空且未开兜底、超过 `max_participants`、单人位算出多人等取人错误 | 查找人规则与组织目录数据 |
| `OrgConfigError` | `org.yaml` 格式或组织配置非法 | 修正组织文件 |
| `SimulationFaultError` | 模拟中注入/撞上未处置的节点故障 | 给该节点加 `on_error` 或调整 `stubs` / `decisions` |
| `JobStateError` | 外部 worker 对不存在、非 leased 状态、已被别人持有或租约已过期的 Job 汇报结果 | 停止交差，让下一次 `activate_jobs` 重新分配 |

### 12.5 事务、时钟与版本兼容辅助

- `utc_now() -> datetime`：当前 naive UTC 时间。
- `active_session_for(engine)`：如果当前线程已处在该引擎的某个命令事务中，返回那个会话；否则返回 `None`（嵌套命令用）。
- `savepoint(session)`：在已有 SQLAlchemy 会话内开一个数据库存档点的上下文管理器（供 handler/扩展自己分块回滚用）。
- `API_VERSION`：字符串 `"3.0"`。门面符号新增属 minor；删符号、改签名属 major。
  官方插件声明 `REQUIRES_PROCEDO_API` 时**主版本必须与门面一致**、声明的次版本不能高于实际门面次版本。
- `KNOWN_TASK_ACTIONS`：引擎已知任务动作标识的 `frozenset`。

## 13. REST `/v2` 与 MCP 参考实现的位置

这两套对外协议壳**不在 Python wheel 里**，放在仓库/sdist 的 `examples/` 下，引擎核心只通过 `procedo.api` 被它们调用：

- **REST `/v2`**：`examples/rest/`（需安装 `fastapi`、`uvicorn`、`httpx` 等开发依赖）。
  启动方式见 `examples/rest/README.md`：源码根目录可 `uvicorn examples.rest.app:app`，或在宿主 FastAPI 里
  `register_rest_routes(app, engine)`。全部端点统一在 `/v2` 前缀下（`register_rest_routes` 只有 `(app, engine)` 两个参数，
  不接受自定义前缀；需要自定义 `/api` 之类前缀的宿主参考 `examples/todo_center` 自带 JSON 路由的做法），
  经 OpenAPI 实测共 **40 个路径模板**
  （`/v2/instances/{instance_id}/variables` 上同时有 GET 和 PATCH，所以是 40 个路径、41 个 HTTP 方法）。
  按业务分组，路径数相加正好 40：

  - **定义（5 个路径）**：`POST /v2/definitions/deploy`、`POST /v2/definitions/search`（查定义列表用 POST，不是 GET）、
    `POST /v2/definitions/validate`、`GET /v2/definitions/{code}`、`POST /v2/definitions/{code}/retire`。
  - **事件与健康检查（2 个路径）**：`POST /v2/events/search`（事件检索）、`GET /v2/health`（**不是** `/healthz`）。
  - **故障单（2 个路径）**：`POST /v2/incidents/search`、`POST /v2/incidents/{incident_id}/resolve`。
  - **实例（11 个路径）**：`POST /v2/instances`（body `sync=true` 时：跑完 200 返回 `InstanceResult`，没跑完 202 且 `result=null`）、
    `POST /v2/instances/search`、`GET /v2/instances/{instance_id}`、`GET /v2/instances/{instance_id}/result`、
    `POST /v2/instances/{instance_id}/pause`、`POST /v2/instances/{instance_id}/resume`、
    `POST /v2/instances/{instance_id}/cancel`、`POST /v2/instances/{instance_id}/terminate`、
    `POST /v2/instances/{instance_id}/signal`（向实例发信号）、`GET`+`PATCH` 共用一条路径 `/v2/instances/{instance_id}/variables`、
    `GET /v2/instances/{instance_id}/variables/history`。
  - **外部 Job（4 个路径）**：`POST /v2/jobs/activate`（worker 领活）、`POST /v2/jobs/search`、
    `POST /v2/jobs/{job_id}/complete`、`POST /v2/jobs/{job_id}/fail`。
  - **消息（2 个路径）**：`POST /v2/messages/publish`、`POST /v2/messages/search`。
    **没有** `/v2/messages/correlate` 路由——需要精确唤醒某个实例走实例下的 `signal`；`wait` 订阅消息走 `publish`。
  - **任务（14 个路径）**：`POST /v2/tasks/search`（待办搜索）、`POST /v2/tasks/history/search`（已办搜索；body 用 `filter` + `page` 对象），
    加上 **12 个 `POST /v2/tasks/{task_id}/...` 动作端点**：`add_countersigner`、`anticipate`、`assist`、`claim`、
    `complete`、`complete_assist`、`complete_consult`、`consult`、`reject`、`transfer`、`unclaim`、`withdraw`。
    **没有** `GET /v2/tasks/{task_id}` 单条详情路由、**没有** `complete` 之外的 `PUT` 修改任务路由；`complete_consult` 的 body 用 `opinion`（`"agree"`/`"reject"`）+ `comment`（意见文字）。

  下面是程序从 OpenAPI 导出的 40 行原样核对表（每行一个路径，共 40 行；`{variables}` 那行标了 GET 和 PATCH 两个方法）：

  ```text
  POST   /v2/definitions/deploy
  POST   /v2/definitions/search
  POST   /v2/definitions/validate
  GET    /v2/definitions/{code}
  POST   /v2/definitions/{code}/retire
  POST   /v2/events/search
  GET    /v2/health
  POST   /v2/incidents/search
  POST   /v2/incidents/{incident_id}/resolve
  POST   /v2/instances
  POST   /v2/instances/search
  GET    /v2/instances/{instance_id}
  POST   /v2/instances/{instance_id}/cancel
  POST   /v2/instances/{instance_id}/pause
  GET    /v2/instances/{instance_id}/result
  POST   /v2/instances/{instance_id}/resume
  POST   /v2/instances/{instance_id}/signal
  POST   /v2/instances/{instance_id}/terminate
  GET/PATCH  /v2/instances/{instance_id}/variables
  GET    /v2/instances/{instance_id}/variables/history
  POST   /v2/jobs/activate
  POST   /v2/jobs/search
  POST   /v2/jobs/{job_id}/complete
  POST   /v2/jobs/{job_id}/fail
  POST   /v2/messages/publish
  POST   /v2/messages/search
  POST   /v2/tasks/history/search
  POST   /v2/tasks/search
  POST   /v2/tasks/{task_id}/add_countersigner
  POST   /v2/tasks/{task_id}/anticipate
  POST   /v2/tasks/{task_id}/assist
  POST   /v2/tasks/{task_id}/claim
  POST   /v2/tasks/{task_id}/complete
  POST   /v2/tasks/{task_id}/complete_assist
  POST   /v2/tasks/{task_id}/complete_consult
  POST   /v2/tasks/{task_id}/consult
  POST   /v2/tasks/{task_id}/reject
  POST   /v2/tasks/{task_id}/transfer
  POST   /v2/tasks/{task_id}/unclaim
  POST   /v2/tasks/{task_id}/withdraw
  ```
  - 错误映射：业务校验 `422`、资源不存在 `404`、状态冲突 `409`、权限拒绝 `403`（操作人通过 `X-Procedo-Actor` 头或请求体 `actor` 传入，以各路由实现为准）。
- **MCP（21 个工具）**：工具参数校验、业务逻辑与结果包装在 wheel 内的 `procedo/contrib/mcp/`（不依赖 mcp SDK）；
  stdio 服务器壳在 `examples/mcp/server.py`（运行 `python -m examples.mcp.server`，需装 `mcp>=1.10.1,<2`）。
  21 个工具名：`validate_spec`、`dry_run`、`deploy`、`definition_drift`、`list_definitions`、`start_instance`、
  `query_instance`、`signal_instance`、`publish_message`、`update_instance_variables`、`list_my_tasks`、
  `claim_task`、`complete_task`、`reject_task`、`anticipate_task`、`pause_instance`、`resume_instance`、
  `cancel_instance`、`terminate_instance`、`list_incidents`、`resolve_incident`。
  - `start_instance` 支持 `sync=true` 返回 `{instance_id, state, result}`；`query_instance` 返回里带 `result`。
  - 所有写工具 `actor` 必填（裸 id）；业务或参数错误以 MCP `isError=true` 返回统一 JSON `{"error": {"code","message","details"}}`；
    工具参数有严格形状检查（比如 ID 传成对象、整数传成字符串都会报错，不静默强转）。
  - 这 21 个工具刻意冻结不再随意扩，完整操作能力走 Python 门面或 REST。
