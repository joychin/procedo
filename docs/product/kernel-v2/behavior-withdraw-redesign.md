# 节点行为契约与撤回语义重构设计（v3）

> **阅读说明（2027-01-02 对照代码补注）**：本稿（重跑语义 + 已办只追加 `withdrawn` 操作行不改原行 +
> 下游撤回失败不阻断主撤回 + 策略注册表）已实施，核心语义与现行代码一致，查操作步骤与限制请看
> `docs/manual/06-tasks.md`「撤回」一节。代码路径方面，撤回重建相关实现现位于 `procedo/engine/withdraw/`
> 等子包内（不再是扁平单文件），公开面版本现为 `API_VERSION="3.0"`（107 个符号）。

* 状态：**已实施（2026-12-30）**；代码与本文一致，实施修订见 §4.2、§5.1、§10。
* 日期：2026-12-30。
* 代码基线：`9c2221a`。
* 范围：`NodeBehavior` 契约重排、撤回语义、追加留痕、串行会签撤回、等待节点重跑防重。
* 前置阅读：`docs/product/kernel-v2/spec.md`、仓库根 `AGENTS.md`、`docs/manual/06-tasks.md`、`docs/manual/08-async.md`、`docs/manual/10-extend.md`。
* 版本说明：v3 取代 v2 及此前对话内方案。v2 的「更新原表决行」「串行会签挂起」「等待节点选型未定」「撤回 reject / 系统节点直接撤回」等表述全部废止。

---

## 1. 已拍板决策

| # | 决策 | 定稿 |
|---|---|---|
| D1 | 撤回定义 | 撤回是**已办理的人收回自己的当次 agree，流程回到自己的节点**；未办理的人不能撤回，只能驳回。 |
| D2 | 下游语义 | 采用**重跑语义**：撤回人重新办理后，流程再次到达下游已完结节点时，节点正常重新激活、重新执行。 |
| D3 | 留痕 | **不改写原表决行**；在同一已办表追加独立 `withdrawn` 操作记录；有效表决查询排除已有撤回记录的票。 |
| D4 | 钩子失败 | 单个节点的 `on_withdraw` 失败**不阻断、不回滚**整笔撤回；其他节点及源节点照常处理，失败写详细日志和独立事件。 |
| D5 | 外部补偿 | 官方推荐 outbox 消费者异步补偿；不禁止在 `on_withdraw` 内直连外部系统，但直连只有 best-effort 一致性。 |
| D6 | 串行会签 | 与单人节点一样允许撤回；撤回人重新成为当前办理人，后续参与者按顺序重新办理，上游已办者不重来。 |
| D7 | 等待节点防重 | 采用**按等待轮次限定防重域**：同一轮等待重复回调只消费一次；撤回开启新轮次后，旧轮次定格不再拦截新订阅。 |
| D8 | 入口范围 | 仅支持本人已办 `approval + agree`。不设计撤回 reject，不为 `service_task` / `call_activity` 等系统节点提供直接撤回入口。 |

公开契约必须同时写明：**撤回是非直线路径，引擎不保证外部副作用只发生一次。**

---

## 2. 背景与决定性现状

### 2.1 行为契约与撤回动作脱节

`procedo/runtime/behavior.py` 已有推进、观察、取消和路由钩子，但撤回仍硬编码在 `procedo/engine/task_rework.py`，并在 `:164-173` 出现 `UserTaskSpec` 与串行会签分支。这与仓库「节点语义只经 NodeRegistry → NodeBehavior」的约束冲突。

### 2.2 当前闸门同时掩盖三类问题

`procedo/engine/withdraw_support.py::assert_downstream_idle` 目前因下游进展拒绝撤回，实际同时承担：

1. 避免下游外部副作用重跑；
2. 避免等待节点重跑后收不到消息；
3. 掩盖已撤回表决仍被路由、驳回复活和 auto_pass 消费的问题。

因此本设计不是单独删除闸门，而是把三项责任分别交给：**开发者补偿、等待轮次防重、追加留痕与有效表决查询**。它们必须与删闸门同一发布单元上线。

### 2.3 原表决行必须保持只追加

`procedo/persistence/orm.py:153-179` 明确 `TaskHistoryRow` append-only。当前撤回不修改原 agree，导致 `procedo/tasks/vote.py::vote_criteria` 仍把它当作有效票，消费点包括：

* `procedo/tasks/facts.py` 的 `prev_task` / `node()`；
* `procedo/tasks/reject_flow.py` 的驳回复活名单；
* `procedo/participants/roster.py` 的 auto_pass 参与判定。

v2 的「把原行 UPDATE 为 withdrawn」违反表契约，v3 改为追加操作行。

### 2.4 重跑不是新增行为

`tests/semantics/test_withdraw_replay_guard.py::test_cc_downstream_withdraw_redo_notifies_again` 已实证：撤回后重做，下游 cc_task 会再次激活并产生第二条传阅。`procedo/engine/join_gate.py` 也只让活跃未完令牌参与本轮汇聚判断，已落定旧令牌不阻塞重跑。

### 2.5 等待节点旧定格确实永久参与防重

本轮已完整核实订阅生命周期：

* `message_service.py:50-68`：publish 按 `message_id` 检查「未消费缓冲 ∪ 所有订阅定格」；
* `message_service.py:254-255`：命中后订阅变为 `matched` 并写入 `message_id`；
* `tasks/wait.py:136-150`：节点离开只删除 `open` 订阅，**不删除 `matched` 行**；
* `message_query.py:82-86`：同步 correlate 也会用任意已定格行回放首次回执。

所以撤回重跑后，旧 `matched` 行仍在，可能吞掉新轮次需要的同一 `message_id`。该问题已由代码证据闭合，不再是 unknown。

---

## 3. 目标与非目标

### 3.1 目标

1. 将撤销通知与撤回重建策略下沉到节点行为契约，引擎核心不再判断具体 kind。
2. 撤回不再因下游是否完成而被业务性拦截。
3. 撤回、重新办理、再次撤回均可按时间顺序审计；已撤回的票不再驱动路由和名单。
4. 串行会签撤回后从撤回人继续，不跳过后续人，也不要求上游人重办。
5. 等待节点重跑后仍能接收回调，同时保持同一轮内的幂等。
6. 钩子失败、并发、崩溃、模拟实例和子实例都有明确边界。

### 3.2 非目标

* 不做 BPMN 补偿子图或自动业务回滚；引擎只可靠留痕、发信号、重建流程状态。
* 不支持撤回 reject，不提供系统节点直接撤回入口。
* 不在定义 JSON 增加 `hooks.on_withdraw`；`NodeHooks extra="forbid"` 保持不变。
* 不给 `CallActivityBehavior` 增加 `performs_external_work=True`，避免模拟试跑把子流程当 stub。
* 不在本批提供撤回钩子的管理面自动重试；失败事件是后续管理面的数据源。
* 不回滚流程变量到历史快照。

---

## 4. 行为超类契约

### 4.1 四个层面

| 层 | 契约 | 责任 |
|---|---|---|
| 推进面 | `on_enter` / `try_complete` / `on_exit` | 产出工作、完成判定、正常收尾。 |
| 撤销面 | `on_withdraw` / `on_cancel` / `plan_withdraw_rebuild` | 接收撤回事实、清理在途工作、声明源节点如何重建。 |
| 观察面 | `on_task_completed` / `on_fail` | 观察任务结果与故障。 |
| 路由面 | `get_outgoing` | 选择出边；撤回钩子不得直接改路由。 |

硬约束不变：行为钩子可以观察、写变量、执行自己的外部动作；**令牌取消、任务重建、票数、子实例级联和路由由引擎统一执行**。

### 4.2 撤回通知钩子

```python
def on_withdraw(self, ctx: NodeContext, reason: str) -> None:
    """接收本节点受到撤回影响的信号；默认空实现。"""
```

* 实施修订：签名收敛为两参数 `(ctx, reason)`（位置参数，避免第三方覆写严格签名时 TypeError）。源节点收到 `reason="source_withdrawn"`，受影响下游收到 `reason="upstream_withdrawn"`；操作人、源节点、原任务 id 等关联事实从 `task_withdrawn` / `node_withdrawn` 事件 payload 与审计上下文获取，不在钩子里承诺 `effect` 形状。
* 事件层 `node_withdrawn.effect` 为 `source` / `cancelled` / `completed`，只描述当前事实，**不承诺该节点以后一定重跑**；事件与撤回内部状态同事务写入 outbox。
* `performs_external_work=True` 而未覆写 `on_withdraw`：注册成功但产生 WARNING，不做硬阻断。
* 模拟实例不调用该钩子，避免对从未发生的外部工作发补偿。
* 钩子内直连外部系统只按 best-effort 处理；可靠补偿推荐消费 outbox。

### 4.3 撤回重建策略（2026-12-30 策略注册表化定稿；取代原 mode/reject_flag/inherit_counts 描述）

`plan_withdraw_rebuild(self, ctx: NodeContext, *, actor: str) -> WithdrawRebuildPlan` 只声明纯数据计划
`WithdrawRebuildPlan(strategy: RebuildStrategy | str = RebuildStrategy.DEFAULT, participants: tuple[str, ...] = ())`
（`mode`/`reject_flag`/`inherit_counts` 三字段已退役）。具体重建算法由策略注册表
`EngineConfig.withdraw_strategies`（`WithdrawRebuildRegistry`）中的 `WithdrawRebuildStrategy`
实现承载（协议＝属性 `cancels_source: bool` + 方法 `rebuild(kernel, ctx, request: RebuildRequest) -> RebuildResult`）：

* `RebuildStrategy.DEFAULT`（`DefaultRebuildStrategy`）：原令牌未完减 `approve_count` 原地建撤回人待办（重绑时限 Job）；已完结优先并入既有非重报重建令牌，否则新建单席令牌；
* `RebuildStrategy.SERIAL_SUFFIX`（`SerialSuffixRebuildStrategy`）：`cancels_source=True`，`UserTaskBehavior` 对 `multi_instance.mode == "sequential"` 声明，附 `participants=tuple(suffix)` 后缀名单（取自 `serial_roster` 快照），取消源令牌后新建令牌按后缀从第一棒重办；
* `RebuildStrategy.RESUBMIT`（`ResubmitRebuildStrategy`）：`StartBehavior` 声明（取代原 `reject_flag=True`），重建发起人「修改后重新提交」任务并保留原令牌 `source_activity_code` 供再次驳回；若重建后节点立即完结未留待办，抛领域拒绝 `TaskNotAvailableError` 整笔回滚；
* `RebuildStrategy.PARALLEL_INHERIT`（`ParallelInheritRebuildStrategy`）：`UserTaskBehavior` 对 `multi_instance.mode == "parallel"` 声明（取代原 `inherit_counts=True`），原令牌经同意侧完结时重建令牌继承原轮 `item_count`/`disapprove_count` 与 `approve_count-1`（记 `count_base_token_id`），只重开撤回人一席，绝对门槛出口因此可达；并入同源继承令牌时分母不增、同意数递减。

`SERIAL_SUFFIX` 固定以 `reject_flag=False`、`source_activity_code=None` 激活新令牌（**不可改为继承源令牌标志**）：
二者与 `manual_participants` 共同构成「手动名单撤回重建令牌」判据，`task_countersign_add` 的 `manual_roster`
（加签分母按手动后缀而非定义名单重算）与 `live_rebuilt_token`（后续撤回能否并入重建令牌）均依赖它。
源令牌 `reject_flag=True`（如驳回到串行节点后的重跑轮）被内置 `UserTaskBehavior` 声明本策略属**合法组合**，
故不设「源令牌为驳回令牌即拒绝」的运行时校验。开始节点重报「修改后重新提交」须用 `RESUBMIT` 而非本策略；
自定义行为误将 `start` 指到 `SERIAL_SUFFIX` 时，开始节点因 `reject_flag=False` 不留待办，`first_rebuilt_task`
会抛 `TaskNotAvailableError` 整笔回滚（响亮失败，非静默变语义）。

引擎 `task_rework._withdraw` 只执行：`strategy = kernel.config.withdraw_strategies.resolve(plan.strategy)` →
（`strategy.cancels_source` 且源令牌未完时取消源令牌）→ `strategy.rebuild(...)`，源码不含任何策略名或布尔旗标分支。
第三方扩展：把自定义策略对象注册进 `EngineConfig.withdraw_strategies`（支持自定义字符串策略名，`replace=True` 覆盖），
自定义行为 `plan_withdraw_rebuild` 返回对应 `strategy` 即可，**无需修改引擎代码**。
---

## 5. 撤回标准事务

### 5.1 入口与影响集合

入口继续是 `TaskService.withdraw(task_id, actor, comment)`，REST 和 CLI 维持现有路径。校验仅保留结构性条件：

1. 历史行存在，`task_type=approval`、`outcome=agree`；
2. `acted_by` 与 actor 为同一人（沿用 `person_key` 互认）；
3. 实例 RUNNING；
4. 该任务没有已追加的 `withdrawn` 操作行。

实施修订：去掉原「本人在源节点没有在办待办」代理守卫——一票一撤已足以防同一票重撤，串行统一新建令牌、普通节点可并入既有重建令牌，不会再因转办重建待办误判或漏判。权限归宿主；不再检查下游是否已有进展。

跨轮旧票守卫【2026-12-31 拍板补正，F-P1-01】：去代理守卫只解决「转办重建误判」，不放开「跨轮撤旧票」——若源节点已存在 `token_no` 大于被撤令牌的后续已运行/在跑轮次令牌（驳回重报、条件循环回边等非本票撤回重建令牌），拒绝撤回并抛 `TaskNotAvailableError`（提示已被后续轮次取代，请在当前轮处理）。只豁免本次原票对应的既有撤回重建令牌（供同源多票先后撤回并入同一令牌，不产生第二条活跃线），保证单人节点有且仅有一条活跃执行线。

影响集合按**令牌**计算，而不是简单通知图纸上的所有下游节点：

* 源令牌：被撤回表决所属令牌；
* 活跃下游：源节点 `downstream_basin` 内所有 UNFINISHED 令牌；
* 已完结下游：源令牌 `token_no` 之后、位于下游盆内且状态为 `FINISHED` 的令牌（已取消令牌未执行，不计入重跑通知）。

`token_no` 下界用于排除源节点本次办理之前的旧循环轮次，避免反复补偿古老历史。每个受影响令牌独立留痕和通知。

### 5.2 事务步骤

```text
校验本人 agree / 实例状态 / 一票一撤 / 跨轮旧票守卫（F-P1-01）
                │
                ▼
      追加 withdrawn 操作行（原 agree 不动）
                │
                ▼
      计算源令牌与受影响下游令牌集合；先执行行为计划纯查询
                │
                ▼
       源与受影响下游逐令牌调 on_withdraw
       （每次独立保存点；失败回滚保存点+事件缓冲截断并写 NODE_WITHDRAWAL_FAILED，继续）
                │
                ▼
       取消活跃下游（on_cancel / 子实例级联）＋串行源令牌取消
                │
                ▼
       作废受影响及源令牌订阅（state→superseded）
                │
                ▼
       按 plan.strategy 从 withdraw_strategies 注册表解析策略并重建源节点
                │
                ▼
       写 NODE_WITHDRAWN（源及各受影响令牌）+ TASK_WITHDRAWN，单事务提交
```

注：源令牌若本身有未完任务且属于非串行同令牌减票路径，不会被「取消活跃下游」循环取消（该循环排除源令牌），源令牌保持 UNFINISHED。

崩溃在提交前：整笔回滚。提交后：历史、令牌和事件一起可见。钩子已经直连外部的动作不属于事务，不能随回滚撤销，因此文档必须推荐 outbox。

---

## 6. 重跑、变量与再次撤回

1. 源节点重新激活后产生新任务；重新办理产生新的已办行。
2. 后续路由再次到达已完结下游时，走正常 `activate → on_enter`，没有「跳过已完结节点」的特殊路由。
3. **变量不回滚**：撤回本身不把变量恢复到原表决时快照，重跑读取当前变量；变量变化仍由现有 variable history 审计。
4. 多次撤回由「原 agree → withdrawn → 新 agree → 新 withdrawn」多组记录表达，不覆盖历史。
5. 一票只能撤一次；新一轮的新 task_id 是新的票，可以再次撤回。
6. 重跑可能重复调用 API、发通知、启动子流程，业务必须按业务键幂等或补偿。

---

## 7. 追加留痕与有效表决

### 7.1 记录形态

不建新表，复用 append-only 的 `wf_task_history`，追加一行：

| 字段 | 取值 |
|---|---|
| `id` | 新历史行 id |
| `task_id` | **被撤回的原任务 id**，作为关联键 |
| `instance_id` / `token_id` / `activity_code` | 复制原表决所在范围 |
| `assignee` | 原办理人 |
| `task_type` | `approval` |
| `outcome` | `withdrawn` |
| `comment` | 本次撤回意见 |
| `acted_by` / `actor_context` | 撤回人及身份快照 |
| `context_payload` | 保存 `target_history_id`、`original_outcome=agree`、新任务/新令牌等关联信息 |
| `created_at` | 撤回时刻 |

原 agree 行永不 UPDATE。`TASK_WITHDRAWN` 事件继续用于对外通知，但**一票一撤守卫改查 withdrawn 历史行**，不再把 outbox 当作唯一系统记录源。

### 7.2 有效表决查询

`vote_criteria()` 在现有 `approval + agree/reject` 上增加：

> 不存在同 `task_id` 的 `outcome=withdrawn` 历史行。

 withdrawn 操作行本身因 outcome 不在 agree/reject 中，自然不会成为表决。该统一谓词接入 `prev_task`、`node()`、驳回复活和 auto_pass，禁止各消费方自行推导。

`consumed_turn_criteria()` 不直接拿来实现串行撤回；串行轮次由 §8 的新令牌和名单后缀隔离，避免把上游有效已办也误删。

### 7.3 顺序审计

`HistoryService.task_history`、`paged_tasks` 和 `trace_instance` 继续按 `(created_at, id)` 排序，因此可以直接看到：

```text
A agree（原行）
A withdrawn（追加操作行）
A agree（新任务的新行）
```

查询投影必须把 withdrawn 行渲染为「撤回操作」，不能计成一票。现有 `TaskHistoryInfo` 已携带 `outcome` 与 `context_payload`，不强制新增 API 字段。

---

## 8. 串行会签撤回

### 8.1 语义

串行名单 `A → B → C`：

* A 撤回：新轮次为 `A → B → C`；
* B 撤回：A 的当次办理保留，新轮次为 `B → C`；
* C 撤回：A、B 保留，新轮次为 `C`。

撤回人一定是新轮次第一棒；其后续人才需要重新办理。

### 8.2 为什么不沿用同令牌减一票

只减撤回人的票会留下两个错误：

1. 后续人的旧 history 仍命中 `handled_assignees`，重跑时被跳过；
2. 若原令牌已完结，只传撤回人的 `manual_participants` 会把后续人整个丢掉。

因此串行会签**统一新建令牌**，不走同令牌减票路径。

### 8.3 有序名单快照与后缀重建

在 `wf_token` 增加 nullable JSON 字段 `serial_roster`：

* 串行节点 `on_enter` 时，按解析顺序保存席位名单；
* 加签、转办等改变席位或当前持有人的动作同步更新；
* 撤回时按 `person_key` 找到撤回人的席位，取 `serial_roster[index:]`；
* 原串行令牌若仍活跃，先以 `cause=withdraw` 取消；
* 新令牌以 `manual_participants={node: suffix}` 激活，票数与 `handled_assignees` 从新令牌重新开始。

这不需要把旧表决复制到新令牌，也不会误要求上游重办。

迁移前已存在的串行令牌 `serial_roster=NULL`：首次撤回时用「有序已办历史 + 当前参与者解析」重建并回填快照；若无法唯一定位撤回席位，必须显式报出数据修复原因，**不得静默跳人或猜名单**。这是历史数据迁移边界，不是新的业务撤回闸门。

---

## 9. 各节点如何实现撤销面

| kind | 直接撤回入口 | 收到撤回影响时的处理 |
|---|---|---|
| user_task | **有：本人 agree** | 引擎追加留痕、重建待办、恢复 deadline；并行会签只重办撤回人，串行按后缀重建。 |
| service_task | 无 | 已完成：收 `completed` 信号，开发者补偿 API 副作用；未完：取消并收 `cancelled` 信号。 |
| wait | 无 | 未完：关 open 订阅和 Job；已完成：保留 matched 历史但标为 superseded，允许下一轮重新接收。 |
| call_activity | 无 | 未完结子实例按现有树级联终止；已完结子实例不复活、不自动补偿，事件携带可关联的子实例信息。 |
| cc_task | 无 | 传阅是追加通知，默认空钩子；以后重跑会再次传阅，手册明确提示。 |
| start / end / branch / assign | 无 | 默认空实现；由引擎处理令牌和路由。 |
| 自定义 kind | 仅当宿主提供人工表决入口时另行设计 | 默认接收事件；有外部工作者应覆写 `on_withdraw`，未覆写注册 WARNING。 |

系统节点没有直接入口，不代表收不到撤回信号。

---

## 10. 事件与失败语义

### 10.1 事件面

新增两个引擎领域事件，保留现有 `TASK_WITHDRAWN`：

**`NODE_WITHDRAWN`**（源令牌一条 `effect=source`；各被取消受影响令牌各一条 `effect=cancelled`；各已完结受影响令牌各一条 `effect=completed`）：

* `activity_code`、`token_id`（本事件描述的目标令牌）、`origin_activity_code`、`origin_task_id`、`actor`；
* `effect=source|cancelled|completed`（只描述当前处置事实，不承诺未来一定重跑）；
* `withdrawal_history_id`、`cause="withdraw"`；被取消的下游子流程令牌附 `child_instances`（被级联取消的子实例 id 列表）。

**`NODE_WITHDRAWAL_FAILED`**（每个失败钩子一条，未写重复日志，避免日志/事件双写噪音）：

* `activity_code`、`token_id`（钩子所属令牌）、`target_history_id`（被撤原历史行 id）；
* `actor`、`withdraw_reason`（`source_withdrawn` / `upstream_withdrawn`）；
* `error`、`error_type`（不自动重试、不阻断撤回；人工排查按 error 处理）。

`TASK_WITHDRAWN` 保持原有键（`task_id/activity_code/actor/comment/token_id/vote_retracted/new_token/new_task_id`），并追加 `new_token_id`、`withdrawal_history_id`、`target_history_id`、`effect="cancelled"`。**令牌字段口径（已定稿）**：`new_token_id` 始终指向「本次撤回后重建待办所在的令牌 id」——原地减票（`vote_retracted=True`）时就是原令牌 id（非 None，且等于 `token_id`），新建或并入时就是新/既有令牌 id，消费者可直接拿它查在办；`new_token` 是旧版兼容别名，仅在新建/并入令牌时等于 `new_token_id`，原地减票（`vote_retracted=True`）时为 None。所有事件与状态同事务写 outbox；事件 id 幂等仍由消费者负责。

### 10.2 钩子失败

* 捕获异常，写结构化日志和 `NODE_WITHDRAWAL_FAILED`，继续处理剩余节点；
* 不挂起实例、不回滚撤回、不把失败伪装成撤回失败；
* v1 不自动重试，避免补偿动作不幂等时二次放大副作用；
* 开发者可根据失败事件手工补偿，后续管理面再决定是否提供重试入口。

### 10.3 模拟实例

模拟域可以执行内部撤回以验证流程，但：

* 不调用 `on_withdraw`；
* 沿用 `suppress_events`，不向真实 outbox 投补偿信号；
* 追加历史和内部重跑仍可用于模拟报告。

---

## 11. 等待节点重跑防重

### 11.1 行业调研结论

* Camunda 8 在等待节点激活时创建订阅；其 message ID 去重针对仍在缓冲区中的相同消息，消息移出缓冲后，相同消息可再次发布，并非永久消费黑名单。  
  来源：https://docs.camunda.io/docs/components/concepts/messages/ 、https://docs.camunda.io/docs/components/modeler/bpmn/message-events/
* Camunda 7 系重新执行活动时，旧事件订阅移除，新活动重新注册事件订阅和 Job。  
  来源：https://docs.cibseven.org/manual/latest/user-guide/process-engine/process-instance-modification/
* Flowable 由应用接收消息，再按业务关联条件找到 execution 并推进，没有跨所有轮次的永久 message_id 防重。  
  来源：https://www.flowable.com/open-source/docs/bpmn/ch07b-bpmn-constructs/
* Temporal 明确 Signal 至少一次且不保证服务端去重，建议业务代码使用自定义幂等键；Update 的服务端去重也限定在 workflow run。  
  来源：https://docs.temporal.io/handling-messages 、https://docs.temporal.io/encyclopedia/application-message-passing

共同原则：**订阅随等待轮次重建，传输防重与跨轮次业务幂等分开。**

### 11.2 采用机制：`superseded` 订阅状态

`wf_message_subscription.state` 增加 `superseded` 取值，不新增列、不删除历史行：

* 正常命中仍为 `matched`，正常完成后的重复投递仍按原规则防重；
* 撤回影响某个已消费等待令牌时，把属于该令牌的定格订阅改为 `superseded`；
* publish 的订阅定格查重只统计 `state != superseded` 的行；
* correlate 的「重复 message_id 回放旧回执」同样只统计非 superseded 行；
* `list_messages` 保留并展示 superseded，审计不丢；
* 消息启动订阅不因人工节点撤回而作废，避免破坏 start-on-message 幂等。

由此得到：

| 场景 | 结果 |
|---|---|
| 同一轮等待，重复 message_id | 忽略或回放首次回执，不二次推进。 |
| 正常完成后，没有新轮次 | 维持既有防重行为。 |
| 撤回后创建新等待订阅 | 旧 superseded 行不再拦截，同一 message_id 可命中新订阅。 |
| 不同实例 / 不同有效订阅 | 按 name + correlation key 正常匹配，互不借用旧轮回执。 |

这是一种有边界的 W1：**只有撤回开启新轮次时作废旧轮次，不是消息一消费就全局取消防重。**

外部契约必须补充：同一 `message_id` 表示同一次外部通知；若业务上属于不同请求，应使用新的 message_id 或在 correlation key 中携带请求/轮次标识。引擎允许撤回后的再次投递，不等于保证外部业务恰好一次。

---

## 12. 兼容、迁移与恢复

### 12.1 接口与数据

| 面 | 结论 |
|---|---|
| `NodeBehavior` | 新钩子有默认实现，属于加法；公开面快照需显式更新。 |
| 定义 JSON | 不变，不增加声明式 `hooks.on_withdraw`。 |
| 已办表 | 不 UPDATE、不加列；新增 withdrawn 行。 |
| 消息订阅表 | 不加列；新增 state=`superseded`。 |
| 令牌表 | Alembic 新增 nullable `serial_roster` JSON；旧代码不读取该列。 |
| `replay_safe` | 本批不再用于撤回拦截；为降低第三方行为类破坏，先标 deprecated，下一 major 再删除。 |
| 事件消费者 | 新增事件和状态枚举的实际外部消费者清单未知，不宣称端到端完全向后兼容。 |

### 12.2 发布顺序

1. 先发布能读取 withdrawn / superseded / serial_roster 的代码；
2. 再开放删闸门后的撤回路径；
3. 外部 outbox 消费者应先能识别新事件，或至少按事件 id 做幂等并忽略未知类型；
4. 老实例的 serial_roster 采用惰性重建，不做全表高风险重写。

### 12.3 回滚边界

* 仅行为契约和事件定义的零调用切片可直接回退代码。
* 一旦产生真实撤回，**不支持简单回退到旧引擎**：旧引擎不会排除被撤回的原 agree，也不会理解 superseded 的防重边界。
* 回退代码不会撤销新任务、新令牌、子实例终止或已投递补偿；这些只能前向修复。
* 上线停止条件：有效表决查询错误、串行跳人、等待重跑收不到消息、补偿事件未与同事务落库。出现任一情况应停止开放新撤回，而不是删除审计行。

---

## 13. 实施切片

切片可独立提交，但 **S1～S4 必须作为同一发布单元验收，不能只发布「删闸门」**。

| 片 | 内容 | 行为变化 |
|---|---|---|
| S1 | 追加 withdrawn 历史行；一票一撤改查历史；vote_criteria 排除已撤回票；审计投影回归 | 修正留痕，不开放新撤回范围 |
| S2 | 行为四层面整理；新增 on_withdraw、plan_withdraw_rebuild、两类事件和注册 WARNING；零调用接线 | 引擎内无行为变化 |
| S3 | serial_roster 迁移与快照；串行后缀重建；移除 isinstance 特判 | 串行撤回可用 |
| S4 | 等待订阅 superseded；删除下游进展拦截；统一影响集合、通知、失败隔离和源节点重建 | **开放完整新语义** |
| S5 | REST / CLI / 设计器时间线渲染撤回操作；手册、spec、开发者 Skill 补非直线路径警示 | 文档与呈现收口 |
| S6 | replay_safe 标记 deprecated，清理旧闸门注释与测试；下一 major 再物理删除 | 无新行为 |

每片继续遵守仓库五道门：pytest、ruff check、ruff format --check、mypy、lint-imports；单文件不超过 300 行。

---

## 14. 可证伪测试计划

| # | 测试 | 能推翻的错误机制 |
|---|---|---|
| T1 | 原 agree 行保持不变，新增 withdrawn 行，二者 task_id 关联 | UPDATE 历史或留痕丢失 |
| T2 | 时间线依次显示 agree → withdrawn → 新 agree；多次撤回有多组记录 | 顺序审计缺失或覆盖历史 |
| T3 | prev_task / node() / 驳回复活 / auto_pass 不消费已撤回票 | 有效表决谓词漏接 |
| T4 | 下游 service_task 已完成仍允许撤回，收到 completed 而非 replay 事件 | 业务闸门残留或事件过度承诺 |
| T5 | 活跃下游被取消，源令牌之前的旧循环令牌不重复通知 | 影响集合过宽或误砍兄弟分支 |
| T6 | on_withdraw 抛错：源节点仍重建、其他节点仍通知、失败事件完整 | 单点失败阻断或静默吞错 |
| T7 | 钩子内未覆写的外部工作节点注册 WARNING，但 NODE_WITHDRAWN 仍落库 | 把提醒实现成硬阻断 |
| T8 | 并行会签撤回只重办撤回人，票数只回退一次 | 重复减票或误伤他人 |
| T9 | 串行 A→B→C：A 撤回重建 A/B/C；B 撤回只重建 B/C；C 撤回只重建 C | 后续人被跳过或上游被误重办 |
| T10 | 串行原令牌已完结、加签、转办、多次撤回 | 名单快照与后缀算法失真 |
| T11 | 同一等待订阅重复 message_id 只推进一次 | 同一轮内幂等被破坏 |
| T12 | 正常完成后的 matched 仍防重；撤回后的 superseded 不再防重 | 全局取消防重或旧轮次吞消息 |
| T13 | 撤回重跑后同一 message_id 命中新订阅；correlate 不回放旧轮次回执 | 等待节点重跑卡死 |
| T14 | start-on-message 的定格不被撤回作废 | 消息启动幂等被误伤 |
| T15 | 未完结 call_activity 级联终止；已完结只通知，不自动复活 | 子实例树语义错误 |
| T16 | 模拟撤回不调用外部钩子、不投真实 outbox | 模拟补偿误通知 |
| T17 | 两个并发撤回同一票只有一条 withdrawn 和一次减票 | 竞态导致双撤回 |
| T18 | 现有撤回、驳回、汇聚、随机结构、消息与事件契约套件全量回归 | 新旧路径相互破坏 |

T 编号与测试落点对照（测试 docstring 同步按本表标注）：

| 编号 | 测试落点 |
|---|---|
| T1/T2 | `test_withdraw_contract_v3.py::test_multiple_withdraw_rounds_append_rows_and_keep_order` |
| T3 | `test_withdraw_contract_v3.py::test_prev_task_excludes_withdrawn_vote`（`prev_task` 维度；`node()`/复活名单由统一 `vote_criteria()` 套件覆盖） |
| T4 | `test_withdraw_replay_guard.py::test_downstream_service_executed_reruns_on_withdraw`（另含 `test_custom_kind_withdraw_ignores_replay_safe_flag`） |
| T5 | `test_delta_batch2.py::test_withdraw_preserves_pending_parallel_sibling`（「误砍兄弟分支」的实际守卫）、`test_single_point_second_lines.py::test_withdraw_keeps_two_pending_siblings_with_buttons_and_join_waits`（第二道）。原列的三个落点里没有一个真正抓到「误砍兄弟分支」（2027-01-01 变异探针校验） |
| T8 | `test_withdraw_idempotency.py::test_parallel_countersign_withdraw_not_blocked_by_peers`、`test_withdraw_rebuild.py::test_second_withdraw_joins_the_rebuilt_token`、`test_single_point_second_lines.py::test_withdraw_one_vote_in_three_voter_countersign_keeps_others_and_completes`（第二道） |
| T6 | `test_withdraw_contract_v3.py::test_hook_failure_does_not_block_withdraw_and_cleans_side_effects` |
| T7 | `test_withdraw_contract_v3.py::test_registry_r5_warns_once_for_external_work_without_on_withdraw`（WARNING 部分；`node_withdrawn` 事件由契约测试覆盖） |
| T9/T10 | `test_withdraw_contract_v3.py` 三个 `test_serial_*`（后缀、转办/完结后、无快照回填、加签席位） |
| T11/T12/T13 | `test_withdraw_replay_guard.py::test_downstream_wait_resolved_rerun_supersedes_old_round_message` 与 `test_same_message_id_reopens_wait_after_withdraw` |
| T14 | `test_withdraw_events_and_guards.py::test_message_start_subscription_not_superseded_by_withdraw` |
| T15 | `test_withdraw_child_cascade.py::test_withdraw_cancels_running_child_instance` + `test_withdraw_replay_guard.py::test_downstream_subprocess_completed_allows_withdraw` |
| T16 | `test_withdraw_contract_v3.py::test_simulated_instance_never_invokes_external_withdraw_hook` |
| T17 | `tests/edge/test_withdraw_race.py::test_concurrent_withdraw_same_vote_exactly_once` |
| P3-1 令牌字段契约 | `test_withdraw_events_and_guards.py::test_task_withdrawn_in_place_token_ids` |
| T18 | 全量默认套件 + `-m randomized` 随机风暴回归 |
| 变量不回滚（§6 第 3 条，不在 T 编号内） | `test_withdraw_blind_spots.py::test_withdraw_keeps_variables_and_rerun_reads_latest`（2027-01-01 补：变异探针发现此前无测试守） |
| 串行会签加签人进席位名单（§8.3，不在 T 编号内） | `test_withdraw_blind_spots.py::test_withdraw_after_add_countersigner_reruns_added_signer`（2027-01-01 补：同上） |
| 实例已终态不可撤（§5.1 校验 3） | `test_withdraw_blind_spots.py::test_withdraw_on_completed_instance_rejected_and_nothing_changes`（2027-01-01 补：撤回自己的这道检查此前无测试守，靠 `kernel.activate` 的通用终态守卫兜底） |

落点对照的校验办法（2027-01-01 起）：把规则在实现里改坏，看哪些测试变红；只有列出的测试变红才算对上。
与撤回相关、此前只有单个测试守的五条规则（咨询意见不可撤、并行兄弟分支不受牵连、同令牌撤一票只减一、
撤回重建待办继承时限、串行会签转办后席位名单同步）已在 `test_single_point_second_lines.py` 各补第二道。

`test_withdraw_replay_guard.py` 重写为正向语义钉子，保留原缺陷来源注释，不通过删测试消除红灯。

---

## 15. 文档与开发者警示

实施完成后同步更新：

* `docs/product/kernel-v2/spec.md`：撤回定义、重跑、追加留痕、串行后缀、等待防重和事件；
* `docs/manual/06-tasks.md`：撤回与驳回的区别、谁能撤回、多次撤回；
* `docs/manual/08-async.md`：等待轮次、message_id、correlation key 与 superseded；
* `docs/manual/10-extend.md`：on_withdraw、outbox 补偿、直连的 best-effort 风险；
* `docs/manual/12-faq.md`：重复付款、重复通知、子流程和变量不回滚；
* REST / CLI / 设计器审计视图：撤回操作行的呈现；
* 面向开发者的 Skill / 入口模板：把「撤回是非直线路径」列为高风险提示，而非埋在高级章节。

警示必须包含：**下游会重跑、外部副作用可能重复、变量不回滚、业务需要幂等与补偿、等待回调需要明确消息身份。**

---

## 16. 保留开放项（不阻塞本设计签发）

1. 是否在管理面提供 `NODE_WITHDRAWAL_FAILED` 的补偿重试入口；本批不做。
2. 外部 outbox 消费者清单与其未知事件处理策略需上线前盘点。
3. 历史串行令牌的名单重建需要用真实老库样本验证；无法唯一恢复时走显式数据修复。
4. `replay_safe` 的物理删除留到下一 major。
5. 声明式 `hooks.on_withdraw` 留到定义 JSON 可以做大版本演进时再议。

以上开放项均不改变已拍板的撤回产品语义。

---

## 附录 A：v2 → v3 修正清单

1. 原行 UPDATE 改为同表追加 withdrawn 操作行，恢复 append-only 和顺序审计。
2. 一票一撤的系统记录源从 outbox 改为历史操作行。
3. 串行会签从「挂起/禁止」改为名单快照与后缀重建。
4. 删除撤回 reject 和系统节点直接撤回的讨论。
5. `effect=replay` 改为事实型 `source/cancelled/completed`，不再提前承诺未来路由。
6. 等待节点完成订阅生命周期验证，确定 superseded 方案；删闸门与活性修复绑定同一发布单元。
7. 明确变量不回滚、重跑读取当前变量。
8. 钩子失败由可选方案定为不阻断，并拆出独立失败事件。
9. 补偿确定为 outbox 优先、直连不禁止。
10. replay_safe 从「本批物理删除」调整为先 deprecated，降低公开行为面破坏。

### 实施后补充验证记录（2026-12-30）

- 除默认套件全绿外，额外运行 `-m randomized` 连续 5 轮（跨不同 hash 种子）与 `PROCEDO_RANDOM_ITER=80` 加深随机风暴均全绿。
- 随机风暴暴露并修复了三处真实边界：① 发起人重报票（`start` 节点 `approval + agree` 行）撤回时须带 `reject_flag=True` 重入开始节点，否则节点立即完结；② 重报重建令牌（`plan.reject_flag=True`）保留原令牌 `source_activity_code` 供发起人再次驳回（普通重建令牌仍置 `None`，`live_rebuilt_token` 的「非驳回撤回重建」判据不变），且 `join_rebuilt_token` 遇到同一办理人在令牌上已有打开待办时直接复用、不重复建行；③ 受影响令牌发出的 `node_withdrawn` 事件各自携带本令牌的 `child_instances`（修掉了循环后统一引用最后一个 `child_instances` 变量的错位）。
- P3 review 修尾（2026-12-30 同日）：P3-1 统一 `new_token_id` 口径为「恒为重建待办所在令牌 id（非 None）」并改文档 §10.1 + 新增契约测试；P3-2 删 `task_rework.py` 两处永不触发的源令牌跳过死代码（并清理只写不读的 `child_instances` 残留，文件 295 行）；P3-3 子实例状态过滤改用 `TERMINAL_INSTANCE_STATES` 单源常量；P3-4 补齐 T14（启动消息定格不被撤回作废）与 T17（双副本真线程并发撤回同票，连跑 10 次稳定 1 胜 1 领域拒绝、只一条 withdrawn 且 `approve_count` 精确 2→1）显式测试，全量对齐测试 docstring 与本表 T1–T18 编号并附落点对照表。最终 `1955 passed, 21 skipped`，五道门与 `-m randomized` 全绿。
