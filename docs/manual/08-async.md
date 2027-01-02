# 08 消息、等待与子流程

本章讲流程与外部世界的异步协作：消息怎么发、等待节点怎么等、消息怎么反过来发起
流程，以及把一段流程封装成子流程复用（含每人一个子实例的多实例形态）。

## 消息

消息是引擎与外部系统之间的业务事件（「合同签回来了」「支付完成了」）。
消息有名字（name），可选带关联键（correlation_key）和载荷（payload）：

```python
engine.messages.publish_message("contract_signed",
                                payload={"signed_at": "2026-01-01"})
```

`publish_message` 的语义是「发布并尽力关联」：发布出去后，引擎在**等待中的订阅**里
找匹配的（消息名 + 关联键都吻合），命中就唤醒那个等待节点；没有等待者就进**缓冲**，
等将来的订阅出现（缓冲有 TTL，过期丢弃）。另外两条路：

```python
engine.messages.correlate_message("contract_signed",
                                  payload={...})    # 同步签收：没等到就返回 None，不缓冲
engine.messages.signal("wake_up")                   # 广播唤醒：所有等这个名字的都醒
```

反查「现在有哪些流程在等什么」：

```python
engine.messages.waiting(name="contract_signed")     # 等待中的订阅清单
```

**关联键防串单**：多个实例同时等同一个消息名时，靠关联键区分——订阅时声明的
关联键表达式（求值成业务单号）与发布时带的 `correlation_key` 相等才命中。
等待节点与消息启动都用这套机制。

## 等待节点（wait）

wait 节点让流程**原地停住**，三种模式（可组合）：

```python
.wait("gate", "等合同回传",
      message={"name": "contract_signed"})                    # 模式 1：等消息
.wait("nap", "冷却 60 分钟",
      timeout={"after_minutes": 60})                          # 模式 2：等时长
.wait("gate", "回调或 60 分钟超时",
      message={"name": "callback"},
      timeout={"after_minutes": 60})                          # 模式 3：竞速，先到者走
```

实测的完整等待—唤醒回合：

```text
进入 gate：订阅 contract_signed；后续节点没有待办（流程在等）
messages.waiting(name="contract_signed")  ->  1 条等待记录
publish_message("contract_signed", payload={"signed_at": "..."})
  ->  订阅命中，gate 完成，后续待办出现
```

三个关键语义：

1. **结果词汇 `wait.*` 只能用在等待节点的直接出边条件上**（设计期校验拦截）：

```python
.flow("gate", "by_msg", condition="wait.result == 'matched'")   # 消息到
.flow("gate", "by_time", default=True)                          # 否则=超时
```

   `wait.result` ∈ `matched`（消息到了）/ `elapsed`（时间到了），
   另有 `wait.message_name` / `wait.message_id`。竞速实测：同一张图，
   发消息的实例选中 `gate->by_msg`，没人发消息超时的实例选中 `gate->by_time`。

2. **载荷进变量**：`output_mappings`（与人工任务完成同一条写入路径）声明
   「变量名 = 消息上下文表达式」；不声明就**全量合并**（payload 顶层键直接进变量，
   实测 `signed_at` 直接可用）。表达式在**消息上下文**求值（`payload.*` + `now`）；
   裸 `payload.键` 投影缺键得 None，复合表达式（如 `payload.a.b`、函数包裹）
   缺键＝求值错＝技术故障。

3. **暂停冻结**：实例暂停期间等待的定时器冻结、命中的消息落缓冲，恢复后补消费。

等待节点常用来接外部系统的异步回调：流程发起调用（service 节点）→ wait 等回调 →
带超时兜底——回调丢了走超时分支补救，比无限等健壮。

## 消息启动流程（start_on_message）

不光流程里能等消息，**消息还能发起流程**——上游系统发一条「订单已创建」，
引擎自动起一个实例。在图纸顶层声明（JSON 模板写法）：

```json
{
  "code": "order_flow",
  "start_on_message": [
    {
      "name": "order_created",
      "start_user": "'u_sys'",
      "input_mappings": {"order_id": "payload.order_id", "amount": "payload.amount"},
      "business_key": "payload.order_id"
    }
  ],
  "nodes": [ ... ], "flows": [ ... ]
}
```

声明里的表达式都在**消息上下文**（`payload.*` + `now`）求值——此刻实例还不存在：
`input_mappings` 把载荷映射成启动变量（实测 `order_id`/`amount` 落进变量）；
`start_user` 是发起人（缺省合成 `message:order_created`）；`business_key` 进实例
业务键；`correlation_key` 配了就要求发布的消息带相同关联键才启动（防串单）。

发布即生效（定义 published，订阅就活着），不用额外注册：

```python
engine.messages.publish_message("order_created",
                                payload={"order_id": "A001", "amount": 99})
# -> 新实例自动创建，start_user=u_sys，变量里有了 order_id/amount
```

**载荷缺键的处置**：声明里的表达式在消息上下文求值，载荷少了引用的键会抛
`ProcedoError`——按 **publish 技术故障**处理（不是静默不启动）。外部发布方应
先校验载荷形状再发布；REST/MCP 的错误通道会如实回传该错误。

## 子流程（call_activity）

把一段可复用的流程（比如「合规检查」）独立定义，主流程里调用：

```json
{ "code": "sub_check", "name": "合规子流程", "kind": "call_activity",
  "process_code": "compliance_check",
  "input_mappings": {"amount": "amount"},
  "output_mappings": {"compliance_result": "compliance_result"} }
```

- `process_code` 指向被调定义；`binding` 缺省 `latest`（每次解析最新已发布版本）；
  `deployment` 只是部署期校验加严（部署父时子必须已发布，L3 ERROR）——
  **binding 不锁运行期版本**，进入节点时仍解析最新 published；
- `input_mappings`：进入子流程时求值（**父上下文**），结果注入子实例变量；
- `output_mappings`：子流程完成时回传（**子上下文**），结果写回父实例变量
  （只在「等」的时候有意义，见下）；
- 子实例挂起（suspended）会阻塞父侧等待；子被取消 / 终止算已结算，父节点照常完成
  （输出映射缺键得 None）——「驳回」是子流程内部语义，与父无涉。

**父等不等、子绑不绑父树**——两个开关，各管一件事：

| 字段 | 缺省 | 含义 |
|---|---|---|
| `wait_for_completion` | `true` | 父节点等全部子实例**结算**才推进。设 `false`＝**发起即走**：子实例一建出来父就继续往下走，不等结果、也不回传（`output_mappings` 不能配，配了发布报错） |
| `independent` | `false` | 父被终止 / 取消 / 撤回时子实例是否一并结算。设 `true`＝**独立**：子不跟父死，继续自己的生命周期，跑完无人收口（靠 `parent_id` 可查、有自己的事件与故障单） |

四种组合三种合法（可复用子流程两属性模型）：

| 等不等 | 独立 | 效果 |
|---|---|---|
| 等 | 绑树（缺省） | 经典同步调用：父等子，父死子死 |
| 等 | 独立 | 父等子办完；但父被终止 / 撤回时子照跑（父撤回重建会**再起一个**子实例，旧的那个还在跑——要重跑语义干净就别选独立） |
| 不等 | 独立 | 发起即走、子自生自灭（通知 / 催办类） |
| 不等 | 绑树 | **非法，发布报错**——父会很快走完并把刚发起的子实例一并取消，「不等」只有配「独立」才自洽 |

独立 + 多实例「提前收工」（`multi_instance.completion`）也非法：提前收工会砍掉你
要求独立的子实例，两条语义没有「都对」的解释。多实例 + 不等合法：N 个子实例各
自跑，父立即继续。

「等」的判据是**结算＝子实例落任一终态**：完成、终止、取消都算——管理员把一个
绑树子实例的故障单按 `cancel` 处置（子实例落 cancelled）同样会放行父令牌，父流程
当它已结算继续往下走（取消的子不回传输出，`output_mappings` 缺键得 None）。想
「砍子＝砍父」，直接终止 / 取消父实例走级联，别拿故障单 `cancel` 当砍树入口。

子实例带 `parent_id` 可回溯父实例——**不论是否独立，归属永不断链**；父侧要知道
子实例 id，看 `sub_process_started` 事件载荷（级联终止时子先父后落终态，见第 7 章
terminate）。

调用令牌被取消时——撤回、驳回、竞速落败、故障跳过、管理员取消或挪动令牌、实例
完成时收尾在途分支——在办的子实例**连带置 `cancelled`**（子侧 `process_cancelled`
的 `reason` 为 `parent_token_cancelled:<取消原因>`）；管理员强制完成父实例同理。
**独立子实例不在此列**：以上任何一条路径都不碰它。多实例「提前收工」是例外：只
终止 running 的子，暂停/挂起的子不动。

### 多实例子流程：每人一个子实例（或每条数据一个）

`multi_instance` 把一次调用展开成**多个子实例**——审批场景的「给每个部门
各自走一遍检查」：

```python
.node(
    "fan_out", kind="call_activity", name="逐人合规检查",
    process_code="compliance_check",
    multi_instance={
        "subjects": ["'u_p1'", "'u_p2'", "'u_p3'"],          # 取人表达式，每人一子实例
        "completion": "child_failed >= 1 || child_completed == child_total",
    },
)
```

- `subjects`：取人表达式列表（第 5 章词汇全可用）；输入映射按子求值时注入
  `subject`（第 k 个主体），比如 `input_mappings={"dept": "subject"}` 就是
  每个子实例拿自己的切片；
- `completion`：提前收工完成公式，上下文是三计数——`child_total`（计划展开的子实例总数）、
  `child_completed`、`child_failed`。**这三个计数看的是子实例的生命周期状态 `state`，不是业务 `result.outcome`**：
  - `child_completed` 数的是 `state == "completed"` 的子实例数——只要子流程走到了 `end` 节点就算，**哪怕子流程那个 `end`
    写了 `outcome: "failure"`（业务审批没通过）也照样计入 `child_completed`**！
  - `child_failed` 数的是 `state` 为 `terminated`（终止）/`cancelled`（取消）/`failed` 的子实例数——名字虽叫 failed，
    **被取消的子实例也会算进去**。
  公式为真即**提前收工**：引擎把剩余还在 `running` 的子实例级联收尾，状态置为 **`cancelled`**（取消，代码
  `_terminate_running_children` 里 `end_status=cancelled`）；`paused`/`suspended` 的子实例不会被提前收工碰到。
  因此上例 `child_failed >= 1 || child_completed == child_total` 的实际含义是「只要有子实例被终止/取消就立刻收工，
  否则所有子实例都走到终点即收工」，**它判断不出子流程终点 `outcome: "failure"` 的业务否决**——业务通过与否要查子实例结果或业务字段。

**默认 `all` 汇聚什么时候放行**：不配 `completion`（或写 `"all"`）时，引擎按「子实例是否已结算」判断，
而源码明确规定**只有终态（`completed`/`cancelled`/`terminated` 等）才算已结算**，`running` / `paused`（暂停）/
`suspended`（故障挂起）一律算未结算。所以某个子实例被暂停或故障挂起时，父流程会一直等它修好恢复，
不会把暂停当成「办完了」。`cancelled` / `failed` 状态的子实例也算已结算（不会卡死父流程），汇聚回传时其映射缺键位置补 `null`。
如果你希望「子流程业务被拒」也能区分对待，最稳妥的是在子流程里把不同结局走到不同 `end`（写不同 `outcome` / `response_code`）
并通过 `output_mappings` 回传明确字段给父流程，不要靠 `child_failed` 猜业务否决。

实测：三个 subject 展开**三个子实例**，各自的待办办完，父实例自动 completed。

聚合回传是 `output_mode="collect"`（缺省）：输出映射的值收集成**按迭代序对齐**
的列表（第 1 个子实例的值落列表第 0 位，失败位补 null）——多实例下 `merge`
式回传会互相覆盖，validator 直接拦（配了 merge + 多实例是设计错误）。

**按数据展开（`items`）**：清单长度不固定、每一条都要走同一套步骤（可含审批/等待）时，
把「一串数据」交给 `items`——每条数据开一个子流程，输入映射里用 `item`（当前这一条）和
`index`（第几条，从 0 起，与结果列表下标一致）：

```python
.node(
    "each_asset", kind="call_activity", name="逐项资产确认",
    process_code="asset_confirm",
    multi_instance={"items": ["assets"]},              # assets 有几项就开几个子流程
    input_mappings={"asset": "item", "seq": "index"},  # 每子拿自己那一条 + 序号
    output_mappings={"receipts": "asset.code"},        # 结果按条目顺序收回成列表
)
```

子定义里就能用 `asset.keeper` 这种字段选择（`asset` 声明成 `type: "object"`）。
数据不去重（两条一样的明细就是两项）；空数组＝节点立即完成；求值结果不是数组、条数超
`EngineConfig.max_participants`、或子流程启动即出错之后 ＝技术故障（挂起 + 故障单，绝不截断）；
某一条子流程中途出错其余照跑，汇聚时失败位保持 null。`items` 与 `subjects` 二选一，
两种展开的按子词不能交叉用（按人只有 `subject`，按数据只有 `item`/`index`，发布期就拦）。

## 本章小结

- 消息三路：`publish_message`（发布+缓冲）、`correlate_message`（同步签收不缓冲）、
  `signal`（广播）；关联键防串单。
- wait 三模式：等消息 / 等时长 / 竞速；`wait.result` 只在直接出边可用；
  载荷可全量合并或显式映射进变量。
- `start_on_message` 让上游消息直接发起实例，声明即生效。
- 子流程 `call_activity` 经 input/output 映射传数据；多实例展开每人一子实例（或按 `items`
  每条数据一个），`completion` 三计数公式决定提前收工时机。

下一章讲怎么「看」：事件消费、路由审计、轨迹与 Job。
