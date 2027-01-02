# 07 管理实例

本章讲实例层面的管理面：生命周期动作（暂停 / 恢复 / 终止 / 取消）、变量读写、
同步调用与流程响应、故障处理（错误二分与故障单五动作）、管理员手术，以及发布前的模拟试跑。

## 实例生命周期

实例状态机：`running`（在跑）→ 终态 `completed` / `cancelled` / `terminated`
（枚举里另有 `failed`，当前**零写入**——「判失败」实际落 terminated，见下文
fail 动作）；中间还有两个冻结态：`paused`（人工暂停）与 `suspended`
（出故障挂起）。

| 动作 | 效果 |
|---|---|
| `runtime.pause_process(iid, actor, reason)` | 暂停：任务全动作被拦（含传阅件标记已读）、定时器冻结，待办上显示的到期时刻随恢复顺延 |
| `runtime.resume_process(iid, actor)` | 恢复运行：冻结期间到点的定时器顺延补跑，待办到期时刻同步顺延 |
| `runtime.terminate_process(iid, actor, reason)` | 终止（管理员强杀）：**级联砍树**——整实例未完令牌全撤、未结算的子实例子先父后落终态 |
| `runtime.cancel_process(iid, actor)` | 业务取消（与 terminated 语义区分，都是终态） |

实测暂停语义：

```text
pause_process  ->  state=paused
暂停期间 complete  ->  ProcedoError: 实例已暂停，恢复后才可办理
暂停期间待办 available_actions  ->  []（动作表与守卫同判据，见第 6 章）
resume_process ->  state=running
恢复后待办 due_at  ->  与定时任务同一顺延口径（暂停 40 分钟则到期时刻也往后挪 40 分钟）
```

两个冻结态的差别要记住：`paused` 是你主动按的暂停；`suspended` 是技术故障把实例
挂住了（见下文故障单）。终态是单向门——终态实例不能再办任务、不能改变量。

## 变量读写面

发起之后，业务系统经常要修正或补录变量。外部写入走统一入口：

```python
engine.runtime.variables_of(iid)                        # 读变量全集（只读）
engine.runtime.update_variables(                        # 外部受控改值（PATCH 合并）
    iid, {"amount": 200}, actor="ops", reason="金额录错，修正"
)
engine.runtime.variable_history(iid, name="amount")     # 变量血缘
```

`update_variables` 有四道门槛（实测）：

1. **键白名单**：只能写「已声明的变量 ∪ input 契约字段 ∪ 实例里已有的键」——凭空造新键被拒绝
   （抛 `InputContractError`：`未声明且实例中不存在的键不可外部写入`）；
2. **保留标识符**：`initiator` / `task` / `now` / `instance` 等 13 个保留词一律拒收（同样抛 `InputContractError`）。
   这条不只管 `update_variables`——发起变量、办理同意/驳回时携带的变量、等待节点的回调载荷，所有写变量的入口共用同一道闸；
3. **类型与大小**：声明的类型对不上（如 `number` 写成字符串）拒绝；单次写入值序列化后不能超过 **256KB**；
4. **状态门槛**：终态实例拒改（数据定格），`paused`（人工暂停）也拒改（冻结快照——要改先 `resume_process`、改完再 `pause_process`）；
   这两种状态守卫抛出的异常类型都是 `InstanceNotFoundError`（消息里写明「已终态」或「已暂停（冻结快照）」，按消息识别原因）。
   **注意：`suspended`（故障挂起）不在拒改之列**——允许运维修故障前先修正参数。

每次写入留**血缘**（`variable_history`，新在前）：改前值 → 改后值、谁改的
（`acted_by`）、哪个写方（`external_update` / `engine` / 任务办理……）：

```text
amount 100 -> 200 by ops    写方 external_update
amount None -> 100 by None  写方 engine        （发起时的初值也是一条）
```

## 故障处理：错误二分与故障单

引擎把运行期错误分成性质完全不同的两类：

- **业务失败**（驳回、契约拒收、条件不满足走默认边）：流程语义的正常分支，
  **不产生故障单**；
- **技术故障**（handler 代码抛异常、表达式求值错、取人解析失败）：流程自己
  处理不了的问题——实例**挂起**（suspended）+ 产生一张**故障单（incident）**，
  停下来等人处置。

一个技术故障的实测全程（`service_task` 节点的 handler 抛异常）：

```python
from procedo.api import EngineExecutionError

def explode(ctx, params):
    raise RuntimeError("外部接口炸了")

engine.register_handler("explode", explode)
# 图纸：start -> a(user_task) -> boom(service, action=explode) -> after -> end
# 发起人提交后，u_a 的待办 A 出现，task_id 记为 t_id

try:
    engine.task.complete(t_id, actor="u_a", comment="同意")
except EngineExecutionError:
    # 调用方必须接住这个异常：不能在 catch 里当无事发生，也不能直接当业务拒绝忽略
    print("提交触发的后续系统动作失败，已转故障处理")

# 故障后库里真实的样子（下面均为实测结果）：
engine.runtime.get_instance(iid).state           # 'suspended'
engine.task.list_tasks(instance_id=iid)[0].id    # 仍然是 t_id！任务 A 还是 'ready'
engine.history.task_history(iid)                 # []（这次 complete 没有归档成已办）
engine.runtime.list_incidents(instance_id=iid)   # 1 条 open 故障单，activity_code 指向 'boom'
```

这里「**命令回滚 + 独立事务挂起**」分两步发生，理解了就不会误判现场：

1. **业务命令整笔回滚**：`complete(t_id)` 和它后续触发 `boom` 节点 handler 的过程在同一个数据库事务里。
   `boom` 抛错后，A 的办结归档、变量修改、`boom` 节点执行痕迹全部撤销——所以 **A 的原任务行（连 task_id 都没变）还在待办里**。
2. **另起一笔事务挂起并记故障**：事务回滚结束后，引擎另开一个新事务把实例改成 `suspended`、写入 `open` 故障单，
   然后把 `EngineExecutionError` 抛给调用方。这样故障现场不会被回滚抹掉，也方便监控告警。

### 五个处置动作到底做什么（`resolve_incident`）

调用前注意：故障单必须存在且处于 `open`（已关闭或不存在的单抛 `InstanceNotFoundError`）。如果故障单指向的实例
还处于 `paused`（人工暂停）或终态，`resume` / `retry` 会抛 `InstanceStateError`（暂停的实例请先 `resume_process` 再处置）。

| action | 代码实际做的事 | 适用场景 |
|---|---|---|
| `resume` | 仅对 `suspended` 实例生效：改回 `running`，补消费挂起期间缓冲的消息、检查可推进的未完令牌（`advance_unfinished_tokens`），发 `process_resumed` 事件并关闭故障单 | 外部原因导致的挂起已解除，希望接着现场继续 |
| `retry` | 先把该实例所有 `dead_letter` 状态的 Job 改回 `scheduled`（立即到期），**然后执行与 `resume` 完全相同的恢复逻辑** | 定时任务 / 调度 Job 重试耗尽进入死信后的恢复；同步 handler 失败也可用来恢复状态 |
| `skip` | 把故障节点的未完令牌视为完成并往后路由推进，绕过正常会签/汇聚条件 | 这一步确认不做了，管理员拍板放行 |
| `cancel` | 取消整张实例，终态为 `cancelled` | 这单放弃不要了 |
| `fail` | 终止整张实例，终态为 **`terminated`**（引擎不会把实例写成 `failed`） | 认定这单无法挽回、按异常终止收尾 |

**重要实测结论：`retry` 不会替你自动重跑同步 handler！**

上面 `boom` 同步 handler 抛错的例子里，故障现场停在 **A 的人工待办**（令牌还在节点 A，因为命令回滚了），
库里也没有 `dead_letter` Job。把 handler 换成修好的版本后执行 `resolve_incident(..., action="retry")` 或 `resume`：
实例确实变回 `running`、故障单关闭，但 **`boom` handler 不会被当场重新调用，`after` 待办也不会立刻出现**——
还需要由业务方（或原办理人）**重新提交那张还在原地的 A 任务**。完整可跑写法：

```python
from procedo.api import EngineExecutionError

engine.register_handler("explode", explode_fixed, replace=True)  # 1. 换上修好的 handler

engine.runtime.resolve_incident(incident_id, action="resume", actor="ops")  # 2. 恢复实例状态
# （如果原来是定时任务进 dead_letter，把上面 action 换成 "retry"，它会顺带把死信 Job 排回队列）

# 3. 重新提交现场留下的上游待办 A（task_id 还是原来那张）
open_tasks = engine.task.list_tasks(instance_id=iid)
engine.task.complete(open_tasks[0].id, actor="u_a", comment="修复后重新提交")
# 此时再进 boom：修好的 handler 执行成功 -> 待办变为 after 节点，history 里 A 有两轮痕迹（前次回滚未归档，本次归档）
```

什么时候恢复后会立刻自动往前走？两种情况：① `retry` 重置了死信定时 Job，随后调度器 `tick` 跑到它；
② 挂起期间已经有外部消息或子流程结果到达，恢复时「补消费消息 / 补推进未完令牌」就能接着走。否则就在当前待办上重新操作。

另外两点边界：

- **根因没修好就恢复**：再次提交或定时重触发时会再次抛错、再次挂起并生成新故障单——这是预期行为。
- **`skip` 的手术范围比字面大**：它会把故障关联的未完令牌推进，同节点或前驱相关还没办的人工待办可能被一并取消
  （相关事件里 `by` 带 `incident:skip`）。用它等于管理员拍板放行，务必留好理由。
- **孤儿故障单（实例没落库）**：如果流程刚发起、第一个 `service_task` 就抛错，整张发起的实例行也随事务回滚了——
  库里**没有任何实例**，但会留下 1 张 `instance_id` 指向不存在实例的 `open` 故障单（父流程调子流程首节点失败时，
  可能外层和子流程各留一张孤儿单）。对孤儿单执行 `cancel` / `fail` / `skip` 会因找不到实例抛错（故障单保持 open）；
  执行 **`resume` 或 `retry` 只会把这张孤儿故障单标为 `resolved` 关闭，不会变出一个实例来**（实测关闭后实例数仍为 0）。
  正确恢复方式是：修好 handler → 用 `resume`/`retry` 关闭孤儿告警单 → **业务方重新调 `start_process` 发起新单**。

### 管理员手术

几个更硬的手工干预（绕过正常流转，慎用；注意挂在两个不同服务上）：

- `engine.runtime.move_token(token_id, target_activity, actor)`：把一枚令牌直接搬到指定节点；
- `engine.task.activate_node(instance_id, activity_code, actor)` /
  `engine.task.cancel_node(...)`：手工激活 / 取消某节点。

手术不走条件求值与汇聚判定，图复杂时容易绕出语义漏洞——优先用驳回、skip 这类
「走正门」的动作，手术留给数据修复类场景。

## 模拟试跑

`simulate` 在**隔离的 simulated 实例**上把整张图**真跑一遍**（实测）：

```python
report = engine.runtime.simulate("sim_flow", variables={"amount": 5000},
                                 start_user="u_z")
report.final_state      # 'completed' —— 走大额臂还是默认边，直接看结果
```

模拟的隔离语义：条件**真求值**（用你给的变量）；人工节点由机器人/决策清单经
**真实任务动作面**办理（会签/协办/候选语义与真实运行同源）；service 节点
**恒为桩**（绝不执行 handler——试跑不能真打外部接口）；等待节点用
`controls.waits` 兑现、推钟用 `controls.clock`（virtual Job，真实调度器不可见）；
事件不投 outbox、实例列表默认排除模拟实例。**它会落 simulated 实例/任务行**
（审计可查、默认隔离），但不是生产数据。报告里有终态、令牌时间线、桩清单、
卡点与路由轨迹——发布前先跑一遍，比上线后发现条件写反便宜得多。它也能直接吃
**未部署的草稿**（`spec=` 传流程定义字典 `dict`），
设计器与 CI 都用这条路做「证据先于发布」。

**在单据详情页嵌只读流程图时**（designer `nodeDecorations` 形态）：图纸必须取
实例钉住的版本——用实例的 `definition_major`/`definition_revision` 经
`GET /v2/definitions/{code}?major=&revision=` 还原，或直接读实例的
`definition_snapshot`；**不要拿最新发布版冒充**（在跑实例可能钉着旧版）。
进度高亮是宿主映射器产出的纯视觉装饰（示例 `examples/web/token_decorations.py`：
`engine.history.tokens` → tone/角标/tooltip），核心不推断业务进度；实例处理
动作仍走引擎命令面，不经设计器。注意 `/v2` 没有令牌查询端点——纯 REST 宿主
需要在进程内加一个小接口包 `engine.history.tokens`。

## 同步调用与流程响应

有些流程没有人工节点——算个额度、判个风险。应用对它的期待是「调一下，拿结果」。
两步做到：

**第一步：在定义里写清楚「结束时返回什么」**（顶层 `response`；结束节点带 `outcome`）：

```json
"response": {
  "mappings": {"approved": "amount <= limit", "fee": "amount * 0.01"},
  "data_schema": {"type": "object", "properties": {"approved": {"type": "boolean"}}}
}
```

- `mappings`：左边是返回字段名，右边是 CEL 表达式，**流程结束那一刻**按当时的变量求值；
  能用 `now` / `initiator` / `instance.*` / `node("code")` / `prev_task`，不能用 `task.*`。
- `data_schema`（可选）：返回数据的 JSON Schema，不合格算技术故障（图纸自己产出了错的输出）。
- 结束节点：`"outcome": "failure"` 表示业务上没通过；`response_code` / `response_message`
  是给调用方看的响应码和描述（不写就用默认：成功 `0`/`success`、失败 `1`/`failure`）。

**第二步：同步发起，当场读结果**：

```python
view = engine.runtime.start_process_result("credit_check", start_user="u_1",
                                           variables={"amount": 120, "limit": 500})
# view 是公开的 InstanceResult，字段只有三个：instance_id / state / result
view.state                     # 'completed'
view.result.outcome            # 'success' 或 'failure'（业务结果）
view.result.code               # 响应码
view.result.data               # {'approved': True, 'fee': 1.2}
```

REST 对应：`POST /v2/instances` 带 `"sync": true`；跑完返回 200 与上面的结果，
没跑完返回 202（`result` 为 `null`），之后用 `GET /v2/instances/{id}/result` 查。
另外单独查任意实例结果用 `engine.runtime.instance_result(iid)`：未完结、`cancelled` 或 `terminated`
时 `view.result` 为 `None`；纯自动流程没写顶层 `response` 时，`completed` 也会给出默认的
`FlowResult(outcome='success', code='0', message='success', data={})`。

要记住的三件事：

- **同步调用不等待。** 引擎发起时一口气跑到跑不动为止：没有人工节点的流程当次就完；
  有审批、等待节点的流程会如实返回「还在跑」，不会卡住调用方等人审批。
- **`outcome: "failure"` 时实例状态仍是 `completed`。** 业务上被拒是流程的正常结局，
  不是系统故障（技术故障落的是 `suspended`；运维 `fail` 动作落的是 `terminated`——实例状态枚举里
  的 `failed` 当前代码不写入）——别拿它去触发运维告警。
- **不需要在定义里声明「可同步」。** 同步请求对任何流程都照常发起：能跑完就给结果，
  跑不完就返回「在跑」。（旧版的顶层 `invocation` 声明已删除——写了它会装载报错。）

## 实例查询

```python
engine.runtime.list_instances(definition_code="expense", state="running")
engine.runtime.get_instance(iid)                       # InstanceInfo
engine.history.instances(state="completed")            # 历史侧（只读）
engine.history.trace_instance(iid)                     # 轨迹页（见第 9 章）
```

`list_instances` 可按定义版本过滤（「多少实例还钉在旧版本上」），
`include_simulated=False` 是缺省——模拟实例不混进业务列表。

## 本章小结

- 三个生命周期动作加暂停/恢复：`pause`/`resume`（暂停冻结，到期顺延）、`cancel`（业务取消）、
  `terminate`（级联强杀，含子实例树）；终态分别为 `cancelled` / `terminated` / `completed`。
- 外部变量修改 `update_variables` 四道门槛：键白名单、保留标识符拒写、类型对位（含单次变更 ≤256KB 的大小上限）、
  状态门槛（终态与 `paused` 拒改，注意 **`suspended` 故障挂起不在拒改之列**——这是方便修故障前改参数的刻意设计）；每次写入留变量血缘。
- 错误二分：业务失败/契约拒收不出故障单；技术故障＝回滚当前命令 + 独立事务挂起实例并开故障单。
  故障处置五动作：`resume` 只恢复状态、`retry` 额外重排死信 Job（同步 handler 失败两者都不会当场重跑 P，
  需恢复后重新提交留在原地的上游待办）、`skip` 跳节点（会取消相关未完待办）、`cancel` 取消实例、`fail` 终止实例（落 `terminated`）。
  孤儿故障单只能用 `resume`/`retry` 关单，实例需重新发起。
- 同步调用：定义写顶层 `response`（返回什么）+ 结束节点写 `outcome`，调 `start_process_result`（**没有 `sync` 参数**，
  Python API 本来就是跑到底才返回）当场拿公开的 `InstanceResult`（含 `.state` 和 `.result`）；REST 对应 `POST /v2/instances` 带 `"sync": true`，未走完返回 202。
- `simulate` 隔离试跑：条件真求值、系统节点恒桩；会在库里写带 `simulated` 标记的记录但默认查询隔离，不落真实 outbox 事件、不跑真实 handler。
- `simulate` 隔离试跑：条件真求值、系统节点恒桩，发布前的廉价保险。

下一章讲异步协作：消息、等待节点与子流程。
