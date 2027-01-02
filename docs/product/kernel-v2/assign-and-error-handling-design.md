# 变量赋值节点 + 流程内出错处理 设计稿【已实施 · 2026-12-30】

> **阅读说明（2027-01-02 对照代码补注）**：`assign` 赋值节点与出错连线（`on_error` / 错误码条件分流 / `error` 标识符）
> 已按本稿落地；后续 0.6.0 又补了 `service_task.retry` **当场重试**：每次尝试包在存档点里并复原命令级缓冲，
> 退避等待不推进引擎时钟；重试全部失败后保留 handler 原异常类型与错误码（不会包成笼统的 `EngineExecutionError` 导致错误码连线走错分支）。
> `on_error` 只对 `service_task` 和 `call_activity` 开放，`retry` 只对 `service_task` 开放；出错连线条件位点可用 `error`。
> 现行字段与写法以 `docs/manual/03-definition.md` 和 `06-tasks.md` 为准。

> 2026-12-30。依据：飞书 aPaaS 帮助中心「流程」手册对拍（ae.feishu.cn/hc「流程节点」「错误监控与处理」），
> 借鉴对象＝「赋值节点（公式/变量赋值）」与「错误监控与处理（出错分支）」两篇。
> 定位：对拍结论里「成本最低」与「让非关键步骤失败不再卡死主流程」的两件，用户裁定一起做。
> 范围变更记入《本期建设边界》backlog 附录。
> 状态：**已实施**（内核/校验/模拟/设计器落地；REST/MCP/CLI 经定义 JSON 与 controls 透传，零新端点）。

---

## 1. 一句话

**`assign` 节点让「算一下」不必写 Python；`on_error` 让「调外部」的节点出错时按图纸画的兜底分支走，
而不是整单挂起等人修。**

## 2. 变量赋值节点（assign）

### 2.1 为什么不做「公式节点全家桶」

飞书的赋值节点是一族（公式节点/变量赋值/…）。procedo 只取一个：`mappings`（变量名 → CEL 值表达式），
进入即求值写入、随即完成。理由：CEL 已是全表达式位的唯一语法（条件/取人/映射/响应），赋值位复用它
零新概念；「复杂到 CEL 写不下」的计算本来就该是 service_task（注册 handler）——赋值节点的边界是
**派生计算**（由当前变量推目标变量），不是业务逻辑。

### 2.2 语义

| 项 | 定案 | 理由 |
|---|---|---|
| 求值上下文 | 实例变量 + `initiator`/`instance`/`now` + `node()`/`prev_task` | 与流程响应映射同一套判断面 |
| 裸标识符缺键 | `None`（数据缺失≠求值错）；CEL 字面量 `true`/`false`/`null` 不算缺键 | 与子流程映射同语义（顺带修掉三处既有映射位把 `"true"` 求成 None 的缺陷） |
| 结果类型 | 归一为原生 JSON 类型 | celpy 的 `IntType`/`MapType` 等是原生类型的子类：进了变量字典，`IntType(1) == None` 直接 TypeError（变量血缘结算比对新键旧值时踩中），落库读回又是原生类型——前后不一致 |
| 写入口 | 节点输出边界（保留词拒收 + input 契约） | 与子流程输出映射、消息载荷合并同口径；不合格＝业务失败不产生故障单 |
| 求值错 | 技术故障（挂起+故障单） | 与其它值位点同口径 |
| 写方归因 | 变量血缘记 `node_assign`，`acted_by`＝触发者（启动链 None、人工办理触发的推进＝办理人） | 与嵌套命令边界同一套分段结算（`variable_write_source`）——血缘里能和「任务提交写的」「外部命令改的」区分 |
| replay_safe | Deprecated（撤回重走按当前变量重算） | 纯变量派生；`replay_safe` 自撤回 v3 起不再用于撤回拦截，仅为兼容保留属性；**公式应写派生计算**——`x = x + 1` 这类撤回重做会重复生效（图纸质量问题，语义成文不拦） |
| 模拟试跑 | **真实执行**（不 stub） | `performs_external_work=False`；试跑里「算额度」的分支按真值走 |
| 空映射 | WARNING `assign.mappings_empty` | 不写任何变量的赋值节点是漏配 |

### 2.3 位点与校验

- 新位点 `assign`（`iter_expression_positions`），规则名 `assign.*`：空公式/语法错/未声明变量/未注册函数/
  保留词位点（`error.*`/`task.*` 在此不可用）全部走全位点单轨检查；
- 赋值目标名是变量声明位：目标为保留词 → `mapping.reserved_name` ERROR。

## 3. 出错处理（on_error）

### 3.1 适用范围：只属于「会调用外部代码的节点」

`service_task` / `call_activity`。其它节点（user_task/branch/wait/assign/end/start/cc_task）声明
`on_error`/`error_mappings`/出错连线 → 设计期 ERROR `on_error.kind_unsupported`。

理由：其它节点的失败是**图纸或配置缺陷**（取人解析不出人、公式写错、目标节点不存在）——兜底分支救不了，
让它「出错继续」只是把缺陷吞掉。飞书把错误处理挂在任意节点后的「错误监控」复合节点上，是因为它的节点
族（AI 节点/连接器/代码块）全部对外；procedo 对外的只有这两种。

### 3.2 三个取值

| on_error | 语义 | 落点 |
|---|---|---|
| `fail`（缺省） | 不变：技术故障整笔回滚、挂起、故障单 | — |
| `continue` | 节点进入段失败 → **回滚到进入段之前** → 照常完结、走普通出边 | `node_error_handled` 事件 + 路由决策行（`mode=on_error`，selected 空） |
| `route` | 回滚后按 `first_match` 在出错连线（`trigger=error`）中选路：条件边按声明顺序优先求值、`error.code`/`error.message` 分流、命中取第一条，全未命中才走无条件出错兜底边（与兜底边位置无关）；**无一命中＝未被接住**（按原错误挂起） | 同上，selected＝选中的出错连线；edges 逐条记录公式与结果 |

「进入段」＝声明式 `on_enter` 钩子 + 行为 `on_enter`。令牌与 `node_entered` 事件在存档点之前落，保留。

### 3.3 回滚：存档点管行，命令级缓冲要自己复原

进入段在 `savepoint(session)` 内执行（与嵌套命令同一机制），失败回滚撤销段内全部行：handler 写了一半的
变量、嵌套命令建的行、子实例、路由审计行、Job。但命令级缓冲是 Python 态，存档点管不到——必须逐一复原：

| 缓冲 | 不复原的后果 |
|---|---|
| `kernel.events`（= ctx.events） | 段内事件先于对应行落 outbox（「事件不能先行」） |
| `ctx.instances_touched` | 新触及的实例（如段内建的子实例）已回滚——故障单会挂到不存在的实例上 |
| `ctx.variable_before` | 段内的嵌套命令边界会结算血缘（把改前快照推进到含半截写入的状态）；回滚后命令尾 diff 会把干净状态记成 `dirty: 1 → None` 的反向改动 |
| `ctx.deferred_incidents` | handler 内嵌套命令失败留下的延迟故障单，会在外层提交后补落——已处置的错误冒出一张孤儿故障单 |

四处逐条红绿验证（关掉即红：`tests/semantics/test_error_handling.py`）。

### 3.4 节点不算正常完成

处置出口不走行为 `on_exit` 与声明式 `on_exit` 钩子（节点没做成事，「完成」钩子不该跑——否则
`charge_done = true` 这类 on_exit 写入会撒谎）；`node_exited` 照发（令牌时间线配对）。实现：处置出口挂在
内核 `error_exits`（令牌 id → ErrorExit），`_maybe_complete` 见标记跳过完成判定、`_finish_and_route`
见标记跳过 on_exit 并按模式换路由覆写（route＝出错连线；continue＝交还普通路由）。

### 3.5 error_mappings

处置时刻求值写入实例变量（变量名 → CEL，`error.code`/`error.message` 可用），写方 `node_error_mapping`，
过节点输出边界。continue 想让下游知道出过错就靠它（`{"failed": "'charge'"}`）；处置自身产出违约＝
技术故障（挂起+故障单，链到原错误）。

### 3.6 call_activity 的覆盖面

只覆盖**子流程在启动命令内失败**（子流程首节点即失败整笔回滚、子流程定义未发布属定义错误不在此列）——
处置后子实例不留痕、父节点按 continue/route 走。子流程进入人工等待后再出故障属故障单域（子挂起、
父等待，管理员 resolve）：那时的失败发生在另一笔命令里，父节点的进入段早已结束。

### 3.7 错误码

`NodeError(code, message)`（`procedo.api` 导出）——handler 抛它即带码出错；其余技术故障的
`error.code` 取原始异常类名（`TimeoutError`/`UnknownHandler`…，沿 `__cause__` 取根因）。出错分支按码
分流不必解析消息文本。

### 3.8 校验（设计期，全 ERROR 除注明）

| 规则 | 内容 |
|---|---|
| `on_error.kind_unsupported` | 非 service_task/call_activity 声明了出错处理 |
| `on_error.route_without_flow` | route 没有出错连线 |
| `on_error.continue_with_error_flow` | continue/fail 配了出错连线（永远走不到） |
| `on_error.mappings_without_handling` | fail 配了 error_mappings（永远不执行） |
| `flow.error.is_default` | 出错连线不能同时是默认边（条件优先匹配、全未命中走无条件兜底，无「默认」语义） |
| `flow.error.only_exit` | 出错连线是节点的唯一出边（正常完成时无路可走） |
| `flow.error.unconditional_first`（WARNING） | 无条件出错连线排在条件边前面（仅提醒确认兜底意图：条件边命中时不受无条件边位置影响仍先走） |
| `error.condition.*` / `error.mapping.*` | 出错连线条件与 error_mappings 走全位点单轨 CEL 检查 |

### 3.9 普通路由不见出错连线

`ProcessDefinition.normal_outgoing`：统一路由装配 `route_outgoing`（基类/分支 `get_outgoing` 委托）、anticipate 预判、dry-run 预演、
故障跳过手术只用普通连线（否则 `error.code` 条件在没有 error 的上下文里求值即炸）。图遍历
（upstream/downstream basin、racing_basin、可达性）仍把出错连线当边——出错路径也是下游。

## 4. 模拟故障注入

桩 `{"$error": {"code", "message"}}`：service_task＝动作出错；call_activity＝子流程「启动失败」（不建
子实例）。与真实 handler 抛错**同路**（NodeError 经行为层 on_enter 抛出）——节点声明了 on_error 就按
处置分支走，没声明则模拟如实报错（`SimulationFaultError` 422，消息指明节点与改法）。「兜底分支到底
走不走」在试跑里可验；`simulate` 报告增 `errors_handled`（数据源＝路由决策行 `snapshot.error`，
模拟实例事件静默口径不变）。设计器入口：完整模拟 Tab 只留等待假设（决策/桩/时钟归场景脚本的
既有裁定），故障注入经**场景脚本** `controls.stubs` + 选路断言验兜底分支。

## 5. 没做的（与边界）

- **任意节点可挂错误处理**（飞书形态）：见 §3.1——只有对外节点才有「运行期出错」；
- **出错重试**（飞书错误监控可配重试次数/间隔）：重试属 Job 域（worker 形态的 service_task 自带退避重试），
  引擎内 action 的重试不在本批；
- **按错误类型捕获**（BPMN errorRef/Camunda error code 变量）：`error.code` + CEL 条件已覆盖「按码分流」，
  不另立错误定义对象；
- **赋值节点支持循环/聚合**（reduce、列表推导）：CEL 的 `list.map/filter` 宏够用的场景直接写；
  循环节点是对拍清单里单独一件（待拍板）。

## 6. 验证

- `tests/semantics/test_assign_node.py` 九例；`tests/semantics/test_error_handling.py` 十三例（route 回滚/
  分流/未接住、continue、fail 不变、命令级缓冲复原 ×2、call_activity 启动期失败、普通路由不见出错连线、
  校验规则、词汇位点、模拟注入 ×3）；套件走查 `tests/suite/test_assign.py`、`test_error_branch.py`
  （覆盖矩阵 `node.assign` / `fault.on_error_continue` / `fault.on_error_route`）；
- 守卫同步：公开面快照 +2（NodeError、SimulationFaultError，API_VERSION 1.3）、错误映射表、目录位点快照、README 事实；
  Skill「赋值节点 + 出错处理」示例经 `tests/test_skill_recipes.py` 实跑钉死（顺带补齐 sync 示例的变量声明）。
