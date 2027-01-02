# 06 办理任务

本章讲任务（待办）的完整动作面：查询与认领、办结与驳回、会签与加签、三种不占票的
协作（协办 / 咨询 / 传阅）、超时动作。审批业务的日常几乎都在这一章里。

先认识一个贴心字段：每个 `TaskInfo` 自带 **`available_actions`**——服务端按任务的
实例态 × 状态 × 类型 × 认领态算好的「现在能对它做什么」，前端与 AI 拿到任务就知道能干什么，
不必自己拼规则：

```text
待办任务 available_actions（实测，认领回来的候选任务）:
['complete', 'reject', 'transfer', 'assist', 'add_countersigner', 'consult', 'unclaim']
```

直派任务没有候选池，列表不含 `unclaim`——动作表只列现在能做的动作。

表与入口守卫同一判据：实例处于冻结态（`paused` 暂停 / `suspended` 挂起）时，
该实例待办的动作表收敛为空集——照表渲染按钮不会出现「点了必报错」的情况；
恢复（resume / 故障修复）后动作照常回来。

所有办理动作都带 `actor`（办理人）——引擎的归因铁律，每个动作落已办、发事件都靠它。

## 查询与认领

```python
engine.task.get_task(task_id)                            # 单条
engine.task.list_tasks(instance_id=iid)                  # 实例的全部待办
engine.task.list_tasks(assignee="u_manager")             # 某人的待办
engine.task.list_tasks(candidate="u_fin1")               # 我可认领的候选（见第 5 章）
engine.task.list_tasks(assignee="")                      # 还没被认领的池内任务
```

候选池任务的认领与退回（第 5 章演示过，这里补齐）：

```python
engine.task.claim(task_id, "u_fin1")     # 认领：assignee 变为认领人
engine.task.unclaim(task_id, "u_fin1")   # 退回池子：assignee 清空，别人可再认领
```

注意：`unclaim` 当前按**原字符串**核对认领人——若 `claim(task_id, "user:u1")` 认领后传 `"u1"`
退回会报任务不可取消认领（认领时却是互认匹配的）。人 id 请统一用裸 id（如 `"u1"`），不要混写
`user:` 前缀；全库 `person_key` 归一已列入 backlog（spec §5.4）。

传阅件单独查：`engine.task.list_cc_tasks(recipient="u_zhang")`，读过的标记
`engine.task.mark_cc_read(cc_id, user)`。实例暂停或挂起期间不能标记（冻结态拒绝所有动作，包括传阅件的已读）。

## 办结与驳回

### complete：同意并推进

```python
result = engine.task.complete(task_id, actor="u_manager",
                              comment="同意", variables={"approved": True})
```

`comment` 是办理意见（进事件与已办）；`variables` 顺带写流程变量（经过 input 契约
校验）。返回 `TaskCompleteResult`：`instance_state`（推进后的实例状态）和
`next_tasks`（实例**当前的全部**待办——并行分支场景会包含其他分支的既有待办，
不只是本次推进新建的）。

### reject：否决并回退

```python
engine.task.reject(task_id, actor="u_bob", comment="材料需补充",
                   target="manager")     # target 缺省用节点定义的 reject_target
```

驳回不是「结束流程」，而是**回退**：否决当前节点（`disapprove_count + 1`，单人或达到会签 `disapprove_exit` 后触发回退；
未达否决门槛的多人节点里，一张 `reject` 票只归档一张否决票、节点继续等其余票），流程退到目标节点。
目标节点的解析顺序是：**本次调用显式传的 `target` > 节点配置的 `reject_target` > 当前令牌的来源节点
`token.source_activity_code`**；三者都没有（例如管理员手动激活的令牌）会抛 `TaskNotAvailableError` 干净拒绝，
不会把实例挂起成技术故障。

几个实测/源码边界要知道：

- **并行场景驳回归零**：一旦真正触发驳回回退，引擎会**取消整张实例内除本令牌外的所有未完成令牌**（含并行兄弟分支的待办），
  再激活目标节点。所以并行分支里的节点请谨慎配置 `reject` 动作。
- **目标节点校验以「存在」和 `wait` 限制为主**：图纸上的 `reject_target` 若指向不存在的 code 会报
  `user_task.reject_target.missing`；指向 `wait` 节点会被 `wait.reject_target`（ERROR）拦下。代码层面并**没有**
  强制 `target` 必须是「前序用户节点」——如果你把 `reject_target` 指到一个条件分支节点（`branch`），引擎会按当前变量
  重新求值分支条件。实际项目请把回退目标指到明确的前序 `user_task`，避免歧义（分支重评口径已列入语义复核清单）。
- **复活回谁手里**：回退目标若是曾经办过的人机节点，新待办圈定「目标节点最近一轮参与表决的办理人」
  （转办算被转办人；协办/咨询/自动通过不算），找不到上一轮名单才按定义重新求值取人——所以多轮驳回名单不会越滚越大。
- 达到否决出口后，本节点其他还没办完的待办按 `auto_pass` 归档（原因 `node_rejected`），并执行声明式 `on_exit` 钩子。

修改后再走一遍，就是「驳回 → 重提」的日常形态：

一个实测的完整轮回（会签节点带 `reject_target="manager"`）：

```text
u_bob 在总监会签里 reject（disapprove_exit: task.disapprove_count >= 1 一票否决）
  -> 经理节点出现新待办（u_manager 重新要办）
  -> u_manager 修改后重新 complete
  -> 再入会签，全员通过
已办历史里 u_manager 有两行——两轮各一行，时间线完整可审计
```

**驳回复活名单圈定「最近一轮」**：会签被驳回后重新提交，只有最近一轮参与过的人
再进名单——多轮驳回不会让名单越滚越大（与多数引擎「重入全量重解析」的刻意差异，
spec §5.1 有论证）。

## 转办与撤回

### transfer：改派

```python
engine.task.transfer(task_id, to_user="u_backup", actor="u_manager", comment="休假代办")
```

把任务改派给别人办——**票随人走**：转办人不算已参与表决，被转办人办了才算这一票
（多问一次人，好过替人投一票）。原任务归档为 transfer，新任务行的办理人是被转办人。
转办目标不能为空，也不能是当前办理人本人；也不能转给同一轮同一节点上正在办或已投过票的人
（会签「一席一人」——否则一人持两票）。超时策略的系统改派（`reassign`）不受此限。

### withdraw：撤回

```python
engine.task.withdraw(task_id, actor="u_a", comment="填错了")
```

> **特别提醒：撤回是流程中的非直线路径，不是业务审批的常规直线推进。**
> 它会触发**重跑**并可能重复外部副作用（二次付款、重复推送、重新调接口、重发传阅件）。
> 把撤回能力开放给终端用户前，业务方必须明确：外部调用幂等键、补偿策略、以及对「流程图
> 看似只走一遍、实际执行两遍」的审计呈现方式。不要把「撤回」当成 `reject` 驳回的别名——
> 未办理到该节点的人不能撤回到该节点，只能走驳回。

办结之后反悔，已办理的人可以收回自己那一次「同意」，流程回到自己的节点重新办：

- **仅限本人 `approval + agree`**：咨询意见、协办交回、驳回票（reject）不可撤回；
  只有实际办理过且投了同意的人能撤（`person_key` 兼容 `user:` 前缀），业务权限仍归宿主。
  系统节点（`service_task` / `call_activity`）本身没有「人点击撤回」入口，只在上游撤回时
  接收影响信号。
- **一票一撤、追加留痕（append-only）**：撤回不修改原 `agree` 历史行，而是追加一条
  独立的 `outcome="withdrawn"` 历史行（`task_id` 指向原任务，关联原历史行 id），并发
  `task_withdrawn` 事件。有效表决统计与 `prev_task` 会排除已撤回的票；用户查询历史时间线
  能按顺序看到「同意 → 撤回 → 重新同意 → 再次撤回」全过程。同一原票只能撤一次；
  重新办理产生新票后仍可再次撤回。
- **重跑语义（下游不跳过重做）**：引擎不再因下游已有进展而拒绝撤回（`replay_safe` 已弃用，
  不再拦截）。撤回时取消下游在途未完令牌；下游已完结令牌保留作历史，但流程再次走到这些
  节点时会**正常重跑**。并行兄弟分支不在本节点下游盆内，不受影响；在途 `call_activity`
  被取消时其子实例树照常级联取消。变量快照不回滚，重跑读取当前实例变量。
- **等待节点按轮次防重**：重走进入等待节点时会新建订阅；旧轮次留下的订阅会被置为
  `superseded`（保留审计行、不再参与 `message_id` 防重，也不会把新消息当旧重复回放），
  因此旧轮次已消费过的 `message_id` 在新一轮仍然能正常唤醒订阅。正常完成的 `matched`
  订阅在未撤回前依然按 `message_id` 防重；消息启动定格不受人工撤回作废。
- **撤销钩子尽力通知，失败不回滚撤回**：自定义行为可覆写 `on_withdraw(ctx, reason)`
  （源节点收 `"source_withdrawn"`，受影响下游收 `"upstream_withdrawn"`）。钩子抛错（哪怕
  已经发出外部请求或执行了 SQL 后失败）不会撤销本次撤回——引擎在保存点内回滚该钩子的
  库内修改和事件缓冲，然后写一条 `node_withdrawal_failed` 事件（带节点、令牌、错误详情），
  并继续重建源节点。官方推荐用 outbox 消费者订阅事件做异步幂等补偿；若选择在钩子里直接
  调外部系统，则按 best-effort 处理。模拟实例不会调用 `on_withdraw`。

节点重建方式按行为契约执行：

- 普通单人节点：原令牌已完结则新建令牌重建本人待办；多人先后撤回普通节点时，后撤回的人
  仍可并入同一张重建令牌（不占两路）。实例已暂停/挂起或已终态时不可撤回。
- **并行会签（含阈值出口）**：节点已完结后撤回时，重建令牌**继承原轮计数基数**
  （应办数不变、同意数减一），只给撤回人补一张待办——其余人的票保持有效、不重办。
  因此「3 人会签、2 人同意即通过」通过后撤一票，撤回人重投即可再次达成 2 票，
  不会出现「只剩一个人重投、永远凑不够门槛」的卡死。多人先后撤回同一轮时并入同一张
  重建令牌，分母不随撤回人数膨胀。原令牌尚未完结时仍是同令牌减一票，其他待办不受影响。
- **串行会签**：允许撤回（包括末位办完后节点已离开的情况）。以席位快照 `serial_roster`
  计算从撤回人起的后缀（例如 A、B、C 已办，B 撤回），取消原令牌后**新建令牌**，从后缀
  第一棒（B）开始重办，其后已办者（C）依次重办，上游已办者（A）不重办。存量没有
  `serial_roster` 快照的在途令牌会按已办历史与当前名单惰性回填。转办和加签会同步维护席位快照。
- **外部副作用与传阅**：传阅件已发出的不会删除，重做时会再发一次；服务节点的 handler、
  外部 HTTP/RPC 等也同理——业务侧必须用幂等键和补偿机制兜住非直线路径。

## 会签与加签

### 会签：multi_instance

会签 = 多人参与的审批节点。图纸写法：

```python
.user_task(
    "directors", "总监会签",
    assignees=["'u_alice'", "'u_bob'"],
    multi_instance=MultiInstance(
        mode="parallel",                                        # 或 sequential
        approve_exit="task.approve_count >= task.item_count",   # 通过口径
        disapprove_exit="task.disapprove_count >= 1",           # 否决口径
    ),
)
```

- `mode="parallel"`：全员同时有待办（并签）；`mode="sequential"`：逐人依次办
  （串行会签——前一人办完才有下一人的待办）。
- **出口是 CEL 布尔公式**，上下文注入 `task` 三计数：
  - `task.item_count`：应办人数
  - `task.approve_count`：同意票数
  - `task.disapprove_count`：否决票数
- 缺省（不写公式）＝该侧全票：`approve_exit` 缺省全员同意才过、
  `disapprove_exit` 缺省全员否决才驳。

常用口径速查：

```text
全票通过          task.approve_count >= task.item_count
一票否决          task.disapprove_count >= 1
过半数（严格）     task.approve_count * 2 > task.item_count
三分之二及以上     task.approve_count * 3 >= task.item_count * 2
至少 51%          task.approve_count * 100 >= task.item_count * 51
```

整数乘法写法是刻意的：百分比语义用乘法精确等价（ceil），不引入浮点误差。
「过半」用 `* 2 >` 的精确式——`* 100 >= * 51` 在分母超过 100 时会与严格过半
出现一票之差（200 人 101 票严格过半成立、51% 式不成立）。
注：否决侧写 `task.disapprove_count >= 1`（一票否决）会触发设计期提醒
`exit.bare_threshold`（该规则本意防同意侧裸人数门槛超过实际人数），属提醒级 WARNING，
发布只拦 ERROR；`procedo validate` 裸 CLI 会把 WARNING 也判为退出码 1，正式校验用装配好
组织目录与函数注册表的引擎跑 `engine.repository.assert_deployable` / `pre_deploy_issues`。
全员的票办完而两侧出口都没达成时（比如绝对门槛没够但没人否决），节点**挂起 +
故障单**兜底（第 7 章），不会静默卡死。
否决口径也可以写成变量驱动（如 `amount >= 1000` 即否决）；这种条件在**进入节点时就成立**时，
与驳回同等处理——退回 `reject_target` 指向的节点，不会「标记了否决却沿正常出线继续走」。

### add_countersigner：加签

```python
engine.task.add_countersigner(task_id, ["u_cfo"], actor="u_bob", comment="金额大，加财务总监")
```

办理中途临时拉人进来一起签——**加签的人各占一票**（进三计数，`item_count`
加一）。门槛怎么跟着变，取决于出口公式怎么写：相对式（全票
`approve_count >= item_count`、比例式）分母变大，加签人是**必要票**——他不投，
全票就到不了；绝对式（如 `>= 3`）门槛不变，原席位凑够票节点就退出，还没投的
加签人被自动通过归档（`outcome=auto_pass`）——**加签不等于必审**。想让加签人
必须表态，用相对式出口；只想要意见、不想改票权，用下一节的 consult。有委托
的会签在创建时已做「委托替换 + 去重」，加签算分母走同一口径，不会虚高。

## 三种「不占票」的协作

会签是「加人加票」，这三种是「加人不加票」——各自语义不同，别混用：

| 动作 | 谁触发 | 语义 | 主任务受影响吗 |
|---|---|---|---|
| `assist` 协办 | 办理人 | 派生协办任务给助手，帮着准备材料；助手交回（`complete_assist`）即收口 | 不影响办理 |
| `consult` 咨询 | 办理人 | 派生意见任务给专家，**主任务软挂起**——意见全收回前主任务什么都不能办；意见带 agree/reject 立场但**不计票** | 挂起到意见交回 |
| `cc_task` 传阅 | 图纸定义 | 进入传阅节点时给收件人每人一条传阅件，随即推进 | 完全不阻塞 |

```python
assist_tasks = engine.task.assist(task_id, ["u_helper"], actor="u_manager")
engine.task.complete_assist(assist_tasks[0].id, actor="u_helper", comment="材料已核")

consult_tasks = engine.task.consult(task_id, ["u_lawyer"], actor="u_manager", comment="请法务看一下合规风险")
engine.task.complete_consult(consult_tasks[0].id, actor="u_lawyer",
                             opinion="agree", comment="合同主体已核对，无合规风险")
# 意见交回后主任务自动解禁，由原办理人 u_manager 正常 complete
```

**`complete_consult` 参数最容易填错**：第 3 个参数 `opinion` 是一个**立场枚举**，源码硬校验只能是 `"agree"` 或 `"reject"`，
填别的字符串直接抛 `TaskNotAvailableError`；它会被写进咨询已办行的 `outcome` 字段（所以统计咨询意见用 `outcome` 过滤）。
具体的意见正文写在第 4 个参数 **`comment`** 里，不是把意见文字塞进 `opinion`。

咨询的「软挂起」是给「先收集意见、原办理人最后拍板」的两轮形态用的：咨询期间
主任务的 complete / reject / transfer 全被拦（**协办交回与咨询意见交回不受影响**），
实现上**不新增一种任务 state**，而是守卫在「同根任务链（`root_task_id` 或原 task.id 相同）下还有 `ready` 状态的 consult 任务」时拦截动作。

**咨询期间超时时钟怎么算（与日常直觉不同，务必看清）**：
主任务的 `deadline` 计时和 `due_at` **不会**因发起咨询而往后顺延，到点 Job 照常触发；但超时策略在真正执行
`auto_approve` / `auto_reject` / `reassign` / `escalate` 之前若撞见主任务正在咨询中（内部抛 `TaskNotAvailableError`），
会把该超时 Job **保持为 `scheduled` 待执行**、打上 `result_payload.deferred = "consult_open"` 标记（定时器行不会被消费掉）。
等所有咨询意见交回、主任务解禁后，**下一轮 `engine.jobs.tick()`** 就会立刻执行这次超时动作（不重新从交回时开始计时）。
所以：「发起咨询期间不会被人抢跑审批或改派，但咨询一旦结束，超时动作可能马上补刀」。
> 语义提示：这一「推迟触发而非顺延 due_at」的行为是当前代码实现，已列入语义复核待拍板项；如果业务要求
> 咨询期间绝对不因时限兜底而自动通过，请在宿主业务规则里约束咨询发起时机，别只靠 `auto_approve` 兜底。

## 超时

人工节点可以配超时动作列表（`deadlines`，同节点上限 8 条，按时间排序逐条触发）：

```python
.user_task(
    "manager", "经理审批",
    assignee="'u_manager'",
    reject_target="apply",
    deadlines=[
        {"after_minutes": 25, "action": "notify"},          # 预警
        {"after_minutes": 30, "action": "auto_reject"},     # 到点自动驳回
    ],
)
```

（`deadlines` 用普通 dict 写；`TaskDeadline` 不是公开门面符号，别从内核深路径 import。）

五种动作：

| action | 到点做什么 | 附带字段 |
|---|---|---|
| `notify` | 发 `timeout_warned` 事件（提醒谁的活到期了） | — |
| `reassign` | 改派给目标人 | `reassign_to`（CEL，`task.*` 可用，**必填**——缺失设计期 ERROR） |
| `escalate` | 升级给上级处理 | `escalate_to`（CEL，**必填**——引擎不内置「上级」概念，科层组织写 `manager_of(task.assignee)`） |
| `auto_approve` | 自动替他同意 | — |
| `auto_reject` | 自动替他否决（走驳回回退） | — |

计时从**进入节点**起算，自然分钟。谁来「到点」？**超时 Job**。引擎把每条 deadline
排成定时任务，需要有人调 `engine.jobs.tick()` 执行到期的——三种驱动方式：

串行会签节点：时限随席位走——手动办结后下一棒沿用同一时限窗口；超时自动通过（`auto_approve`）
触发的换棒，下一棒重新起一份同等时限窗口。

```python
engine.jobs.tick()                     # 手动推一把（测试 / 外部定时器）
engine.jobs.tick(limit=200)            # 封顶单轮：积压时余量留给下一轮
engine.jobs.start(interval_seconds=30) # 引擎内置定时线程（REST 独立进程缺省开；
                                       # 设计器 web 进程缺省关，PROCEDO_JOBS=on 才开）
```

```bash
uv run procedo tick                    # 独立 CLI worker（多副本部署用这个）
uv run procedo tick --limit 200        # 同上，封顶单轮
```

到期 Job 按 `(run_at, id)` 排序执行——同一时刻到期的（并行/会签任务的 due
相同是常态）次序确定，积压重跑可复现。

测试里配假时钟可以确定性验证超时（实测）：

```python
engine = ProcessEngine(EngineConfig(now=clock))   # clock.advance_minutes(31)
iid = engine.runtime.start_process("deadline_demo", start_user="u_zhang")
# ... 发起人提交，经理待办出现 ...
clock.advance_minutes(31)
engine.jobs.tick()      # 触发 auto_reject：经理待办消失，发起人（reject_target=apply）重新待办
```

## 本章小结

- `available_actions` 服务端告诉你能做什么；一切动作带 `actor`。
- `complete` 推进（返回 `next_tasks`）；`reject` 回退到 `reject_target` 重新生成待办，
  复活名单圈定最近一轮。
- `transfer` 票随人走；`withdraw` 一票一撤 + 追加 withdrawn 行 + 下游重跑（非直线路径）。
- 会签 = `multi_instance` + 三计数出口公式；加签各占一票；协办 / 咨询 / 传阅不占票，
  咨询会软挂起主任务。
- 超时五动作由 `tick` 驱动；`escalate_to` 必填表达式（组织模型归宿主）。

下一章讲实例层面的管理：暂停终止、变量读写、故障处理与模拟试跑。
