# 09 观察与集成

本章讲怎么「看」流程、怎么把引擎接进外部系统：事件消费、路由审计、轨迹查询、
给外部 worker 派活。

## 事件消费（outbox）

内核不推送、不回调——所有对外通知都是**事件落 outbox 表，你自己拉**。这个设计
让集成变得非常朴素：一个消费者循环 + 一个幂等去重就够了。

引擎自带消费帮手（`OutboxConsumer` + `IdempotentSink`）：

```python
from procedo.api import IdempotentSink, OutboxConsumer

delivered = []
# 第一个参数是引擎的 session_factory；第二个参数是回调函数 sink(envelope)，
# 可以直接传你的业务函数，也可以传 IdempotentSink(你的函数) 包一层进程内去重。
consumer = OutboxConsumer(engine.session_factory, IdempotentSink(delivered.append))
n = consumer.poll()     # 拉一批未投递事件（默认每批最多 100 条，batch_size 可调），返回本批分发条数
n = consumer.drain()    # 想一次把积压清完用 drain()（内部循环 poll 直到清空，默认最多 100 批防失控）
```

它的可靠性边界一定要看明白（源码 `procedo/events/consumer.py`）：

- **至少一次投递**：按 `(occurred_at, id)` 顺序取 `delivered_at IS NULL` 的行，先调 `sink(envelope)`，
  再在**同一个数据库事务**里写 `delivered_at`。回调抛错 → 整个事务回滚（`delivered_at` 仍是 NULL）→ 下一轮重新投这批。
  注意：如果回调在抛错前已经对外产生了副作用（比如已经发了一条短信），下轮还会再发一次——**业务侧必须能容忍重复调用**。
- **`IdempotentSink` 只是「进程内、有上限」的去重**：它只在当前 Python 进程内存里记最近 10 万个事件 id
  （参数 `memory=100_000` 可调，超窗淘汰最旧 id），**进程重启后这个集合就清空了**；并且它是「回调执行成功后才记入已见」，
  所以回调失败的同一批重投不会被它误吞。超出窗口或跨进程/跨重启的去重，必须靠你自己的**业务落库幂等**（例如以 `event_id` 建唯一键的消费记录表）。
- **多副本同时消费没有行锁互斥**：`poll()` 查询**没有用** `SELECT ... FOR UPDATE SKIP LOCKED` 或抢占标记——
  两个进程同时跑 `poll()` 会把同一批行都拉出来、**各自投递一遍**（事后都写 `delivered_at`）。因此多副本部署时：
  要么只跑一个消费者进程，要么接受重复投递、由消费端业务落库幂等兜底。
- **想一直保留历史就别手动调 `purge_delivered`**：它默认 `retention_days=None` 不删任何已投递行（因为事件表默认兼任审计历史）；
  显式传 `purge_delivered(retention_days=90)` 才会删除已投递且超过 90 天的行。若未消费的事件太老又被清理（未投递行不会被 `purge_delivered` 删），新消费者只看 `delivered_at IS NULL` 不会自动补历史——需要补历史用下面的 `history.events` 回放。

回调收到的是 CloudEvents 形状的信封字典，常用字段：`type`（就是事件名本身，如 `'task_created'`）、`id`
（事件唯一 id，也是全序排序键之一）、`source`（形如 `procedo://{engine_id}`）、`time`（ISO 8601 带 UTC 时区字符串）、
`instanceid`（关联实例 id，非实例级事件可缺省）、`data`（载荷字典）。同一实例的事件按 `(occurred_at, id)` 排出
**确定的先后顺序**。

消费侧的典型用法是「事件驱动任务通知」：

```python
def handle(envelope):
    if envelope["type"] == "task_created":
        notify_user(envelope["data"]["assignee"], envelope["data"].get("name", ""))  # 推送归宿主，内核不做

consumer = OutboxConsumer(engine.session_factory, IdempotentSink(handle))
```

事件名按 `DomainEvent` 枚举编程（`from procedo.api import DomainEvent`）——
引擎自发事件的枚举即全集（48 个），不会悄悄冒出新名字（你自己用 `ctx.emit` 发的自定义事件名除外）。
按粒度需求配 `EngineConfig.history_level`：`full`（默认全记）/ `audit`（**当前实现与 `full` 完全相同，全记**）/
`activity`（**只保留 `process_`、`node_`、`incident_` 三种前缀的事件**——注意 `task_created`、`task_completed` 这类
`task_` 事件和 `message_` 事件在这一档**会被丢掉**，做待办推送不能用这档）/ `none`（一条事件都不写，outbox 表为空）。
非法取值（比如拼成 `ful`）在 `EngineConfig(...)` 构造时直接抛 `ProcedoError` 拒绝启动，不会静默按全量处理。

运维细节（清理窗口、多副本消费的并发口径）见 `docs/integration.md`。

## 路由审计（route_decisions）

「这一步为什么走了那条边」是有记录的——每次路由一行，含每条条件边的求值结果：

```python
for row in engine.history.route_decisions(instance_id):
    print(row.source_activity, row.edges, row.selected)
```

实测输出（金额 5000 走大额臂的实例）：

```text
路由: start edges= []                                    selected= ['start->route']
路由: route edges= [{'flow': 'route->big',
                     'formula': 'amount > 1000',
                     'result': 'true'}]                   selected= ['route->big']
```

- `edges`：每条**条件出边**的公式与求值结果（`true` / `false` / `no_fact`——
  事实缺失按不满足处理）；
- `selected`：实际激活的边；
- `snapshot`：求值时刻的事实快照（`now` / `instance` / 用到的 `prev_task`、
  `node()`、`wait` 取值）——事后解释公式为什么是这个结果，证据齐的。

无条件边不进 `edges`（恒真的东西不需要审计）；无条件路由也落行（`selected`
就是那一条）。审计行在生产事故排查里是「流程为什么走错」的第一手证据。

## 轨迹与归档

```python
engine.history.trace_instance(iid)     # 令牌 + 已办 + 事件按时间合并的一页轨迹
engine.history.archive_instance(iid)   # 整实例归档导出（dict）
```

`trace_instance` 返回按时间排序的 `TraceEntry` 列表（`kind` / `title` / `time` /
`detail`），令牌推进、任务办结、事件发生 interleaved——做「流转时间线」页面
直接用它：

```text
轨迹: token #1 start → finished
轨迹: token #2 route → finished
轨迹: token #3 big → finished
...（共 17 条）
```

其他只读查询都在 `engine.history` 上：`events` / `task_history` / `instances` /
`tokens` / `paged_tasks`（分页待办）——速查见 `docs/API.md`。

## Job 与外部 worker

引擎里有两类 Job，别混淆：

1. **定时 Job**（超时 / 时限 / 等待到时）：引擎内部排程，`engine.jobs.tick()` 驱动
   （第 6 章超时已讲）；
2. **worker Job**：给**你自己的外部 worker** 派的活——「发邮件、调外部接口」这类
   不想阻塞流程、又想有重试与留痕的旁路任务。

worker Job 的完整生命周期（实测）：

```python
# 1. 建任务（挂在某个实例上）
job_id = engine.worker_jobs.create_worker_job(
    job_type="send_email", instance_id=iid, payload={"to": "u_z"},
)

# 2. worker 领活（租约制：CAS 原子认领，多 worker 抢不重）
claims = engine.worker_jobs.activate_jobs(["send_email"], worker_id="worker-1")

# 3a. 干成了 -> 完成
engine.worker_jobs.complete_job(job_id, worker_id="worker-1", output={"sent": True})

# 3b. 干砸了 -> 失败（指数退避后可再领；超过 max_retries 进 dead_letter）
engine.worker_jobs.fail_job(job_id, worker_id="worker-1", error="SMTP 超时")
```

语义要点（全部按当前源码与实测核对）：

- `activate_jobs(job_types, *, worker_id, max=10, visibility_timeout_seconds=300)`：一次最多领 `max` 条（默认 10），
  返回 `JobClaim` 列表（字段 `job_id / job_type / payload / max_retries`）。领走后进入 `leased` 状态并带 **5 分钟可见性租约**：
  若 worker 宕机没在租约内完成，租约到期后别的 worker 可以重新领到。
- **租约过期即拒、不自动续租**：调 `complete_job` / `fail_job` 时会检查任务处于 `leased`、`worker_id` 与当前调用一致、
  且 `lease_until >= now`（时钟取 `engine.config.now()`）。只要租约过期——**哪怕还没被别人重新领走，原持有者也不能交差**，
  会抛 `JobStateError`。如果你的外部活确实要跑很久，宿主应自己分块续活或缩短单次任务粒度（`worker_jobs` 没有提供 `extend_lease` 方法）。
- `complete_job(job_id, *, worker_id, output)`：**只更新 Job 表本身**——把 Job 置为 `done`、把 `output` 存进 `result_payload`、
  清掉租约。**它不会推进任何流程实例，也不会把 `output` 自动写进流程变量！**（实测调完 `complete_job` 后，流程若停在 `wait`
  节点上，依然停在 `wait` 节点上）。要让流程往下走，必须走下面讲的「消息回调」那一步。
- `fail_job(job_id, *, worker_id, error, retries=None, backoff_seconds=None)`：先把 `retry_count` 加 1，再算剩余允许失败次数：
  未传 `retries` 时用 `max_retries - retry_count`。**注意口径：`max_retries` 是「允许失败的总次数」，不是「首次之外的额外重试次数」**——
  所以 `max_retries=1` 表示**第一次失败就直接进 `dead_letter`**（默认 `max_retries=3` 是第 3 次失败进死信；想要「总共尝试 4 次」写 `max_retries=4`）。
  剩余次数 >0 时置回 `scheduled` 并按指数退避等下一轮领取（默认初始退避 1 秒、逐次翻倍、上限约初始值 100 倍；也可传显式 `backoff_seconds`）。
  进入 `dead_letter` 时还会同时：**把关联流程实例改为 `suspended`（挂起）、生成一张 `open` 故障单、发出 `job_dead_lettered` 事件**。
- `list_jobs(*, state=None, job_type=None, instance_id=None, job_kind="worker", offset=0, limit=50)`：默认只列 `worker` 类 Job。
  修复外部问题后，可用 `engine.jobs.requeue(job_id)` 把单张 Job 重新排回队列，再调 `engine.runtime.resolve_incident(..., action="resume")`
  或 `action="retry"`（`retry` 会把该实例所有 `dead_letter` Job 批量重置为 `scheduled`）恢复实例；注意 `requeue` 本身不会关故障单。

### 典型闭环：handler 派 worker 活 + `wait` 等回调（已实测跑通）

`service_task` 的 handler 在流程事务里**只负责往 `wf_job` 表插一张 worker 任务单**然后立即返回，不要自己在 handler 里调外部接口干等；
流程接着进入一个 `wait` 节点等回执消息；外部 worker 从 `activate_jobs` 领活干完后，调 `complete_job` 存结果，再由宿主回调链路调用
`correlate_message` 把回执送进对应的那个流程实例：

```python
import json
from procedo.api import ProcessEngine, create_registry, load_definition

engine = ProcessEngine()

# 1. service_task 的 handler：往引擎的 worker Job 表派活，不阻塞流程
def enqueue_bill(ctx, params):
    bill_no = ctx.variables["bill_no"]
    # 注意：handler 里通过闭包拿到的 engine 调 worker_jobs，会加入当前命令会话（同事务）
    job_id = engine.worker_jobs.create_worker_job(
        job_type="bill_sync", instance_id=ctx.instance.id,
        payload={"bill_no": bill_no},
    )
    ctx.variables["sync_job_id"] = job_id

engine.register_handler("enqueue_bill", enqueue_bill)
spec = {
    "code": "bill_flow",
    "variables": [{"name": "bill_no", "type": "string"},
                  {"name": "receipt", "type": "string"}],
    "nodes": [
        {"code": "s", "kind": "start"},
        {"code": "p", "kind": "service_task", "action": "enqueue_bill"},
        {"code": "w", "kind": "wait",
         "message": {"name": "bill_synced"},
         "output_mappings": {"receipt": "payload.receipt"}},
        {"code": "e", "kind": "end"},
    ],
    "flows": [{"source": "s", "target": "p"}, {"source": "p", "target": "w"}, {"source": "w", "target": "e"}],
}
engine.repository.deploy(load_definition(json.dumps(spec), create_registry()))
iid = engine.runtime.start_process("bill_flow", start_user="u_zhang", variables={"bill_no": "B-001"})

# 2. 外部 worker 领活、干完活（complete_job 本身不推进流程）
claims = engine.worker_jobs.activate_jobs(["bill_sync"], worker_id="w1")
engine.worker_jobs.complete_job(claims[0].job_id, worker_id="w1", output={"receipt": "R-001"})

# 3. 回调入口把结果发给指定实例的 wait（消息名 = wait.message.name），等待节点才会真正推进
engine.messages.correlate_message("bill_synced", payload={"receipt": "R-001"}, instance_id=iid)
assert engine.runtime.get_instance(iid).state == "completed"
assert engine.runtime.variables_of(iid)["receipt"] == "R-001"
```

## 本章小结

- 事件=拉取式广播：`OutboxConsumer` + `IdempotentSink`，至少一次 + 幂等去重。
- 每次路由一行审计：条件边的公式与结果、选中边、事实快照。
- `trace_instance` 给时间线页面；只读查询全家桶在 `engine.history`。
- worker Job 租约领活 + 指数退避 + dead_letter，给外部系统派活带完整留痕。

下一章讲扩展：注册 handler、加自定义节点类型、组织目录的高级形态。
