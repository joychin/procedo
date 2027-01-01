# procedo API 参考（对齐 API_VERSION 3.0——门面契约版本见 procedo.api）

> 入口：`ProcessEngine(config?)` → 四服务 `engine.repository / runtime / task / history` + `engine.jobs / engine.messages / engine.worker_jobs`。
> 所有写操作带 `actor` 归因（acted_by 落历史/流水，人/AI 一律裸 id——引擎不区分主体类型）。
> **公开面纪律**：宿主/扩展只准 `from procedo.api import …`（符号快照冻结）；内部深路径随时可变，不构成兼容承诺。

## 装配

```python
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory

engine = ProcessEngine(EngineConfig(
    db_file="procedo.db",                     # 默认内存 SQLite
    org=StaticOrgDirectory.from_yaml("org.yaml"),  # 参与者体系（可选；取人词汇数据源）
    history_level="full",                     # none / activity / audit / full（audit 当前同 full 全记）
))
# DB 版目录：参考实现已外移至 examples/org_directory（不在 wheel 内，拷入宿主后使用）——
from examples.org_directory import DirectoryStore
store = DirectoryStore(engine.session_factory)
engine.config.org = store
engine.register_handler("my_action", handler) # ServiceTask 动作 / 声明式钩子
engine.close()
```

## RepositoryService（定义，`engine.repository`）

| 方法 | 说明 |
|---|---|
| `deploy(definition, *, published_by="system", target_major=None, force_major_reason="", allow_minor_reason="") -> VersionVerdict` | 部署定义（新增与更新同一操作，强制校验，发布即 publish、内容不可变）；major/revision 破坏性判定自动推进，target_major 续发维护分支，覆盖判定必须带 reason（进事件） |
| `verdict(...)` | 破坏性判定预演（不落库） |
| `validate(definition) -> list[ValidateIssue]` | 设计时校验（结构/可达性/CEL 全位点静态检查/图级 lint；与 deploy 同入参：目录配置/表达式函数注册表联动） |
| `pre_deploy_issues(definition) -> list[ValidateIssue]` | 发布前全量预演（设计时 + 部署期 L3/L4 引用检查，不落库；REST `/v2/definitions/validate` 与 deploy 响应 `warnings` 的数据源） |
| `get_definition(code, major=None, revision=None)` / `get_definition_json(...)` | 取已发布定义（缺省最高 major 的最高 revision；只给 major 取该分支最新 revision；revision 不可单独指定） |
| `list_definitions(*, code_prefix="", latest_only=True)` | 定义清单（默认每 code 只列最高发布版，含 retired 标记） |
| `retire(code, actor="admin", reason="") -> int` / `purge(code, actor="admin", *, force=False) -> int` | 定义退役 / 物理清除（retire 后不可新发起，在途实例不受影响） |
| `definition_drift(directory) -> dict` | 文件与库的漂移对账（配置即代码对齐） |
| `latest_row(code)` / `published_versions(code)` / `list_summaries()` | 已发布定义查询（草稿已外移至设计器/web 侧文件存储，不再入库） |

## RuntimeService（实例，`engine.runtime`）

| 方法 | 说明 |
|---|---|
| `start_process(code, *, start_user, variables=None, business_key=None, major=None, revision=None, idempotency_key=None, reuse="reject") -> str` | 发起（定义快照；幂等三策略 reject/return_existing/allow_duplicate，撞 key 按 reuse 定行为） |
| `start_process_result(code, *, …同 start_process…) -> InstanceResult{instance_id, state, result}` / `instance_result(instance_id)` | **同步调用 + 流程响应契约**（2026-12-30）：发起并返回状态与结果信封 `FlowResult{outcome, code, message, data}`。**不等待不开线程**——启动命令同步跑到静止：纯自动流程当次即 `completed` 带 `result`；含人工任务/等待则 `running` 且 `result=None`（调用方按 instance_id 轮询）。对任何流程都照常发起（定义侧「调用方式」声明与其 `sync` 参数已随同步异步收口批删除）。信封：定义顶层 `response.mappings`（字段→CEL，结束时刻按实例上下文求值，`node()`/`prev_task` 可用）+ 结束节点 `outcome`（业务成败；实例状态恒 completed）/`response_code`/`response_message`；completed 实例恒有 result，`process_completed` 事件载荷带 `result` |
| `pause_process(instance_id, actor, reason="")` / `resume_process(...)` | 暂停（timer 冻结）/恢复 |
| `terminate_process(instance_id, actor, reason="")` / `cancel_process(...)` | 终止 / 取消（撤销未完令牌与待办，终态事件区分） |
| `get_instance(instance_id) -> InstanceInfo` | 实例概要 |
| `list_incidents(instance_id=None)` | Incident 列表（open/resolved） |
| `resolve_incident(incident_id, action="resume"\|"cancel"\|"retry"\|"skip"\|"fail", actor="admin")` | 修复挂起实例（恢复/取消/重派 dead-letter Job/跳过节点推进/判失败）。两个边界：`skip` 会取消故障节点前驱或同节点上仍在办的待办（事件 `by=incident:skip`，等于越权放行后继），慎用；首节点失败产生的孤儿故障单（实例未落库）只有 `resume`/`retry` 能关 |
| `move_token(token_id, target_activity, actor="admin") -> str` | 管理员令牌直移 |
| `update_variables(instance_id, updates, *, actor, reason="") -> dict` | 外部受控改值（PATCH 合并；白名单=声明∪input schema∪既有键、保留键拒、类型对位、≤256KB、终态拒；发 variables_updated） |
| `variables_of(instance_id) -> dict` | 变量值全集（只读，含运行期键） |
| `variable_history(instance_id, *, name=None, limit=50, offset=0)` | 变量血缘（改前/改后+写方归因，倒序；引擎与外部全写方留痕） |
| `simulate(code, *, spec=None, variables=None, start_user=None, controls=None, major=None, revision=None) -> SimulationReport` | 整图模拟试跑（一等公民）：真跑定义——终态/令牌时间线/stub 清单/卡点/路由轨迹/办理记录；`spec=` 草稿直通（证据先于发布）；`controls=` 控制面四键（`decisions` 决策清单〔给即禁机器人〕/`stubs` 桩返回值/`waits` 等待假设/`clock` 虚拟时钟推钟，`parse_controls` 校验）；`start_user` 发起人（缺省 simulator）；隔离语义（事件不投 outbox、不建真实 Job、失败不产故障单）。**故障注入（2026-12-30）**：`stubs` 里 `{节点: {"$error": {"code", "message"}}}`＝该节点出错（service_task＝动作抛错；call_activity＝子流程启动失败、不建子实例），与真实出错同路——节点声明了 `on_error` 按处置分支走，报告 `errors_handled` 列出被接住的出错；没声明则抛 `SimulationFaultError`（422）|
| `list_instances(*, definition_code=None, major=None, revision=None, state=None, include_simulated=False)` | 实例清单（可按定义版本过滤——「多少在跑实例钉旧版」查询） |

**变量写入口共用闸**：`start_process` 的 variables、`complete` / `reject` 携带的 variables、等待节点回调载荷（缺省全量合并或按 `output_mappings`）、`update_variables` 的 updates——全部先拒收**保留标识符**（`initiator` / `task` / `instance` / `now` / `prev_task` 等十三个，清单单源 `expr.catalog.reserved_identifiers`），报 `InputContractError`（业务失败，不产生故障单）；有 input 契约时再校验合并后全集。同名变量会遮蔽引擎注入值（实测可伪造会签计数、改写发起人取人），故无论有无契约一律拦；映射目标名（子流程输入/输出映射、等待节点输出映射、消息启动输入映射）用了保留词则是设计期 ERROR `mapping.reserved_name`。

**发起口与修改口的闸门不对称（已知语义）**：`update_variables` 有白名单（声明∪input schema∪既有键）、类型对位与 ≤256KB 上限，`start_process` 只过 input 契约——未声明的额外变量与超大值会原样落库（input schema 默认不禁多余属性）。要严就在 schema 写 `additionalProperties: false` 或由宿主在发起前校验。

## TaskService（任务，`engine.task`）

| 方法 | 说明 |
|---|---|
| `list_tasks(*, instance_id=None, assignee=None, candidate=None, state="ready", include_simulated=False, limit=None, flow_code=None, priority=None, due_before=None)` | 待办查询（按 created_at,id 稳定排序，`limit` 可选封顶）；`candidate`=与我相关的候选（**默认含已被他人认领的任务**——「仍在池内」须组合 `assignee=""`；组按目录展开）；非空 `assignee` 裸 id 与 `user:<id>` 互认（`assignee=""` 精确匹配未认领）；`instance_id` 定向查询不隔离模拟，`include_simulated` 显式放开；**三过滤维（2026-12-28 扩参，spec §12）**：`flow_code`＝流程定义编码（经实例行）、`priority`＝优先级精确值 0–100（节点用 `priority` 字段声明，缺省 50）、`due_before`＝首条时限到期不晚于该 ISO 8601 时刻（naive UTC） |
| `get_task(task_id)` | 单任务 |
| `complete(task_id, actor, *, comment, variables, idempotency_key)` | 同意提交（幂等） |
| `reject(task_id, actor, *, comment, target=None, variables=None)` | 驳回回退（显式目标 > reject_target > 来源节点；`variables` 与 complete 同源校验，驳回理由可原子回写） |
| `claim(task_id, user)` / `unclaim(task_id, user)` | 候选任务认领/取消认领；注意 `unclaim` 当前按原字符串核对认领人（`claim` 用 `user:u1` 认领后传 `u1` 会拒绝），须保持入参写法一致、建议统一裸 id（`person_key` 归一已列 backlog，见 spec §5.4） |
| `transfer(task_id, to_user, actor, comment="")` | 转办 |
| `assist(task_id, users, actor)` / `complete_assist(task_id, actor)` | 协办（不推进流程） |
| `list_cc_tasks(*, recipient=None, instance_id=None)` / `mark_cc_read(cc_id, user)` | 传阅 |
| `add_countersigner(task_id, users, actor)` | 加签（item_count 联动） |
| `consult(task_id, users, actor)` / `complete_consult(task_id, actor, opinion)` | 咨询（A8）：先收意见、原办理人拍板——意见任务不占票，未收齐前主任务全动作被拦；`opinion` 为意见正文（第三参，非 comment） |
| `withdraw(task_id, actor)` | 撤回本人已办 `approval + agree`（一票一撤且仅当前有效轮可撤——已被驳回重报/循环后续轮次取代的旧票拒撤；追加 `withdrawn` 历史行不改原票；取消源/下游并按重跑语义重建；钩子失败不回滚撤回） |
| `activate_node(instance_id, activity_code, actor, participants=None)` / `cancel_node(...)` | 管理员激活/取消节点 |
| `finish_instance(instance_id, actor)` / `remove_instance(instance_id, actor)` | 强制完成（终态守卫；令牌补发 node_exited；在办子实例连带置 cancelled；process_completed+process_finished_by_admin 两级事件）/ 删除实例（运行时数据按全树删；事件只删**已送达**行，未投递保留待消费） |
| `anticipate(task_id, outcome="agree") -> AnticipateResult` | 只读预判「照此提交后节点是否出、实例是否完」（不落库；主流引擎无等价 API；返回模型 `node_exit`/`instance_complete`） |

`complete/reject` 返回 `TaskCompleteResult{task_id, outcome, instance_state, next_tasks}`（行动提示式）。

## HistoryService（只读查询，`engine.history`）

| 方法 | 说明 |
|---|---|
| `events(instance_id=None, limit=200, offset=0)` | 事件 outbox（`ORDER BY (occurred_at, id)`＝事件全序；id 为可排序串——同命令内按发射顺序；offset 分页；`limit=None` 取全量） |
| `task_history(instance_id=None, assignee=None, limit=200)` | 已办（append-only；按人/全局最近优先，指定实例时按时间线升序；`limit=None` 取全量；非空 `assignee` 裸 id 与 `user:<id>` 互认） |
| `paged_tasks(*, assignee, instance_id, offset, limit) -> Page` | 已办分页 |
| `instances(*, state=None, definition_code=None, major=None, revision=None, limit=100, offset=0) -> list[InstanceInfo]` | 实例列表（默认隔离模拟实例；`limit=None` 取全量）。`runtime.list_instances` 为兼容别名——单源实现已并入本方法（2026-12-28 双 API 合并） |
| `tokens(instance_id)` | 令牌轨迹 |
| `route_decisions(instance_id)` | 路由决策审计（F3）：逐条件边 result、selected 激活连线、求值快照 |
| `trace_instance(instance_id, *, limit=None) -> list[TraceEntry]` | 令牌+已办+事件合并时间线（审批轨迹页）；`limit`＝每类来源取数上限，缺省全量（修前 200 硬顶静默截断） |
| `archive_instance(instance_id) -> dict` | 完结实例归档导出（JSON） |

## Messages（等待与唤醒，`engine.messages`）

| 方法 | 说明 |
|---|---|
| `publish_message(name, correlation_key="", payload=None, *, message_id=None, ttl_seconds=...) -> bool` | 发布消息：命中 open 订阅立即关联（True）；否则入缓冲（False）；message_id 幂等防重。等待节点（wait kind）命中即推进（按节点 output_mappings 写载荷，缺省全量合并）；暂停实例的订阅不消费。`start_on_message` 的声明表达式求值失败（典型＝载荷缺键）按 **publish 技术故障**抛错——外部发布方应先校验载荷 |
| `correlate_message(name, correlation_key="", payload=None, *, message_id=None, instance_id=None) -> dict \| None` | **同步关联（不缓冲，spec §7.2）**：命中回传签收凭证 `{matched, duplicate, instance_id, node_id, message_name, business_key, definition_code}` 并推进；无人在等返回 None（消息不留存）；重复 message_id 幂等回放首次结果（duplicate=True）。`instance_id` 实例定向＝signal 面只消费本实例订阅（防串单；定向时不做启动匹配） |
| `list_messages(*, name=None, correlation_key=None, kind=None, state=None, offset=0, limit=50)` | 消息检索（spec §12 messages/search 数据源；未消费缓冲∪已消费订阅两源合并，时间倒序） |
| `subscribe(instance_id, token_id, node_id, name, correlation_key="") -> bool` | 登记订阅；命中缓冲未过期消息立即关联（先到竞态） |
| `signal(name) -> int` | 广播信号（唤醒全部同名订阅） |
| `waiting(name=None, correlation_key=None) -> list[dict]` | 等待实例反查（open 订阅）：实例/节点/消息名/关联键/流程/业务键/等待起时——运维面；CLI `procedo message waiting` |
| `close_subscriptions(instance_id, *, node_id=None) -> int` | 关闭订阅（节点离开等待态） |

等待节点（`kind="wait"`，spec §7.2）：`message`（{name, correlation_key?}，进入时求值快照）/ `output_mappings`（载荷→变量，缺省全量合并）/ `timeout`（{after_minutes}）三模式合一；结果词汇 `wait.result`（matched|elapsed）仅出边条件；到时发 `timer_fired`；周期触发不做（调度域）。

## Jobs（超时与外部执行）

`engine.jobs.tick(*, limit=None)` 推进到期 Job（测试/外部定时器）：到期序＝`(run_at, id)`（并列时刻次序确定），`limit=N` 封顶单轮执行数——积压时（如实例解冻后一批定时同时到期）余量留给下一轮，须为正整数；`start(interval_seconds)/stop()` APScheduler 后台轮询；`requeue(job_id)` 人工重派 dead-letter Job。
超时配置在节点上（v2.2 列表形态，同一节点最多 8 条）：`deadlines=[TaskDeadline(after_minutes=60, action="notify"|"reassign"|"escalate"|"auto_approve"|"auto_reject", reassign_to=..., escalate_to=...)]`。`reassign_to` 与 `escalate_to` 都是 **CEL 表达式**（fire 时求值，可用 `task.assignee`），且**都必填**——引擎不含「上级」概念（spec §5.5），科层组织写法 `escalate_to="manager_of(task.assignee)"`；escalate 额外记 `task_escalated` 事件。缺目标＝设计期 ERROR（不再拖到触发时出故障单）。

Worker 面（service_task mode=worker，`engine.worker_jobs`）：

| 方法 | 说明 |
|---|---|
| `create_worker_job(*, job_type, instance_id, payload=None, max_retries=3) -> str` | 引擎侧落外部执行 Job |
| `activate_jobs(job_types, *, worker_id, max=10, visibility_timeout_seconds=300) -> list[JobClaim]` | 批量领活（租约制：领到即租住，到期未交货可被重领） |
| `complete_job(job_id, *, worker_id, output)` / `fail_job(job_id, *, worker_id, error, retries=None, backoff_seconds=None)` | 交货 / 失败（易主交货抛 JobStateError；重试次数由 worker 自报，None＝按 Job 上限推算） |
| `list_jobs(*, state=None, job_type=None, instance_id=None, offset=0, limit=50)` | Job 查询（REST /v2/jobs/search 数据源） |

## 扩展点

- **自定义节点**：`FlowNode` 子类（Spec）+ `NodeBehavior` 子类（声明 `spec_cls = MySpec` 与 `spec: MySpec` 类级注解，基类 `__init__` 与 `NodeRegistry.register` 双重校验配对）+ `config.node_registry.register(kind, spec, behavior)`。行为实例无状态（引擎按节点临时构造，跨节点/跨实例不得读写实例字段），上下文与受控原语统一在 `NodeContext` 基类契约上（`ctx.session`/`ctx.instance`/`ctx.kernel`/`ctx.token`/`ctx.variables` 只读引用/`ctx.create_task`/`ctx.complete_instance`/`ctx.complete_and_route`），无需在行为内 `assert isinstance` 收窄。行为契约标志（基类均带 `: bool` 注解）：`owns_pending_tasks`（名下有待办）/`performs_external_work`（模拟恒 stub；若未覆写 `on_withdraw`，注册时发一次 WARNING）/`advances_on_message`（消息命中即推进）。完成与路由：`ctx.complete_and_route(...)`（唯一完成序列 `complete_token_and_route`）+ `ctx.routing_extra` 传参；自定义路由条件装配统一走 `engine.routing.route_outgoing`（公开面尚未导出内部函数时可经 `get_outgoing` 覆写，基类默认已委托它）。撤回相关扩展点：`on_withdraw(ctx, reason)`（`WithdrawReason.SOURCE_WITHDRAWN`/`UPSTREAM_WITHDRAWN`，best-effort、失败不阻断撤回）与 `plan_withdraw_rebuild(ctx, actor=...)`——只声明纯数据 `WithdrawRebuildPlan(strategy=RebuildStrategy.DEFAULT, participants=())`（内置四策略 `default`/`serial_suffix`/`resubmit`/`parallel_inherit`），重建算法由 `EngineConfig.withdraw_strategies`（`WithdrawRebuildRegistry`）中的 `WithdrawRebuildStrategy` 承载，第三方注册自定义策略无需改引擎分支。`replay_safe` 已 **deprecated**（仅为属性兼容保留），不再用于拦截撤回。
- **声明式钩子**：节点 `hooks={"on_exit": {"handler": "name", "params": {...}}}` + `engine.register_handler("name", fn)`。
- **表达式函数（全位点 CEL 词汇）**：经 `ExpressionFunctions` 端口注册（必须带 FunctionSignature 签名，纯读闭包无 ctx）；一行挂官方词汇：`config.expression_functions = contrib.cel_vocabulary(org)`（manager_of/manager_chain/manager_at/users_with_role/users_in_org/has_role——六词汇；`manager_of` 为纯人语义：人→部门主管、`org:`→部门负责人，查无返回 None；`manager_chain(user, n)→users` / `manager_at(user, n)→one_user` 沿管理链逐级上溯，n>0 取到第 n 级、chain 的 n<0 直到顶层，防环，`manager_at` 链不够长返回 None，起点须是人）。取人/传阅/改派+升级/连线条件/子流程映射共用同一注册面。
- **判断面事实**：公式可用 `now`/`prev_task`/`node("code")`（引擎注入，词汇目录见 spec §4.3/C.4，权威在 `expr/catalog.py`）。
- **整数与小数直接混算**：`amount * 0.8`、`amount > 1000.5`、`amount / 2.0`（得小数）、`21 == 21.0`、数值 `in` 全数值列表——不必写 `double(amount)`。偏离 CEL 规范的便民规则（`expr/numeric_ops.py`，并入唯一求值入口），对 `evaluate_formula` / `evaluate_formula_value` 与全部表达式位同样生效。边界：整数相除仍是整数除法（`amount / 2`）；除零（含小数 `x / 0.0`）与小数取余报错＝技术故障；混型相等/大小/`in` 按精确数学值比较（>2^53 整数与 double 比较不失真），算术结果返回 double（>2^53 存在浮点舍入边界）。
- **事件消费**：消费 `wf_event_outbox`（CloudEvents 信封，按 id 幂等；`from procedo.api import OutboxConsumer, IdempotentSink, DomainEvent` 为官方帮手——至少一次分发 + 按 id 幂等去重 + 引擎自发事件全集枚举，2026-10-13 起在门面上）。口径：投递序＝`(occurred_at, id)` 事件全序；事件表默认即审计历史（`purge_delivered` 缺省不清理，显式传 `retention_days` 才删）；消费器无 SKIP LOCKED——多副本同跑会重复投递（契约内），跨进程去重由业务侧落库幂等兜底；`history_level=activity` 只记 process_/node_/incident_ 前缀事件。

## 传输面扩展（REST /v2 与 MCP，openface-plugin-design.md）

内核四服务之上的两个开放面（2026-12-31 批 2 改判：REST 与 MCP stdio 传输壳外移为示例工程 `examples/`，
不进 wheel；MCP 工具契约核与 HTTP 错误映射仍在 wheel `procedo/contrib/`，全经本公开门面）：

- **REST /v2**（参考示例 `examples/rest/`，需宿主自装 `fastapi` 与 `uvicorn`）：spec §12 对外集成面——七搜索面（offset 游标）
  ＋已办查询 `POST /v2/tasks/history/search`、实例详情 `GET /v2/instances/{id}`、任务动作
  全集（claim/unclaim/complete/reject/transfer/assist/complete_assist/consult/
  complete_consult/add_countersigner/withdraw；后四动作与已办/详情端点为 2026-10-24
  取人对打修复批补齐——对打实证 REST 缺 consult、已办查询恒空死档）、变量三端点、
  anticipate、messages、jobs（长轮询 activate）。待办面 state 词表 `ready|null`。
  【2026-12-28 运维面收尾】`POST /v2/definitions/validate`（只校验不发布：设计时 +
  部署期 L3/L4 一次看全，与 deploy 同入参同严格度）；deploy 响应新增 `warnings`
  （ERROR 照旧 422 拦）；`POST /v2/incidents/{id}/resolve`（五动作处置故障单，
  此前只有 MCP 能走）。【2026-12-28 契约面批】`claim/unclaim` 认领人优先级与全站
  一致：`body.actor` > `X-Procedo-Actor` 头 > `body.user`（历史写法兼容；全缺 422
  指路）；messages search 分页由路由层按 offset 切片（修前第二页恒第一页）；全部
  搜索 filter 与消息/任务动作入参做形状守卫（坏输入 422，不再裸 500 或静默降级）；
  reject 支持 `variables`；孤儿故障单 `skip` 返回 409 并指路 resume/retry。
  独立进程（源码/sdist 根目录）`uvicorn examples.rest.app:app` 或 `register_rest_routes(app, engine)`
  【2026-12-30 同步调用批】`POST /v2/instances` 缺省形状不变（`{instance_id}`）；
  `body.sync=true` 请求同步：命令内跑完 200 返回 `InstanceResult`，仍在跑 202
  （`result: null`）——对任何流程都照常发起；
  `GET /v2/instances/{id}/result` 结果查询（不存在 404）。
  挂载。快照守卫 `examples/rest/tests/test_rest_api_surface.py`（示例侧测试）。
- **MCP**（工具契约在 `procedo/contrib/mcp` 留 wheel；stdio 壳在 `examples/mcp/server.py`）：spec §13 的 21 工具（validate_spec / dry_run /
  deploy / definition_drift / list_definitions / start_instance / query_instance /
  signal_instance / publish_message / update_instance_variables / list_my_tasks /
  claim_task / complete_task / reject_task / anticipate_task / pause_instance /
  resume_instance / cancel_instance / terminate_instance / list_incidents /
  resolve_incident）。stdio：`python -m examples.mcp.server`（源码/sdist 根目录运行，需装
  `mcp>=1.10.1,<2`）。工具目录快照守卫 `tests/test_mcp_tool_surface.py`。【2026-12-30 同步调用批】`start_instance` 增入参
  `sync`（true＝同步调用，返回 `{instance_id, state, result}`）；`query_instance`
  返回增 `result`（结果信封，未完成为 null）——工具数冻结 21 不变。错误通道：业务/参数错误一律
  `CallToolResult(isError=True)`＋统一 `{"error":{code,message,details}}` JSON 体；
  写工具 `actor` 必填（裸 id，无缺省）；三个查询工具带 limit/offset 分页
  （返回 `{items,total,offset,limit}`）。【2026-12-28 契约面批】`validate_spec` 与
  deploy 同口径（设计时 + 部署期 L3/L4），deploy 响应附 `warnings`；`reject_task`
  支持 `variables`；`resolve_incident` 直调也校验动作词表。【修复后复查】全部
  入参字段接形状守卫（`contrib/mcp/_args.py`）：文本/ID 传对象、对象字段传数组、
  整数传字符串/小数一律 `McpToolError`（isError=True）；非业务异常也走同一通道
  （`InternalError`，内部细节只进服务端日志）。REST 面同口径：四个路由文件的
  请求体字段全部进表驱动矩阵（`tests/test_rest_input_guard_matrix.py`），坏形状
  一律 422——数字字段只收整数/数值（字符串与小数不再静默收下），文本字段不再
  `str()` 强转（`to_user`/`comment`/`reason`/`actor` 等传对象即 422）。

两个传输面共享同一服务层（`procedo.api`），按协议与进程模型分居两个子包、**不合并**：
REST 是 HTTP/ASGI（宿主可挂载），MCP 是 stdio JSON-RPC（独立进程）；合并会让 REST
进程背上 MCP SDK 依赖、MCP 进程背上 FastAPI，且两者的对外契约快照互不相干。
MCP 冻结在 21 工具不再扩——2026-12-28 用户拍板：与 REST 三面同构优先，补
`cancel_instance`/`terminate_instance`（此前 MCP 只有暂停/恢复，AI 起的实例走错只能
换通道收尾）；其余不扩，AI 集成者走 Python 门面，MCP 只服务运行时操作者。

门面契约版本 `procedo.api.API_VERSION`（当前 "3.0"，整数元组比较）：增符号=minor
（同步快照）、删/改名=major；扩展包以 `REQUIRES_PROCEDO_API` 声明兼容的门面版本——
**主版本必须与门面相同**（升 major 后仓内插件声明逐一升级）、次版本不得更高，守卫
`tests/test_plugin_compat.py`（口径单源 `tests/version_tuple.py::api_version_satisfies`）。
排练三符号与 ScenarioStore 于 2026-10-16 加入、2026-10-18 移除，同处预发布
窗口从未对外发布，该删除不升 major。

## 错误族与返回模型（2026-10-21 扩面）

门面现导出会从公开方法逃逸的错误族——宿主 `from procedo.api import` 后即可
按类型编程分流，不必捕基类再解析消息文本：

| 类 | 含义 | 处置建议 |
| --- | --- | --- |
| `EngineExecutionError` | 技术故障（已挂起+故障单） | 告警/等修复，勿盲目重试 |
| `NodeError` | 带码的节点技术故障——**宿主 handler 抛它**（`NodeError(code, message)`）；未被节点 `on_error` 接住时与 `EngineExecutionError` 同管线 | 抛它给出错连线按 `error.code` 分流；接住后不产生故障单 |
| `SimulationFaultError` | 模拟在启动阶段撞上未处置的节点故障（桩 `$error` 注入打到没声明 `on_error` 的节点）；422 | 改图纸（给出错处理）或改注入 |
| `LockConflictError` | 乐观锁冲突 | **可重试**（唯一重试信号） |
| `InputContractError` | input 契约违规 | 调用方修正输入 |
| `NoParticipantError` / `ParticipantLimitError` / `ParticipantCountMismatchError` | 取人失败/护栏触发 | 定义或目录问题 |
| `OrgConfigError` | 组织目录配置错 | 装配问题 |
| `InstanceStateError` | 实例/故障单当前状态不允许该操作（REST 409） | 先看状态：孤儿故障单 skip、paused/终态实例 resume/cancel 等 |
| `DefinitionConflictError` | 并发部署撞唯一索引 | 重试（同内容命中幂等 verdict） |

公开方法返回模型（`VersionVerdict`/`Page`/`TraceEntry`/`TokenInfo`/
`RouteDecisionInfo`/`AnticipateResult`/`VariableChangeInfo`）同在门面——
宿主标注返回类型不再需要深路径 import。目录协议 `CoreOrgDirectory`
（内核四方法）与 `RichOrgDirectory`（丰富面，`OrgDirectoryLike 别名`）分层：
实现四方法即可挂 `EngineConfig.org`（类型与运行时双通过）。
