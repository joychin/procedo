# 10 扩展内核

内置的九种节点覆盖不了所有需求时，有三层扩展，由轻到重：

1. **注册 handler**：service_task 的动作由你提供（最常用）；
2. **声明式钩子**：节点生命周期上挂小段逻辑（写变量、发通知）；
3. **自定义节点类型**：加一种全新的 kind（引擎核心一行不改）。

再加一节讲组织目录的 DB 形态。

## 注册 handler（service_task 的动作）

service_task 节点只声明「调哪个动作」，动作本体由宿主注册——引擎与业务代码
完全解耦：

```python
def make_payment(ctx, params):
    ctx.variables["paid"] = True          # 写流程变量
    ctx.emit("payment_executed", {...})   # 发自定义事件（名字不受枚举约束）

engine.register_handler("make_payment", make_payment)
```

图纸里 `"action": "make_payment"`、`"params": {...}` 即引用它。`params` 是
节点上声明的静态参数字典；`ctx` 是节点上下文（能读写变量、发事件、记日志——
但**不能改变路由**，路由只属于引擎+条件求值）。

注册与部署的先后随意：先部署后注册是合法顺序（部署期给 WARNING 提示没注册，
运行期还解析不到才出故障单）；handler 挂了换新的用
`register_handler(..., replace=True)`（第 7 章故障修复用过）。

> **handler 里可以调引擎公开 API，规则如下**（handler、声明式钩子同）：
> 命令内的引擎调用复用当前命令的会话与事务——`engine.history.*` /
> `engine.runtime.*` 的读接口读得到在途数据，目录写（`DirectoryStore`）
> 随外层命令一起提交或回滚。**嵌套的写调用是一个独立的原子单元**：它中途
> 失败只回滚这次调用（外层可以捕获异常后继续），它涉及的实例会挂起并记
> 故障单（与命令外直接调用失败同口径）；失败后回滚区间的事件不会发出。
> 不要另起线程/长阻塞调用引擎。SQLite 单写者：命令内做写操作（含目录写）
> 不要试图另开事务绕开外层——那会直接 `database is locked`。

## 预置调用器：`sql_execute` / `http_request`

`procedo.contrib.callers` 里有 `sql_execute` / `http_request` 两个**实现例子**（不是引擎
契约，按需拷改）。它们是普通 handler，经 `engine.register_handler` 注册后节点上写 `action` 即可：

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

- 参数里以 `$` 开头的字符串按变量名取实例变量（`"$order_id"`，支持嵌套在 dict/list 里递归替换；变量名找不到值时得 `None`）；
  SQL 的 `:name` 走驱动绑定，别拼字符串进 SQL。`write_to` 是**可选**的变量名：写了就把结果字典写进这个流程变量，
  **不写 `write_to` 结果就不会写进任何变量**（调用器不会自动合并返回字典）。
- `sql_execute` 结果形如 `{"rows": [...], "rowcount": n}`（列值归一成 JSON 能装的形态：时间 → ISO 字符串、`NUMERIC` →
  整数 / 小数、UUID / 字节 → 字符串；要精确金额避免浮点舍入，可在 SQL 里 `cast(... as text)`）；`http_request` 结果形如
  `{"status_code", "headers", "body"}`（`body` 优先按 JSON 解析、非 JSON 取文本）。`http_request` 缺省 `raise_for_status=True`：
  非 2xx 算失败——不跟随跳转，3xx 也算——交给 `on_error`；如确实要把 404 响应当正常结果处理，可在节点 `params` 里显式写
  `"raise_for_status": false`。`http_request` 支持的 `params` 键：`url`（必填）、`method`（默认 `GET`）、`headers`、`json`
  或 `body`（原始请求体字符串）、`timeout_seconds`（秒，浮点）、`raise_for_status`、`write_to`。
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

## 声明式钩子

不想写自定义节点、只想在节点进出时干点小事（打标、留痕、发通知），用钩子。
图纸里声明、按名引用已注册的 handler：

```json
{ "code": "a", "kind": "user_task", "assignee": "'u_a'",
  "hooks": { "on_exit": { "handler": "stamp_entry", "params": {"key": "a_done"} } } }
```

四个时机：

| 钩子 | 触发时机 | 典型用途 |
|---|---|---|
| `on_enter` | 进入节点时（先于行为写变量，后续条件可用） | 打进入标记 |
| `on_exit` | 节点办完、令牌落定前 | 留痕、汇总 |
| `on_cancel` | 节点被取消时（撤回 / 终止级联） | 清理 |
| `on_fail` | 节点失败时（故障单事务内） | 告警 |

实测（on_enter 钩子往变量里写 `entered=True`，发起后变量里就有）：

```python
engine.register_handler("stamp_entry",
                        lambda ctx, params: ctx.variables.update(entered=True))
# 图纸 start 节点声明 hooks.on_enter = {"handler": "stamp_entry"}
# start_process 之后：variables_of(iid) -> {'entered': True}
```

语义口径：钩子**观察与写变量，不改路由**；handler 未注册或执行抛错＝技术故障
（挂起+故障单），不会静默吞掉。例外是 `on_fail` 位点——它本身就在故障单事务内
执行，钩子异常只记日志（故障单已经在，不再叠加挂起）。

## 自定义节点类型

内置类型不够用（比如要一种「调 AI 模型预审」的节点），三步加一种——
**引擎核心一行不改**，这是内核最重要的扩展承诺（完整可跑例子见
`examples/ai_review_demo.py`）：

```python
from procedo.api import (
    FlowNode, InMemoryNodeContext, NodeBehavior, ProcessEngine,
)

# 第 1 步：Spec——声明这种节点的专有字段（自动获得校验与 JSON 序列化）
class RiskProbeSpec(FlowNode):
    kind: str = "risk_probe"
    threshold: float = 0.8

# 第 2 步：Behavior——声明这种节点的行为
class RiskProbeBehavior(NodeBehavior):
    def on_enter(self, ctx: InMemoryNodeContext) -> None:
        amount = float(ctx.variables.get("amount", 0))
        ctx.variables["risk_score"] = 0.9 if amount > 10_000 else 0.1
        ctx.emit("risk_probed", {"node": self.spec.code})

    def try_complete(self, ctx: InMemoryNodeContext) -> bool:
        return True     # 进来即算完（自动节点）

# 第 3 步：注册（引擎构造前后都行）
engine = ProcessEngine()
engine.config.node_registry.register("risk_probe", RiskProbeSpec, RiskProbeBehavior)
```

之后图纸里就能用 `kind: "risk_probe"`，专属字段（`threshold`）随节点声明：

```python
.node("probe", kind="risk_probe", name="风控探测", threshold=0.8)
.branch("route", "按风险分流")
.flow("route", "manual", condition="risk_score >= 0.8")
.flow("route", "end", default=True)
```

实测：金额 20000 的实例被路由到人工复核（`risk_score=0.9`），金额 100 的
直达终点——自定义节点的行为产出像内置节点一样参与条件路由。

`NodeBehavior` 的关键方法（全部可选，按需覆写；这里列常用面，全量见
`procedo/runtime/behavior.py`）：

- `on_enter(ctx)`：进入节点时执行（写变量、发事件）；
- `try_complete(ctx) -> bool`：节点算不算完——返回 False 就停在 `unfinished`
  （未完）等外部条件（人工任务等办理、等待节点等消息，都是这个机制）；
- `on_exit(ctx)` / `on_cancel(ctx)` / `on_fail(ctx, error)`：离开 / 取消 /
  失败时机；
- `on_withdraw(ctx, reason)`：上游或本节点发生人工撤回时的**撤销通知**钩子
  （源节点收到 `"source_withdrawn"`，受影响下游收到 `"upstream_withdrawn"`）。
  默认空实现；声明 `performs_external_work=True` 却未覆写它时，注册阶段会收到一次
  WARNING 提醒。模拟实例不会调用它。
- `plan_withdraw_rebuild(ctx, *, actor)`：只声明撤回后源节点重建的**纯数据计划**
  `WithdrawRebuildPlan(strategy=..., participants=...)`（具体重建算法由策略注册表
  `EngineConfig.withdraw_strategies` 中的策略对象执行，引擎不按策略名分支）：
  默认 `RebuildStrategy.DEFAULT` 沿用原令牌撤票减票 / 完结后并入或新建；
  串行会签声明 `RebuildStrategy.SERIAL_SUFFIX` 并按 `participants` 给后缀名单新建令牌换棒；
  发起人重报声明 `RebuildStrategy.RESUBMIT`；并行会签声明 `RebuildStrategy.PARALLEL_INHERIT`
  在原令牌经同意侧完结时继承原轮计数基数（应办数不变、同意数减一，只重开撤回人一席，
  绝对门槛出口因此仍然可达）。自定义行为若需新重建形态，实现同签名策略对象注册到
  `EngineConfig.withdraw_strategies` 并让 `plan_withdraw_rebuild` 返回对应策略名即可。
- `on_task_completed(ctx, task_id, outcome)`：本节点的任务办结时（串行会签
  推进下一棒用）；
- `get_outgoing(ctx)`：定制路由出口（branch 的 first_match 就这么实现）；
- 类属性契约：`spec_cls`（绑定的 Spec 类型，注册时校验配对）、
  `performs_external_work`（外部副作用，模拟恒桩）、
  `advances_on_message`（等消息推进）、`owns_pending_tasks`（生成待办）。

**实例与上下文契约**：行为实例**无状态**（引擎每次激活临时构造，不要往 `self` 存跨命令状态）；
`ctx` 上直接提供当前命令上下文（`ctx.session` / `ctx.instance` / `ctx.kernel` / `ctx.token`）以及变量字典
`ctx.variables`（**就是实例变量本身的可变字典**：写 `ctx.variables["x"] = 1` 或 `ctx.variables.update(...)` 即生效，
随命令事务一起提交或回滚；注意别写成 `ctx.variables = {...}` 整体重绑定），以及受控原语 `ctx.create_task(...)`、`ctx.complete_and_route(...)`
——无需在自定义行为里写 `assert isinstance(ctx, RuntimeNodeContext)`。

**铁律**：生命周期钩子（on_enter / on_exit / on_cancel / on_fail）只能观察与
写变量，不得改变路由——路由决策属于引擎 + 条件求值 + `get_outgoing` 覆写点。
`on_withdraw` 同样不得改变路由或阻断撤回（每次调用都在独立保存点里运行，抛错后
该钩子的库内写入与未提交事件缓冲一并回滚，但撤回本体照常提交，并追加一条
`node_withdrawal_failed` 事件）。

**非直线路径警示（撤回与外部补偿）**：`on_withdraw` 是**尽力通知**，不是分布式事务的
两阶段回滚。钩子内直连外部系统的调用可能已经发出，而保存点只能回滚数据库内改动；
因此官方推荐优先用 outbox 消费者订阅 `node_withdrawn` / `node_withdrawal_failed` 等事件做
异步幂等补偿，开发者在 `on_withdraw` 内直连外部系统则自担 best-effort 语义。下游节点在
重走时可能再次执行 `on_enter` 与外部副作用——自定义行为实现时务必让副作用幂等、可重入。
引擎核心不存在「按节点类型 if/else」的分支，节点语义全部经注册表进行为，
这就是自定义类型能做到「不改核心」的原因。

## 组织目录的两种形态

第 5 章用了 YAML 静态目录（`StaticOrgDirectory`），适合演示与固定组织。
两种替代：

**DB 版目录**（参考实现 `DirectoryStore`，在 `examples/org_directory/`，拷入宿主工程后导入，不进 wheel）——目录数据落在指定数据库里，可编程增改：

```python
from examples.org_directory import DirectoryStore
from procedo.api import ProcessEngine
from procedo.contrib import cel_vocabulary   # 不在 procedo.api 里，注意从这里导入

engine = ProcessEngine()
store = DirectoryStore(engine.session_factory)   # 自动创建 6 张 org_* 表，与引擎共用会话工厂
store.create_user("u_fin", name="财务")
store.create_role("finance", name="财务")
store.assign_role("u_fin", "finance")
engine.config.org = store                        # 目录引用（认人、委托、兜底管理员读它）
engine.config.expression_functions = cel_vocabulary(store)   # 公式词汇——这两行必须一起配！
# 实测只改上面 config.org 一行、不配 expression_functions 时，公式里写 manager_of(...) 会报
# 「undeclared reference to 'manager_of'」。两行都配好后：候选池可按角色判归属
#（如 candidate_groups=["'role:finance'"]），公式也能用 manager_of、users_with_role 等词汇。
# snapshot 返回 {"department": ...}（该用户未设部门时返回 {}）。
# 更推荐的做法是在构造时一次传全：ProcessEngine(EngineConfig(db_url=..., org=store,
# expression_functions=cel_vocabulary(store)))（完整代码见 examples/org_directory/README.md）。
```

> `store` 的方法命名提醒：建人 `create_user(user_id, name=..., org_unit_code=...)`、建部门 `create_org_unit(...)`、
> 设部门负责人 `set_org_unit_manager(...)`、建角色 `create_role(code, name=...)`（第一个位置参数是角色编码）、
> 授角色 `assign_role(user_id, role_code)`；宿主脱离引擎直接调 `DirectoryStore` 写接口时用的时钟是真实墙钟（不影响引擎内部路径）。

**自实现协议**（`CoreOrgDirectory`——2026-10-21 拆分后 EngineConfig.org 的
类型即此窄协议；`OrgDirectoryLike` 保留为丰富面 `RichOrgDirectory` 的别名）——
生产环境对接自己的组织系统 / HR 数据，
挂 `EngineConfig.org` 即可。**引擎内核直接调用 Core 协议的 4 个成员**（3 个方法 + 1 个属性）：`is_member(user, group)` 方法（候选组归属
判定）、`snapshot(user_id)` 方法（办理人身份快照）、`delegation_of(user_id, when=None)` 方法（取人期委托替换）、
`admins` 属性（无人兜底的管理员名单，`store.admins` 直接取值，**不是方法**）；`manager_of` / `users_with_role` 等由第 5 章的
组织词汇函数（`cel_vocabulary`）消费。丰富面（`RichOrgDirectory` / `OrgDirectoryLike`，再加 8 个方法，共 11 方法 + `admins` 属性 = 12 成员）按需实现——
内核最低这 4 个成员缺一个，对应路径触发时会直接报错，不会静默跳过。

目录不配置时：候选组任务认不了（提示配目录）、`to_admins` 兜底没人接、
组织词汇调不了——引擎照常跑，只是「按组织找人」的能力缺数据源。

## 前端 designer 的扩展端口

前端有两条与引擎侧不同层的扩展路径，别混：

- **加一种节点类型**：走引擎侧 `NodeRegistry` 注册新 kind + Spec JSON Schema
  （见上文「自定义节点类型」）——设计器的调色板、右侧属性表单（SchemaForm）
  与校验**自动跟上**，前端零代码。
- **给现有节点加业务配置面板 / 换字段控件**：走设计器的实例级
  `extensions`（`propertySections`：React 组件面板，写节点 `properties.<命名空间>`
  或经闭包写宿主外部策略接口）与 `fieldOverrides`（接管内置字段控件，键为字段点路径：
  顶层如 `process_code` / `reject_target`、嵌套如 `timeout.action`、数组项如 `deadlines[].rule`）。
  实例级自定义校验在 `adapter.validate` 包装里追加返回 `ValidateIssue[]`（`level: 'error'` 会拦截发布确认）。
  接口、数据双轨（版本快照 vs 外部策略）与官方「数据权限」示例见 `designer/README.md`「实例级扩展点」与手册 13。
- **整页嵌入形态**：React 宿主从本地包引 `<FlowEditor />` / `<DefinitionManagerShell />` / `<AgentCollabPanel />`；
  免构建页面用 `mountProcedoDesigner` / `mountDefinitionManager` / `mountAgentCollabPanel`（见 `designer/README.md`「三种典型接入场景」）。

## 本章小结

- 三层扩展：register_handler（动作）→ 声明式钩子（生命周期小逻辑）→
  自定义节点类型（全新 kind，不改核心）。
- 行为与钩子的共同铁律：观察与写变量可以，改路由不行。
- 组织目录三形态：YAML 静态 / DB 版 DirectoryStore / 自实现四方法协议。

下一章讲部署：三种库形态、迁移、并发模型，以及 CLI / REST / MCP 三面概览。
