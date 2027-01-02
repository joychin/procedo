# 02 核心概念

这一章不讲冷门参数，只用日常语言把引擎里最重要的东西串起来：图纸、实例、令牌、任务、已办、变量、事件和时钟。理解这几个词，后面查任何一章都会顺。

## 图纸与实例

- **流程定义（ProcessDefinition）是图纸**：一张由节点、连线和条件组成的有向图，规定一件事要经过哪些环节、什么条件下走哪条路、每一步找谁办。图纸用 `deploy` 发布进引擎后**不能原地修改**，想改只能发一个新版本。
- **流程实例（instance）是照着图纸跑的一笔具体业务**：比如张三今天提的这张报销单。一份已发布图纸可以发起无数笔实例，彼此互不影响。

**快照**把两者连起来：每次发起时，引擎会把当时那版图纸完整复制一份存到实例里。所以之后就算发布了 v2、v3，已经在跑的老实例仍然按它发起时的图纸走完；新发起的单子自动用新版本，不用等老单子清零。

图纸版本用 `code + major + revision` 定位。版本号在 `deploy` 时自动判定，手填会被覆盖：

- 一般性修改只把 `revision` 加一：比如改办理人表达式、改条件公式、改显示文案（只要没有改动节点的入边集合）。
- 破坏性变更会把 `major` 加一、`revision` 归 1：比如删节点、改节点类型、改动任意节点的**入边集合**（往中间插一个节点也会同时改它前后两个节点的入边）、收紧输入契约 `input` 的必填或类型限制、改动 `variables` 里 `searchable` 字段集合等。

`deploy` 返回的判定报告（`VersionVerdict`）会写清这次升的是 major 还是 revision、命中了哪条规则。完整规则见[第 4 章](04-publishing.md)。

## 节点与令牌

图纸上的每个方框是**节点（node）**。内置共 9 种类型：`start`（开始）、`end`（结束）、`user_task`（人工审批）、`service_task`（系统动作）、`branch`（条件分支）、`cc_task`（传阅）、`call_activity`（子流程）、`wait`（等待）、`assign`（变量赋值），第 3 章逐个细讲。

**令牌（token）是「当前走到哪」的标记**，可以想成棋盘上的棋子：

- 发起实例时，引擎放一枚令牌在 start 节点，流程开跑；
- 令牌到一个节点，就触发该节点的行为：人工节点生成待办，系统节点执行动作，等待节点登记消息订阅；
- 节点办完，引擎计算它的出边条件，令牌沿选中的连线走到下一个节点；
- 到达 `end` 节点，实例完成。`end` 的默认汇聚策略是 `any`（`advance_policy="any"`）：第一支令牌到达就把整单办完，其他还在路上的分支令牌一并取消。如果希望所有并行分支都走到同一个结束点再完结，给这个 `end` 配 `advance_policy: "all"`。

**并行分流不需要专门的并行网关**：任何一个节点只要有多条无条件出边，令牌就会沿每条边各分出一路。**汇聚规则写在目标节点上**（`advance_policy`），不是写在连线上：

- `any`：任意一条入边来人就激活；同批到达的其他分支会按竞速规则取消。
- `all`：所有入边都到达后才激活（标准的并行汇合）。多实例、人工节点的多入边细节见第 3、6 章。

令牌在库里实际只会写入三种状态：`unfinished`（在途）→ `finished`（正常办完过站）或 `cancelled`（被竞速取消、被终止/取消，或被撤回取消）。撤回不会把旧令牌改回运行态，而是取消相关令牌后按重跑规则重建。枚举里还保留了 `revoked` 和 `failed` 两个值，但**当前代码没有任何地方把它们写进令牌行**——你在运行数据里看到的只会是前三种。查令牌历史用 `engine.history.tokens(instance_id)`。

## 任务与已办

**任务（task）** 是人工节点生成的一张待办：挂在哪个实例、哪个节点、交给谁办、优先级和到期时间是什么。第 6 章讲的认领、办结、驳回、转办、加签都作用在任务上。

**已办（TaskHistory）** 是任务的归档记录，有两条铁律：

1. **只追加，不改原行**。任务办结、驳回、取消或转办时，引擎写一条归档记录（`outcome` 如 `agree` / `reject` / `transfer` / `assist` 等，并带 `acted_by` 实际操作人）；撤回同意票时也是**再追加一条 `outcome="withdrawn"` 的记录**，原来的 `agree` 行保持原样。
2. **驳回或重跑会生成新的待办行**，而不是把旧已办行改回「未完成」。重新生成的任务/令牌用 `cause_token_id` 等字段保留来路。所以要统计「某人一共办过几次」，数已办行；要知道「现在还有谁没办」，查任务表。

## 变量

**流程变量**是流转过程中要用的业务数据：金额、申请类型、审批意见、路由标志等。它们来自这些地方：

- 发起时通过 `start_process(..., variables={...})` 传入；
- 办理任务时顺带写入（`complete` / `reject` 的 `variables`）；
- `assign` 节点、`output_mappings`（子流程/等待节点输出映射）计算写入；
- 系统动作 handler 或钩子里修改（`ctx.variables.update(...)`，随当前命令一起提交或回滚）；
- 管理员或外部系统通过 `runtime.update_variables` 受控修改。

变量主要给表达式消费：连线条件拿它决定走哪条路，取人表达式拿它找人。`variables` 声明表（名字、类型 `string/number/boolean/list/object`、`searchable` 是否可检索）主要服务设计期变量名检查、`update_variables` 的类型/白名单校验和设计器表单；它**不会像 JSON Schema 那样自动拒绝运行时传入的所有不符类型**——强制输入类型校验要靠顶层 `input` JSON Schema（第 3 章）。`start_process` 默认还允许带 `input` 未列出的额外字段（除非 `input` 里设了 `additionalProperties: false`），而 `update_variables` 有严格键白名单、类型检查和单次 256KB 上限（第 7 章）。外部受控改值每次都会写**变量血缘**（`variable_history`），记下改前、改后、谁改的。

注意：所有写变量的入口都不许写 13 个**保留标识符**（如 `initiator`、`now`、`task`、`prev_task`、`instance` 等），因为同名变量会盖住引擎注入的事实。

## 事件与 outbox

**outbox 事件表是引擎向外发异步通知的标准通道**（直接同步调用 Python API 当然也能拿返回值，但跨系统解耦靠 outbox）。引擎不在事务里主动推 HTTP 回调给业务系统；有意义的事情发生时——实例启动、节点进出、任务创建/办结、超时触发、故障产生——引擎在**同一个数据库事务**里往 outbox 表写一行事件。你的应用按顺序拉这表消费，业务库和流程库不会因为网络推送失败而各走各的。

两个关键承诺：

- **至少一次投递**：引擎保证事件落库不丢，但多副本同时消费时没有全局互斥锁，同一条事件可能投多次。消费端**必须按事件 `id` 去重**（自带的 `IdempotentSink` 只覆盖进程内内存窗口，跨重启去重要用业务库唯一键等持久手段）。配合幂等消费，可以做到业务上的「恰好处理一次」效果。
- **稳定全序**：事件按 `(occurred_at, id)` 排序，先发生的事排前面，回放时间线不会乱跳。

引擎自己产生的事件名全集在 `DomainEvent` 枚举里，共 **48 个成员**。自定义节点代码里发出的自定义事件名不受枚举限制，但建议你也用固定命名并带幂等键。事件写入粒度由 `EngineConfig.history_level` 控制：`full`（默认全记）/ `audit`（目前同 full 全记）/ `activity`（只记 `process_` / `node_` / `incident_` 开头的事件，任务级与消息级事件不记）/ `none`（不写 outbox 事件）。若宿主靠 `process_completed` 事件回写业务单据状态，就不能选 `none` 或 `activity`（`process_completed` 虽在 process_ 前缀内，但任务级回写会丢）。

## 时钟

引擎内部所有「现在几点」都走统一时钟 `EngineConfig.now`（默认系统时间），并统一存为**不带时区后缀的 UTC 时间（naive UTC）**。超时计算、到期判定、事件时间戳和公式里的 `now` 都用它。测试时给 `now` 传一个可手动拨快的函数（假时钟），就能立刻验证「30 分钟未审批后自动改派」，不用真等半小时。注意假时钟只影响引擎读时间；数据库和系统定时调度仍需有人触发 `engine.jobs.tick()` 才会真正执行超时动作。

## 业务失败与技术故障（故障单）

引擎故意把两类问题分开：

- **业务失败或业务拒绝**：比如输入数据不符合 `input` 契约、办理人点了「不同意」走驳回路径。这类情况不会生成故障单（契约拒收会直接回滚当前命令并抛 `InputContractError`，人工任务仍留在原地可修改后重交）。
- **技术故障**：比如 handler 代码抛异常、条件公式除零报错、取人表达式算出 0 人或单人位算出多人。引擎会把相关实例标记为 **`suspended`（故障挂起）**、写一张 **故障单（incident）**，并抛出 `EngineExecutionError` 给当前调用方（故障挂起和故障单在独立事务里落库，不受命令回滚影响）。随后运维或管理员修好后，用 `resolve_incident` 的五个动作之一处置：
  - `resume`：把 `suspended` 实例恢复为 `running`；
  - `retry`：先把该实例所有 `dead_letter` 定时/死信 Job 重置为待执行，再按 `resume` 恢复实例（**不会**自动重跑已回滚的同步 handler，详见第 7 章实测）；
  - `skip`：跳过故障节点往后推进（会取消相关未完待办，慎用）；
  - `cancel`：取消整张实例（终态 `cancelled`）；
  - `fail`：终止整张实例（终态 `terminated`，不是 `failed`）。

## 概念速查表

| 概念 | 一句话大白话 | 常用查询/操作入口 |
|---|---|---|
| 定义（definition） | 流程图纸，发布后不可变 | `engine.repository.deploy` / `get_definition` |
| 实例（instance） | 照图纸跑的一笔业务单 | `engine.runtime.start_process` / `get_instance` |
| 快照 | 发起时给图纸拍的照片，老实例按老图纸走完 | 自动机制，无需手工维护 |
| 令牌（token） | 标记流程走到哪的棋子，库里有 unfinished / finished / cancelled | `engine.history.tokens` |
| 任务（task） | 人工节点生成的待办，按钮看 `available_actions` | `engine.task.list_tasks` / `complete` |
| 已办（task history） | 只增不改的归档，撤回也是追加一行 | `engine.history.task_history` |
| 变量（variable） | 供公式和路由用的业务数据，受保留词约束 | `engine.runtime.variables_of` / `variable_history` |
| 事件（outbox event） | 同库事务落库的异步通知，至少一次、按 id 幂等 | `engine.history.events` / `OutboxConsumer` |
| 故障单（incident） | 技术故障导致实例 `suspended` 后生成的待处理单 | `engine.runtime.list_incidents` / `resolve_incident` |

下一章：[03 画流程：定义（完整参考）](03-definition.md)。
