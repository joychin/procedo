# procedo 流程内核 v2 —— 架构与功能说明书

> **阅读说明（2027-01-02 对照代码补注）**：本文是内核 v2 的**历史设计基线（v2.3）加后续数十轮修订记录**，
> 记录了语义怎么一步步长出来，但**不再逐字等于今天的代码**。日常开发和使用请以按当前代码实测更新的
> [使用者手册](../../manual/README.md)、[公开 API 参考](../../API.md) 和 [部署与集成](../../integration.md) 为准。
> 本文与现行代码的主要差异：
> 1. **已删字段与参数**：定义顶层 `invocation`、`call_activity.is_synchronous`、审批任务的 `reject` 撤回等均已删除且显式拒绝。
>    `call_activity` 现行两属性是 `wait_for_completion`（默认 true）与 `independent`（默认 false），「不等 + 不独立」非法；
>    `service_task` 新增 `retry`（当场重试）配置；引擎不提供业务幂等键字段。
> 2. **表达式与词汇**：`prev_task` 现仅在 **7 个位点**可用（`condition, subjects, wait_correlation, response, assign, error_condition, error_mapping`，**不含** `reassign` 和 `mapping_input`）；
>    `node("x")` 同为 7 位点且 `.runs` 计已完成轮数；`initiator` 是发起人字符串 id；`task` 在 `reassign` 与 `exit` 注入的字段不同。
> 3. **包位置与外移**：REST `/v2` 已从 `procedo/contrib/rest` 移到 `examples/rest/`（40 个路径模板 / 41 个操作），
>    MCP 21 工具契约核在 `procedo/contrib/mcp`（不是早期 19 个）而 stdio 传输壳在 `examples/mcp/`，
>    设计器后端在 `examples/web/`；组织 DB 目录在 `examples/org_directory/`。内核表为 **15 张 `wf_*`**，
>    `wf_designer_draft` / `wf_designer_scenario` 已不在模型中，草稿改落磁盘 `.drafts/*.json`；Alembic 单 head 为 `0013_instance_independent`。
> 4. **公开面与语义细节**：`procedo.api` 现 **107 个符号、`API_VERSION="3.0"`**；`engine/` 顶层拆成 8 个子包。
>    Outbox 消费是多副本无 `SKIP LOCKED` 保护、会重复投递（靠消费方幂等）而非「全局恰一次」；模拟试跑会写 `simulated=True` 的数据库行（查询默认排除）而非完全零落库。

| | |
|---|---|
| 文档版本 | v2.3（v2.2 基础上按行业对标两轮定稿＋两批实施：动作票数语义/复活最近一轮/前视跳过列非目标（第八轮）；撤回下游闸门/动作表与 available_actions/WorkCalendar 端口删除（第九批，见附录 B；第九轮下游闸门与串行禁撤已于第三十八轮废止）；§4.1/§4.2 的 v2.3 标记为 2026-10-08 条件单轨化与位点统一批，统一升版） |
| 日期 | 2026-10-09 |
| 上游文档 | [kernel-v2-plan.md](../kernel-v2-plan.md)（调研与选型依据） |
| 读者 | 内核实现者（按本文可直接开写代码）、插件作者、AI 编码代理（本文即防跑偏的契约） |
| 现状标注 | ✓=已实现（以 procedo M0–M6 代码为准）｜◐=已有但需改造｜✗=新增 |

**怎么读**：第 0 章是名词速查（每条一句大白话，全篇术语以此为准）；第 1–8 章讲「系统是什么」（模型层）；第 9–13 章讲「怎么跟它打交道」（接口层）；第 14–16 章讲「怎么开工」（实施层）。凡与现有代码不一致处均显式标注【v2 改造】，不标注即现状已如此。

---

## 0. 名词速查表（全篇大白话基准）

| 名词 | 一句话解释 |
|---|---|
| 流程定义（FlowSpec） | 一张描述「先做什么后做什么」的图纸。存成一份 JSON，放在数据库里，发布后不许改 |
| 流程实例 | 按图纸实际跑起来的一次。张三今天提的那笔报销，就是一个实例 |
| 节点（node） | 图纸上的一个框，表示「到了这一步要发生的事」。每种事一个类型（kind），如审批、发通知 |
| 连线（flow） | 图纸上的一条箭头，表示「这一步走完去哪」。箭头上可以挂条件 |
| 令牌（token） | 实例里「现在走到哪了」的记号。一条并行路径一个令牌 |
| 与汇聚放行（all） | 多条入边的合流点。「到齐」不是死等所有边送令牌，而是「没有在途令牌还能到达这里」——条件没走的分支不阻塞（见 2.3） |
| 超时动作列表（deadlines） | 任务上挂的一串「到某时刻做某事」：先提醒、再升级、最后自动通过。WS-HumanTask 同款形态（见 5.1） |
| 实例时限（deadline） | 整张流程的最大存活时间，到点自动标记/作废/终止。Temporal 同款语义（见第 7 章） |
| 变量（variables） | 这个实例携带的业务数据，比如金额、事由。流程的判断只准看变量，不准现查业务数据库 |
| 人工任务（task） | 流程停在这里，等人在界面上点「同意/驳回」后才继续。它自己不执行任何代码 |
| 系统任务（job/action） | 流程到这里由程序自动干活，不需要人参与 |
| 传阅（cc） | 把这份单子给某些人「看一眼」，不卡流程、不需要他们操作 |
| 会签 | 一个节点要好几个人都处理（或达到某个比例）才算过 |
| 主体（Subject） | 「一个人/一个角色/一个 AI 代理」的统一写法：人与 AI 代理写裸 id（`u_zhang`、`bot1`）、组引用带前缀（`role:manager`、`org:rd_be`）【v2.3 第十六轮：`agent:` 写法删除】 |
| 参与者表达式 | 写在图纸上的取人规则，如 `manager_of(initiator)`＝「发起人的上级」。函数由宿主自己注册，内核只管类型和校验，不内置任何取人词汇 |
| 表达式（CEL） | 写条件用的小语言，如 `input.amount > 300`。谷歌为 Kubernetes 造的，不自造语法 |
| 结构化条件 | 不写代码、填表式的条件（字段＋大于/等于/属于…＋值），设计器能画出来，校验最严 |
| 租约（lease） | 外部程序领走一个活时先「租」住它一段时间；到期没交货，别人可以重新领 |
| 幂等 | 同一个请求发两遍，结果跟发一遍一样（不会重复扣款、重复启动） |
| 故障单（incident） | 系统自己搞不定的错误（比如调外部接口连续失败），停下来等人工处理 |
| 死信 | 重试次数用完还失败的活，单独存放，不再自动重试 |
| outbox 事件表 | 「发生了什么」的流水账，和业务数据在同一个数据库事务里写，保证不丢 |
| SPI 端口 | 内核留的标准插座（时钟、组织目录、通知……），插件实现插座，内核只认插座不认插件 |
| 快照 | 实例启动时把图纸整个抄一份存进实例。之后图纸改版，老实例仍按老图纸走完 |
| 身份快照 | 任务完成那一刻，把操作者的岗位、角色、部门原样存进历史。之后人怎么变，都不影响「当时他是谁」的记录 |

## Part A：模型层（系统是什么）

## 1. 范围与非目标

**范围**：流程内核 v2 的完整规格——图纸怎么写（定义）、怎么跑（实例）、任务怎么分派与完成、什么情况停、对外开什么口子。

**非目标**：表单/权限/通知等插件规格（另文）；多副本部署细则；webhook 出站与链路追踪（P2 占位）；BPMN XML 导入导出；提交时自选下一节点（BPMN 系引擎均无此路由模式，人的选择用输出变量＋条件边表达，见 2.4 注）；催办/提醒类动作（UrgeTask 形态，归宿主或通知插件）；**前视式自动跳过参与者【v2.3】**（「他后面还会审、这关免审」的 participateLater 形态——主流引擎零实现，且需用未来变量做决策、失效模式是审批链空洞且审计不可见；「同一人别重复审批」由 auto_pass_participated/previous 向后看覆盖，前视信息只做 anticipate 只读提示，主流引擎零实现的行业结论见 delta-industry-benchmark.md）。

## 2. 流程图纸的三要素：节点、连线、推进策略

> **先说清一件容易误解的事：procedo 没有 BPMN 那种「网关」节点。**这是刻意的（builtin.py 注释原文：「用户词汇对齐现代工作流产品，无『网关』」）。BPMN 四种网关在 procedo 里被拆成三个更简单的机制组合表达，见 2.2/2.3 和映射表 2.4。好处：图上的框只表示「要做的事」，路由规则全部挂在箭头和节点的推进策略上，概念少一半。

### 2.1 节点（node）：图上的框

**定义**：节点表示「流程走到这一步要发生的一件事」。每个节点 = 公共字段 + 类型字段（由 kind 决定）。

**公共字段**（基类 `FlowNode`，definitions/node.py ✓）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| code | str | ✓ | — | 节点编码，图内唯一，连线用它互相引用 |
| kind | str | ✓ | — | 节点类型：start/end/user_task/service_task/call_activity/cc_task/branch/wait/assign，或自定义注册的类型 |
| name | str | — | "" | 显示名 |
| advance_policy | "any"/"all"/null | — | null | 推进策略（见 2.3）：多条入边到齐再开始（all）还是任一到即开始（any） |
| hooks | NodeHooks | — | 空 | 四个生命周期钩子的声明式绑定（见 2.6 层 1） |
| properties | dict | — | {} | 扩展袋：UI/外部系统放附加配置，引擎不解释 |

**类型机制（可扩展性的根）**：kind 是节点注册表（`NodeRegistry`）的键。注册一个新类型要交三样东西：Spec 类（数据字段，pydantic 校验）、Behavior 类（运行行为）、ui 元数据（设计器展示，可选）。**内置九种类型与自定义类型走完全相同的注册入口**（builtin.py 的 `register_builtin_nodes` 与用户代码调同一个 `register`，这是「官方插件不吃小灶」铁律的落点 ✓）。加载图纸时遇到未注册的 kind 直接报错（设计期拦截 ✓）。

### 2.2 连线（flow）：图上的箭头

**定义**：从节点 A 指向节点 B 的一条边，表示「A 走完可以到 B」。**路由条件挂在箭头上，不挂在节点上**——这是 procedo 与「网关节点」式引擎（Camunda）的核心差异。

字段（`SequenceFlow`，definitions/flow.py ✓）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| source | str | ✓ | — | 起点节点 code |
| target | str | ✓ | — | 终点节点 code |
| name | str | — | "" | 显示名 |
| is_default | bool | — | false | 默认边：所有条件边都不命中时走它 |
| condition | str(CEL)/null | — | null | 路由条件：CEL 公式字符串（写法见第 4 章；groups 结构化条件组已退役） |
| on_take | HandlerRef/null | — | null | 走这条边时触发的钩子（见 2.6 层 1） |
| trigger | "error"/null | — | null | 【2026-12-30 出错处理批】出错连线：只在源节点出错并被接住（`on_error=route`）时按 `first_match` 求值：条件边按声明顺序先匹配、命中取第一条（可用 `error.code`/`error.message`），全未命中才走无条件兜底边（与无条件边位置无关）；正常路由/预演/故障跳过只见普通连线（`normal_outgoing`），图遍历与可达性把它当普通边（出错路径也是下游） |

**并行不需要任何特殊配置**：一个节点有多条**不带条件**的出边，令牌就同时走多条（自动并行）。这是规则不是节点。

### 2.3 推进策略（advance_policy）：多条入边怎么合流

**定义**：一个节点有多条入边时，决定「到几条才开始」：

| 值 | 语义 | 对应 BPMN |
|---|---|---|
| any（缺省） | 任一入边到达即开始，并取消其他还在路上的竞速臂（竞速；臂判定见下【v2.3 第二十轮】） | 排他/默认合并 |
| all | 与汇聚：按下方放行判定，全部入边满足才开始 | 并行/包容网关的合并侧 |

**any 的竞速臂判定【v2.3 第二十轮，初学者问答审计 D1】**：任一到达激活后，引擎取消**仍在路上的竞速臂**＝能到达本节点的在途令牌，判据 `graph.racing_basin`——**直接前驱恒计入**（经典竞速兄弟，与既有语义一致）；更深的祖先沿图扩展，但**途经其他多入边节点即止**（那些分支属于它自己的汇合域，不误杀等待臂）。修复前的「直接前驱集合」对两跳以上长臂漏取消：节点办完后长臂迟到到达会**二次激活重跑**（重复审批/重复副作用）；收口后已完结节点不因迟到到达重跑——any 的语义是「竞速，首到即胜，迟到信号丢弃」。条件环回与驳回复活的重走不受影响（环回/复活时刻不存在其他在途竞速臂；且驳回路径直调 activate 不经推进门）。

**到达 end 的收尾【v2.3 第三十三轮】**：首支到达 end 即完成实例。汇聚到 end 的竞速臂先按竞速收尾取消（标签与事件序不变）；实例内**其余全部在途令牌**（通向另一个结束节点的分支、分流后未汇聚的臂）随之一并收尾取消（`node_cancelled.by=instance_completed`，归因＝触发完成的办理人）——否则已完成的实例上留下未完令牌与永远办不了的待办。实例落终态后，同一次路由不再激活后续出边（含连线钩子里嵌套终止实例的情形）。

汇聚语义在**目标节点**上配置，不在分支节点上（对齐行业惯例；cc_task 恒为 any ✓）。加上 2.2 的「无条件多出边=并行」，一拆一合就是完整的并行块。

**all 的放行判定【v2.2 定稿，修复现状死锁】**：判据只看**未完令牌**——一条入边视为「已满足」⇔ 不存在任何未完令牌能沿图经该入边到达本节点。全部入边满足即放行；任一边到达时重新评估。等价总判据：**除已停在本节点的令牌外，没有任何未完令牌能沿图到达本节点**（结构可达性，不评条件——条件为假的在途分支最终会落定，落定后即不再阻塞）。

三条推论：来源已落定且无在途可达 → 满足（正常并行等齐）；来源从未持有令牌 → 满足（条件分支未命中，不死等）；**已落定的旧令牌不算数**——循环迭代里上一轮的 settled 令牌不能让这一轮提前放行（顺手修掉现状「存在任意 settled 令牌即视为满足」的提前放行坑）。

为什么不是「等所有入边送来令牌」：上游条件分支未命中的边永远不会有令牌，死等＝永久卡死（现状 kernel 的缺陷，v2 修复）。本语义与 Flowable/Camunda 7（`InclusiveGatewayActivityBehavior`：静态可达性＋活跃执行扫描）和 Zeebe 8.6（camunda/camunda#10031，8.1 只做分叉、8.6 才补齐汇聚）同族；对标产品的「来源无令牌＝满足」是它在「同轮分支令牌同步建齐」模型下的简化特例。可达性检查**不可**省略成「无令牌即可」——消息等待节点（第 7 章）引入异步到达后，「现在没令牌」不再等于「不会来」。

实现提示：判定＝图遍历（各未完令牌所在节点的正向可达集 ∩ 本节点入边的来源集）；定义不可变，可达集可按 (definition, node) 缓存。驳回归零、管理员 move_token 等直调 activate 的路径不经放行门（现状如此，保持）。

### 2.4 BPMN 网关 → procedo 映射（给读过 BPMN 的人）

| BPMN 概念 | procedo 表达 |
|---|---|
| 排他网关（XOR，走一条） | branch 节点（route_mode=first_match）＋出边挂条件；或任意节点直接挂多条条件出边 |
| 并行网关（AND，全走） | 任意节点多条无条件出边（自动并行）＋ 汇聚点 advance_policy=all（放行判定见 2.3） |
| 包容网关（OR，命中都走） | branch 节点（route_mode=all_match）＋ 汇聚点 advance_policy=all（可达性放行使未命中分支不阻塞，见 2.3） |
| branch 节点本身 | 纯路由锚点，无副作用。价值：决策落点进审计日志、静态校验有挂靠、AI 改流程时有明确操作对象 |
| 事件网关/消息等待 | 等待节点 wait（见 7.2，2026-10-09 已实施）：等消息/等时长/竞速三模式合一；多事件竞速=并行分支+any 汇聚图组合，等齐=+all 汇聚 |

**关于「提交时自选下一节点」**：BPMN 系引擎（Activiti/Flowable/Zeebe 等）均无此路由模式，procedo 也不做内核语义——人的选择用**输出变量＋条件边**表达（个别 SaaS 把它做成标准外字段，主流量表不跟）。设计器可提供「选择题」交互把选项落成枚举变量，引擎语义零新增。

### 2.5 内置九种节点类型（kind）字段表 ✓

| kind | 一句话 | 专有字段（公共字段见 2.1） |
|---|---|---|
| start | 起点，一个图一个 | 无 |
| end | 终点，令牌到这里消失；全消失则实例完成 | 【2026-12-30 同步调用批】outcome（业务结果 success/failure，进结果信封——实例状态恒 completed，与引擎级 failed 分开）；response_code/response_message（覆盖流程级默认响应码/描述，字面量；空＝成功 0/success、失败 1/failure）。多个终点各自表达不同业务出口（设计器 end 自此不再单例） |
| user_task | 人工任务：等人操作（定义详见第 5.1 章） | assignee/assignees/candidate_users/candidate_groups（取人，支持表达式）；multi_instance（会签，见下）；reject_target（驳回到哪个节点）；auto_pass_originator/previous/participated（命中者自动通过）；originator_to_manager（发起人在名单里时席位交给其上级——**换人**不是跳过：名单原位顶替、上级真办这一票；上级查无或已在名单＝席位撤销，全空走无参与者兜底；与 auto_pass_originator 设计期互斥；需目录 manager_of，取不到＝技术故障、不静默放行成自批；只动指派名单，候选槽不走【2026-12-26】）；no_participant_policy（找不到人：raise 报错/to_admins 转管理员）；**priority**（任务优先级 0–100，缺省 50，越小越低——待办中心排序/筛选维度【第三十二轮】）；deadlines（超时动作列表，见 5.1；【v2.2】现状单策略 timeout 为其退化形态，validate 兼容读取。**豁免成文【2026-10-13 收尾批拍板】**：此兼容读取为本仓「零兼容」哲学的**唯一明文例外**——FlowNode 为 extra=allow，删字段会让旧图纸的 timeout 键静默失效（比现状更糟），故保留翻译层并在此登记） |
| service_task | 系统任务：程序自动执行（详见 5.2） | action（在 HandlerRegistry 注册的动作名，引擎内形态）；params（参数字典）；【v2】mode: handler\|worker（worker＝外部程序领取执行，此时 job_type 声明任务类型，见 5.2）；**on_error / error_mappings【2026-12-30 出错处理批】**（出错处置：fail 缺省＝挂起+故障单不变；continue＝出错段回滚后照常完结走普通出边；route＝走出错连线；error_mappings 在处置时刻求值写入变量，`error.*` 可用。详 5.2 与 assign-and-error-handling-design.md）；**retry【第四十四轮批 2】**＝`{max_retries, backoff_seconds}`（可选；动作失败时在同一命令内原地重试——每次尝试包存档点 + 命令级缓冲复原，失败尝试不留痕；等待逐次翻倍、单次上限 60 秒、不推进引擎时钟；全部失败才走 on_error；只治几秒内能完的抖动） |
| call_activity | 子流程：调起另一个流程定义当一个节点用 | process_code；binding【v2.3 第十一批】（latest 缺省=运行期解析最新版，目标未发布 deploy 仅 WARNING；deployment=部署时必须已发布，ERROR——Zeebe bindingType 同义；**两值都不锁运行期版本【第二十轮明示，审计 D6-a】**：进入节点时恒解析最新 published，父流程长跑期间子定义发新 major 会静默切版——长跑锁定场景需宿主自管版本引用）；**多实例子流程**（两种展开来源二选一【2026-12-30 增 items】：subjects 取人表达式＝每人一子实例、输入映射注入 `subject`；items 数据表达式＝每条数据一子流程、输入映射注入 `item`/`index`；parent_index 记迭代序、输出按索引对齐聚合；completion 公式注入 child_total/completed/failed 只做提前收工；output collect＝index 对齐聚合 null 占位，空集合＝立即完成——**0 子短路在 completion 求值之前**：公式无从判定，不能挡完成【第二十五轮】）｜**wait_for_completion / independent【第四十四轮，可复用子流程两属性模型】**：等不等（缺省 true＝父令牌等全部子结算、输出映射此时回写；false＝发起即走、不回传）× 独不独立（缺省 false＝绑树，父终止/取消/撤回时子一并结算；true＝子不参与父级联、创建时定格在 `wf_process_instance.independent`，归属仍经 parent 指针可查）；四组合三种合法，不等+绑树 ERROR `call_activity.detached_bound`（父会很快走完并把刚发起的子取消）；不等却配 output_mappings / MI 提前收工、独立却配 MI 提前收工各 ERROR；旧键 `is_synchronous` 显式拒绝（`legacy_is_synchronous`，true/false 一律——它从未被引擎消费）；input_mappings/output_mappings（变量进出映射） |
| assign | 变量赋值【2026-12-30】：进入即按 mappings（变量名 → CEL 值表达式）求值写入实例变量、随即完成——简单计算不必写 Python | mappings（dict[str,str]；求值上下文＝实例变量 + initiator/instance/now + node()/prev_task；裸标识符缺键→None；写入口＝节点输出边界；写方 `node_assign` 进变量血缘；replay_safe：纯变量派生，撤回重走按当前变量重算） |
| cc_task | 传阅：给人看一眼，不卡流程 | recipients（接收人列表，支持表达式）；advance_policy 恒 any |
| branch | 条件分支锚点 | route_mode：first_match（命中一条即走）/all_match（命中的都走） |
| wait | 等待节点：停下来等一条消息/一段时间/两者竞速，先到者决定走向（见 7.2） | message（{name, correlation_key?}，进入时求值快照）；output_mappings（载荷→变量映射，缺省全量合并）；timeout（{after_minutes}，纯延时即等待时长本身）。结果词汇 wait.* 仅出边条件 |

**会签（MultiInstance，user_task 专属字段）**：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| mode | parallel/sequential | parallel | 并签（全员同时待办）/串签（一个批完下一个） |
| approve_exit | str/null | null | 通过出口：CEL 布尔公式（task.* 计数快照，见 4.2/C.4；缺省＝该侧全票） |
| disapprove_exit | str/null | null | 驳回出口：CEL 布尔公式（同上；缺省＝该侧全票） |

出口判定是 CEL 布尔公式（见 4.1/4.2），task.* 注入三计数（基数显式写在公式里）。

### 2.6 怎么加一种新节点（两层扩展，全部不用改内核）

**层 1——声明式钩子（无状态动作，写在图纸里）**：任何节点可配 `hooks`，四个时机各绑一个已注册的处理器：

```
NodeHooks: on_enter（进入节点时）/ on_exit（离开时）/ on_cancel（被取消时）/ on_fail（失败时）
HandlerRef = { handler: "处理器名", params: {...} }   # 按名从 HandlerRegistry 解析
```

【2026-10-13 收尾批接线语义】on_enter/on_exit/on_cancel 三时机经统一咽喉（`engine/declared_hooks.py`）执行：on_enter 先于行为钩子（写 `ctx.variables` 供行为与完成判定消费）、on_exit 后于行为钩子先于令牌落定、on_cancel 先于行为钩子；**出错处置出口不跑 on_exit【2026-12-30】**（节点声明了 on_error 且进入段失败被接住＝节点没做成，行为 on_exit 与声明式 on_exit 都不执行；node_exited 照发保持令牌时间线配对）；连线 `on_take` 同一咽喉。未注册 handler＝**部署期 WARNING**（`node.hooks.handler_unknown`/`flow.on_take.handler_unknown`，strict 升 ERROR；「先部署后注册」仍是合法模式）+ **运行期技术故障**（EngineExecutionError 挂起+故障单，spec §8）；handler 自身异常同样包引擎错误。模拟试跑（A10）**跳过执行**（模拟绝不执行宿主 handler）。`on_fail` 已接线（复核批·终章）：故障单事务内经 `engine/fail_hooks.py` 执行——行为 `on_fail(ctx, error)` + 声明式 `hooks.on_fail`（错误经 `ctx.failure`，签名统一 `(ctx, params)`）。语义口径：钩子观察的是**回滚后持久态**（原命令整笔回滚）；`ctx.token` 可为 None（节点在失败命令内激活后回滚——最常见形态）；无未完令牌且节点不在图纸 → 不执行；实例未持久化（start 整笔回滚）→ 不执行；`TokenState.FAILED` 仍零写入（失败令牌停留 unfinished+实例 suspended 是现行设计，FAILED 态涉汇聚/复活语义属重设计）；钩子异常不吞故障单（log 后继续）；模拟实例不执行（A10）。

**层 2——全代码 Behavior（无状态的完整行为）【2026-12-30 第四十轮修订】**：继承 `NodeBehavior` 并声明 `spec_cls`（与注册 Spec 双配对），按需覆写钩子 `on_enter / on_exit / on_cancel / on_fail(ctx, error) / on_task_completed(ctx, task_id, outcome)` 与撤回钩子 `on_withdraw(ctx, reason)`（runtime/behavior.py ✓）。行为实例无状态；上下文契约全部在 `NodeContext` 基类：`session`/`instance`/`kernel`（强类型 `Kernel`，未注入抛 RuntimeError）、`token`、`variables`（只读引用 property，原地写持久化）、`routing_extra` 与受控原语 `create_task`/`complete_instance`/`open_tasks`/`token_updated`/`complete_and_route`（基类默认抛 NotImplementedError）；内置行为零 `assert isinstance(ctx, RuntimeNodeContext)`。

**完整示例（自定义 http_request 节点）**：

```python
from procedo.definitions.node import FlowNode
from procedo.runtime.behavior import NodeBehavior

class HttpRequestSpec(FlowNode):
    kind: str = "http_request"        # Spec：声明字段（pydantic 自动校验+序列化）
    url: str = ""
    method: str = "GET"

class HttpRequestBehavior(NodeBehavior):
    def on_enter(self, ctx):          # Behavior：覆写需要的钩子
        ...  # 经 ctx.kernel 建一个 Job，交给 worker 或内部执行

node_registry.register("http_request", HttpRequestSpec, HttpRequestBehavior,
                       ui={"name": "HTTP 请求", "category": "自动化", ...})
```

注册后：图纸 JSON 里写 `"kind": "http_request"` 即可用；校验、序列化、设计器调色板、semantic diff 自动获得。**这就是「要素足够抽象可扩展」的验证标准：加新要素=注册，不是改内核。**

## 3. 数据结构总纲

### 3.1 流程定义（图纸 JSON）完整结构 ✓（v2 两处改造）

顶层（`ProcessDefinition`，definitions/definition.py）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| code | str | — | 流程编码，全局唯一标识 |
| name | str | "" | 显示名 |
| version | int | 1 | 【v2 改造】拆为 major + revision（见第 6 章） |
| status | published / retired | published | 【v2】取消 draft（见 6.2）：deploy 即 publish；retired 不接新实例 |
| nodes | list[FlowNode] | [] | 节点列表（各 kind 字段见 2.5） |
| flows | list[SequenceFlow] | [] | 连线列表（见 2.2） |
| variables | list[ProcessVariable] | [] | 变量声明。**现状：仅供设计器变量选择器与 dry-run 取样，不约束运行时传参**（见 3.2 的 v2 改造） |
| deadline | {after_minutes, strategy} / null | null | 【v2.2 新增】实例级时限：整单最大存活时间，strategy=mark/cancel/terminate（见第 7 章）。对齐 Temporal Workflow Execution Timeout（原生实例级超时）；BPMN 系引擎需以子流程边界定时事件建模，procedo 取声明式字段 |
| start_on_message | list[{name, correlation_key?, input_mappings?, start_user?, business_key?}] | [] | 【v2 新增】消息启动声明：发布该名消息即发起实例（见 7.1）。启动订阅＝定义派生——published 即生效、retire 即失效，不落订阅表 |
| response | {mappings, data_schema?, code?, message?} / null | null | 【2026-12-30】流程响应契约：mappings＝输出数据 data（字段名 → CEL 值表达式，结束时刻按实例上下文求值，node()/prev_task 可用；裸标识符缺键得 None，其余求值错＝技术故障）；data_schema＝data 的 JSON Schema（可选，不合格＝技术故障）；code/message＝流程级默认响应码/描述（字面量，结束节点可覆盖） |
| layout | dict[code→{x,y}] | {} | 画布坐标，纯展示数据，引擎不消费，semantic diff 忽略 |

`ProcessVariable`：`{name, type: string|number|boolean|list, label, sample}` ✓。

### 3.2 变量的「声明」与「契约」【v2 关键改造，现状与目标的差异要读清】

**现状（✓，与很多人直觉相反）**：`variables[]` 只是设计器元数据——发起时多传、少传变量引擎都接受，后果由条件求值自然承担（引用不到即条件不成立）。

**v2 改造（◐）**：新增顶层 `input` 字段，值为 **JSON Schema**（2020-12，由 pydantic 模型生成）。它**不是**元数据，是强制契约：

- 发起实例时、人工任务提交 output 时、节点输出映射时，三处边界按 schema 校验，不合格**直接拒绝**（报错不入库）；
- **保留标识符不可写**【v2.3，2026-12-26】：求值上下文注入的十一个保留标识符（§4.3 目录）同名变量会遮蔽注入值，故变量写入口——发起变量、任务提交（同意/驳回）携带的变量、消息载荷合并、外部改值——**无论有无契约**一律先拒收（`InputContractError`，业务失败），写入口共用同一判断（`definitions.contract.assert_no_reserved_keys`，清单单源 `expr.catalog`），只查本次写入的键；声明位（`variables` 段 / input 契约字段 / 映射目标名）设计期 ERROR；
- `variables[]` 保留（设计器体验不变），但 `validate` 会检查两者矛盾（input 里没有的变量出现在 variables 里→警告）；
- 例子见 3.3 的完整图纸。

**运行时变量存储**：实例 JSON 列（现状 ✓）；【v2】searchable 字段同步进 `wf_variable_index`（第 14 章）；单实例变量序列化上限 1MB。

### 3.3 完整图纸示例（含 v2 新增字段）

```json
{
  "code": "expense-approval",
  "name": "报销审批",
  "major": 1, "revision": 3, "status": "published",
  "deadline": {"after_minutes": 10080, "strategy": "cancel"},
  "input": {
    "type": "object",
    "properties": {
      "amount": {"type": "number", "description": "金额"},
      "reason": {"type": "string"}
    },
    "required": ["amount", "reason"]
  },
  "variables": [
    {"name": "amount", "type": "number", "label": "金额", "sample": 500},
    {"name": "reason", "type": "string", "label": "事由", "sample": "差旅"}
  ],
  "nodes": [
    {"code": "start1", "kind": "start"},
    {"code": "fill",   "kind": "user_task", "name": "填写报销单", "assignee": "initiator"},
    {"code": "check",  "kind": "branch", "route_mode": "first_match"},
    {"code": "mgr",    "kind": "user_task", "name": "主管审批",
      "assignee": "manager_of(initiator)",
      "multi_instance": {"mode": "parallel", "approve_exit": "all"},
      "reject_target": "fill",
      "deadlines": [
        {"after_minutes": 1152, "action": "notify"},
        {"after_minutes": 1440, "action": "escalate", "escalate_to": "manager_of(task.assignee)"}
      ]},
    {"code": "notify", "kind": "service_task", "action": "send_slack",
      "params": {"channel": "#finance"}},
    {"code": "end1",   "kind": "end"}
  ],
  "flows": [
    {"source": "start1", "target": "fill"},
    {"source": "fill",   "target": "check"},
    {"source": "check",  "target": "mgr",
     "condition": "input.amount > 300"},
    {"source": "check",  "target": "end1", "is_default": true},
    {"source": "mgr",    "target": "notify"},
    {"source": "notify", "target": "end1"}
  ],
  "layout": {"start1": {"x": 40, "y": 200}, "fill": {"x": 180, "y": 200}}
}
```

### 3.4 运行时对象（实例跑起来后数据库里有什么）

| 表/对象 | 字段（现状 ✓，【v2】为改造） | 说明 |
|---|---|---|
| wf_process_instance 流程实例 | id；definition_code；definition_version【v2→major+revision】；**definition_snapshot**（发起时图纸全文抄本，不可变——快照原则的实现）；business_key（业务单号，仅查询用）；state（running；【v2】扩 paused/terminated）；start_user；variables（JSON）；parent_id/parent_token_id（作为子流程时的父指针）；deadline_at【v2.2】（实例时限到期时刻，图纸顶层 deadline 按自然分钟折算后物化——WorkCalendar 已删，见 §9）；simulated【v2.3 第十二批 A10】（模拟实例标记：试跑不建任务/传阅/Job、事件不投 outbox、查询面默认隔离）；result【2026-12-30 同步调用批】（结果信封 FlowResult{outcome, code, message, data}：结束节点求值落库，completed 恒有值，cancelled/terminated 为 NULL）；version（乐观锁）；started_at/finished_at/updated_at | 一次流程运转的全部持久状态 |
| wf_token 令牌 | id；instance_id；token_no（实例内自增）；activity_code（当前在哪个节点）；source_activity_code（从哪来）；state（unfinished/finished）；item_count/approve_count/disapprove_count（会签 应办/同意/驳回计数）；approval_exit（会签出口判定结果）；reject_flag（驳回产生的令牌）；manual_participants（人工调整的参与人）；created_at/finished_at | 「走到哪了」的记号；会签计数在此不在任务上 |
| wf_task 人工任务（活表） | id；instance_id；token_id；activity_code；name；assignee；task_type（approval/assist/consult）；state（ready——终态行即删入历史）；context_payload（审批卡片数据，AI 预审共用）；root_task_id（加签/委派链，指回原任务）；【v2】priority/due_at；created_at | 还没办完的人工任务 |
| wf_task_history 已办（只插入不改） | 同上 + task_id；outcome（agree/reject/transfer/auto_pass/withdrawn/assist/assist_cancel【v2.3：协办交还与随主任务收口】/cancelled/simulated 预留）；comment；acted_by；**idempotency_key**（完成幂等）；**actor_context**（身份快照 JSON 袋，完成事务内定格，见 5.6）【v2.1】；cause_token_id（驳回复活的关联）；cost_seconds（耗时）；created_at | 审计的唯一真相，append-only |
| wf_job 系统任务 | id；job_type（timer/async）；state（scheduled/…/dead-letter 分级）；run_at；retry_count/max_retries（默认 3）；instance_id；payload；result_payload；last_error；【v2】worker_id/lease_until/next_retry_at | 定时与异步执行；重试与死信状态机在此 |
| wf_incident 故障单 | id；instance_id；message；error_class；state（open/resolved）；resolution（resume/cancel，【v2】扩 retry/skip/fail）；created_at/resolved_at | 系统自己搞不定的错误 |
| wf_event_outbox 事件流水 | id（可排序串：usec+nonce+进程计数，`ORDER BY (occurred_at,id)` 即事件全序）；event_name；instance_id；payload；occurred_at | 与业务变更同事务写入 |
| wf_identity_link 任务-人关联 | task_id；user_id；link_type（candidate） | 候选人/候选组 |
| wf_cc_task 传阅件 | instance_id；activity_code；recipient；title；context_payload；is_read/read_at | 传阅状态 |

### 3.5 定义的存储与生命周期：文件 → 数据库 → 内存 → 快照

四层存储，各有职责，不是四选一：

```
git 里的 JSON 文件         ← 编辑态事实来源：人和 AI 只改这里（PR/diff/CI/回滚全用 git 机制）
        │  deploy（校验 + 版本判定）
        ▼
数据库 wf_process_definition  ← 运行态事实来源：发布即不可变，content 列存完整图纸 JSON
        │  进程内只读缓存（key = code + major + revision）
        ▼
实例的 definition_snapshot    ← 每实例自带图纸抄本 ✓，跑起来后不再查任何定义
```

规则：不直接读文件运行（定义需要版本身份与不可变性，多副本需共享，容器文件易失）；缓存不需要失效机制（发布不可变 ⇒ 同 key 永远同内容，仅删除定义等管理操作按 key 驱逐；**不引入 Redis 等外部缓存**）；快照是第三道保险（定义表清空不影响在跑实例）。

## 4. 表达式与条件（横切能力：谁都用它，单独一章）

> 本章回答「条件写在哪些地方、每种地方用什么写法」。后面所有章节（连线、取人、超时、消息、子流程映射）一律引用本章，不再各自定义语法。

### 4.1 一种写法：CEL【v2.3 单轨化 + 位点统一 + 会签出口统一，2026-10-08】

| 写法 | 用在哪 | 现状→v2 |
|---|---|---|
| **CEL 公式** | 全部表达式位：连线条件、取人、传阅、超时改派、会签出口、子流程映射（见 4.2）；关联键随等待节点 | ✓ 全位点已接线（含会签出口——原专用语法 `">=50%"/"all"/">=1"` 退役，整数乘法精确等价：`>=N%` ≡ `task.approve_count * 100 >= task.item_count * N`；缺省不配＝该侧全票） |

**出口不可达＝技术故障【v2.3 第二十轮，初学者问答审计 D4】**：user_task 全部待办办结而两侧出口公式均未达成（绝对门槛高于实际人数、或缺省全票下投出混合票）→ 挂起＋故障单（消息含 item/approve/disapprove 三计数），拒绝静默卡死——待办清零、令牌未完、无任何信号是最坏的失败形态。配套设计期提示：出口公式「task.计数 与裸数字比较」→ WARNING `exit.bare_threshold`（建议相对式）。串行会签不受影响（下一位在守卫前已派发）；call_activity/wait 不在此列（等的是子实例/消息，非待办）。**触发票落账【v2.3 第二十二轮，多智能体对打修复】**：兜底与触发票**同事务**提交——投票命令成功返回（outcome 照常，实例转 suspended），已办行/理由/令牌计数/事件俱全，故障单三计数＝令牌持久计数（修前在投票命令内抛错致整笔回滚：任务回 ready、票与理由零留痕、故障单却写回滚前的数字）；处置＝`resolve skip` 跳过本节点，或 cancel/fail 终态——resume 对卡死节点不适用（恢复路径无命令上下文，守卫抛错、命令回滚）；模拟实例保持抛错（驱动器靠异常识别诚实停点，模拟不落故障单）。

**单轨化决策**（结构化条件组 groups 退役，理由成文）：
- procedo 的用户画像＝开发者+AI agent（engine-v1 三面同构），非低代码业务人员——
  groups 的核心受益人不在目标用户内；主流开源引擎（Flowable/Camunda 7 的 UEL、
  Zeebe 的 FEEL）均为单一表达式语言，无双轨存储格式。
- CEL 静态检查（§4.3）已追平 groups「天然合法」的可靠性优势。
- AI 生成 Spec 时写一行 CEL 比嵌套 groups 结构更自然。
- 可视化点选体验不丢：设计器将以下拉拼装**生成 CEL 文本**（辅助输入而非第二存储语言）。
- 兼容：**零兼容**（系统早期，用户拍板 2026-10-08）——不做旧格式翻译，存量模板/测试
  直接迁移；错误语义统一为求值错→技术故障（挂起+故障单，spec §8）。
- **位点统一**（同日批次）：取人（assignee/assignees/recipients 每项一表达式，字面人
  写 `'u_a'`、`originator` 魔法词退役为 `initiator`）、超时改派（fire 时求值，task.* 可用）、
  子流程映射（输入父上下文/输出子上下文；裸变量名是 CEL 子集零迁移）全部换绑
  evaluate_formula_value；取人/传阅/改派/映射求值错同样挂起+故障单；ParticipantFunctions
  双注册面退役，ExpressionFunctions（cel_vocabulary）成唯一注册面。
- **会签出口统一**（同日补刀）：原「CEL 表达不了百分比语义」的豁免理由不成立
  （`ceil(item×N/100) ≤ done ⟺ done×100 ≥ item×N`，整数乘法精确等价）——专用出口语法
  退役，task.* 计数快照注入后 approve_exit/disapprove_exit 即 CEL 布尔公式，且解锁
  复合条件（≥2 同意且 0 反对）与业务变量法定人数；缺省不配＝该侧全票（语义不变）。

### 4.2 CEL 的使用位置清单（全篇唯一清单）

| 位置 | 字段 | 示例 | 状态 |
|---|---|---|---|
| 连线条件 | flows[].condition（CEL 字符串） | `input.amount > 300 && input.urgency == "high"` | ✓ |
| 取人 | user_task/cc_task 的 assignee/assignees/recipients（每项一表达式） | `'u_chen'`、`manager_of(initiator)`、`users_with_role("finance")`（函数来自 contrib 或宿主注册，见 5.5；null/空=查无传播） | ✓ |
| 超时改派 | deadlines[].action=reassign 时的 reassign_to | `manager_of(task.assignee)`（fire 时求值，task.* 见 C.4；结果须单个非空人） | ✓ |
| 会签出口 | multi_instance 的 approve_exit/disapprove_exit | `task.approve_count * 100 >= task.item_count * 50`、`task.approve_count >= 2 && task.disapprove_count == 0`（task.* 计数快照，见 C.4；缺省＝该侧全票） | ✓ |
| 消息关联键 | 等待节点的 correlation_key | `"input.order_no"`（求值结果用于匹配） | 随等待节点 |
| 消息启动位 | start_on_message[] 的 correlation_key / input_mappings 右侧 / start_user / business_key | `payload.order_no`（求值于**消息上下文** payload.*+now，见 7.1；correlation/start_user/business_key 须 string） | ✓（7.1） |
| 子流程映射 | input_mappings/output_mappings 的右侧 | `input.amount * 1.0`（输入在父上下文、输出在子上下文求值；裸标识符缺键→None） | ✓ |
| 按数据展开 | multi_instance.items（每项一个 CEL 表达式，须返回数组，按书写顺序拼接） | `["assets"]`、`["[assets[0], assets[1]]"]`（父实例上下文求值；按子注入的 subject/item/index 在此位不可用） | ✓（2026-12-30） |
| 流程响应映射 | response.mappings 的右侧（结束时刻实例上下文求值） | `amount * 2`、`node("mgr").assignee` | ✓（2026-12-30） |
| 变量赋值 | assign 节点 mappings 的右侧（进入时刻实例上下文求值） | `amount * 2`、`'T-' + initiator` | ✓（2026-12-30） |
| 出错连线条件 | trigger=error 连线的 condition（节点出错被接住时求值） | `error.code == "GATEWAY_DOWN"` | ✓（2026-12-30） |
| 出错处置映射 | on_error 节点的 error_mappings 右侧 | `error.code`、`error.message`、`'charge'` | ✓（2026-12-30） |

### 4.3 CEL 求值语义【v2 改造】

- **变量命名空间**：`input.*`（流程契约输入）、`vars.*`（运行中变量）、`task.*`（任务快照，超时改派/会签出口位注入，见 C.4）、`initiator`（发起人 Subject，全位点注入）。
- **判断面事实目录**（expression-dataface F0–F3，2026-10-08 落地）：`now`（求值时刻，统一时钟 naive UTC，一次装配钉一时刻——组内多条公式同刻；全位点）、`instance`（实例全局事实 {id, started_at, business_key}，全位点注入；2026-10-09 内核收口批落地，模拟面试算面注入占位形状）、`prev_task`（上一站已完成任务，条件+取人位；查无不注入，静态预检温和跳过）、`node("code")`（引擎注入函数，点名查节点事实：runs/skipped/最近轮人物与票数；查无＝固定形状）、`wait`（等待结果 {result=matched|elapsed, message_name, message_id}，仅等待节点出边条件位，2026-10-09 §7.2 批）、`error`（节点错误 {code, message}，仅出错连线条件位与 error_mappings 位——节点出错并被 on_error 接住时注入；code＝NodeError 的 code，其余取原始异常类名，2026-12-30）——与变量读写面（§10 variables_updated、§11 变量三方法）互补。词汇目录权威在 `expr/catalog.py`（保留词与位点白名单表驱动），validator 规则名 `*.{name}_unavailable`。路由决策审计落 `wf_route_decision`（§14），查询面 `history.route_decisions`。
- **自定义函数**：经 SPI 端口 `ExpressionFunctions` 注册（第 9 章），**必须声明参数与返回类型**（词汇表 one_user/users/groups/mixed/bool，兼容性检查见 5.5）。**内核函数注册表出厂为空**——取人词汇全部由宿主注册（v2.1 定稿，理由见 5.5）；`procedo.contrib` 便利包提供 `manager_of` / `manager_chain` / `manager_at` / `users_with_role` / `users_in_org` / `has_role` 六个常见词汇，纯基于 OrgDirectory 端口实现，一行代码挂上。
- **设计时检查**：`validate` 阶段做 CEL 静态检查（**全位点**，validator_conditions）——
  编译护栏/引用未声明变量/未注册函数与参数个数直接报错（K8s CRD 校验同款体验）；
  取人与改派位的根调用另做 returns 类型对位（谓词 bool 误用发布期即拦）。
- **运行时限制**：非图灵完备；表达式长度上限 2KB、二元运算链 ≤256 项、变量序列化 ≤1MB（P0-1 决策护栏；进程内硬超时为已知缺口）。
- **数值提升**（2026-12-30，偏离 CEL 规范的便民规则）：整数（int/uint）与小数（double）可以直接混算——运算符两侧
  一整一小数时支持直接运算/比较（`expr/numeric_ops.py`；接入点唯一＝`expr.cel._evaluate`
  并入函数表，宿主同名函数优先）。覆盖算术五个、比较四个、相等两个（`21 == 21.0` 为真）、`in`（全数值列表）。
  **比较精度边界（F-P1-04）**：混型相等/大小/`in` 按精确数学值比较（不把整数 `float()` 截断，`9007199254740993 > 9007199254740992.0` 为真）；
  **算术结果仍返回 double**——超过 2^53（`9007199254740992`）的整数参与算术存在二进制浮点舍入（雪花 ID / 大整数主键比较请直接与整数字面量或整数字段比，避免经 double 算术中转）。
  CEL 规范本不自动转换（`amount * 0.5` 运行期「no matching overload」），而设计期不做类型推断——发布能过、跑到才炸；
  cel-python 另有两处静默算错（`amount / 2.0` 按整数除法得 10、`amount % 0.5` 得 0）。**三条边界**：整数之间零变化
  （`amount / 2` 仍是整数除法）；**小数除以零一律报错**（cel-python 对 `0.5 / 0.0` 给 inf）；**小数取余报错**。
  非数值运算（字符串/列表/时间/时长/逻辑）与原生逐条对照一致；公开面零变化。
- **P0-1 先做 PoC**：cel-python 的函数注册/类型检查/性能验证；不达标换 cel-expr-python（C++ 绑定），本章接口不变。

## 5. 任务：人工任务与系统任务（定义清楚，不许含糊）

### 5.1 人工任务（user_task）

**一句话定义**：流程走到这个节点就**停下来**，等一个（或一组）人在界面上做出动作——同意、驳回、转办——之后才继续。人工任务自己**不执行任何代码**，它只是「等人」的占位，外加一张给操作者看的数据卡片（context_payload）。

**怎么产生**：令牌进入 user_task 节点 → 行为按取人字段算出参与者 → 每人（或会签每人）生成一条 wf_task + 候选关联 → 发 `task_created` 事件 → 令牌停住。

**怎么算完成**：

- 单人节点：assignee 调 complete（带 output，按 3.2 契约校验后写入变量）→ 令牌离开。
- 会签节点：按 approve_exit/disapprove_exit 判定（CEL 公式，4.2）——比如 `task.approve_count * 100 >= task.item_count * 50` 且 3 人中 2 人同意即过；驳回出口同理；缺省不配＝该侧全票。
- 驳回：outcome=reject，令牌按 reject_target 回退（未配则回上一人工节点）；被驳回的任务复活=生成**新**任务行，旧行进历史（cause_token_id 关联）✓。**复活圈定「最近一轮」【v2.3 定稿，2026-10-09 拍板】**：复活名单＝目标节点**最近一个已完结令牌**名下的表决行办理人（按 token_no 取最大；口径见下「表决行」条款【第十九轮】——无完结令牌才回退到该节点全部表决行历史）——多轮驳回时名单不随轮次膨胀。与主流引擎的**刻意差异**在此声明：BPMN 系引擎（Camunda/Flowable 等）重入活动时按定义**重新解析**办理人（人可能换、离职者自动剔除）；procedo 复活**原办理人**——驳回就是退回给原审批人重新表态，这是国内审批语义，不是缺失。兜底：原办理人名单为空（如首节点发起人）时走正常表达式解析。**驳回落点豁免自动通过【v2.2 成文】**：驳回产生的令牌、经 manual_participants 定格的参与者**不应用** auto_pass_* 策略——否则「发起人驳回→重新提交→又被 auto_pass 跳过」原地打转；现状由解析器 manual 短路隐式实现（participants/resolver.py），此处升格为语义保证，防未来重构丢掉（对标产品同规则）。

**任务动作全集（每个都是 API，详见第 11 章）**：claim（从候选里认领）/ unclaim / complete / reject / transfer（转办，保持待办换人）/ assist（委派：生成 task_type=assist 的子任务， root_task_id 指回原任务，原任务保留在负责人名下；**主任务终态（complete/reject）同事务收口其协办待办，outcome=assist_cancel【v2.3 第一批】；只收口本主任务链（root_task_id），并签同令牌下他人发起的协办不动【v2.3 第二十五轮】**）/ complete_assist（受托人交还）/ add_countersigner（加签）/ consult（咨询【v2.3 第三批 A8】：生成 task_type=consult 的意见任务——「先收集意见、原办理人最后拍板」的两轮形态；意见不占票；咨询期间主任务软挂起，全部交回自动解禁并发 task_consult_finished 事件；对应 AI 场景「AI 给建议、人拍板」。**行业修正**：不抄 C7 delegation 的 assignee 轮转——派生独立工作项更现代，且 C7 的门禁不是硬门禁）/ complete_consult（交回意见：outcome=agree/reject 均为意见，不进会签计数）/ withdraw（撤回本人的已办，见下）。

**动作表与 available_actions【v2.3 第二批 A1】**：动作可用性由**引擎的动作表**声明——按 `(state × task_type × 认领态)` 三维判定（tasks/actions.py，形态为 操作×状态 声明表；**不是**节点级配置——BPMN 无此位置、主流引擎不做节点级动作白名单）。`TaskInfo.available_actions` 由服务端算完下发（已认领的审批任务＝complete/reject/transfer/assist/add_countersigner/consult/unclaim；候选任务＝claim；协办任务＝complete_assist；咨询任务＝complete_consult【v2.3 第三批】）——**主流引擎均不下发此面**（C7/C8/Flowable 的任务响应逐字段核实无 permissions 字段），AI/前端拿到任务即知能做什么，属三面同构的差异点。分组借 Camunda 8 动词切分：work（complete/reject＝出结果）与 dispatch（transfer/assist/add_countersigner/claim/unclaim＝转移办理权）；**谁能做属宿主权限（M-A/插件），表只回答"这个任务当前允许哪些动作"**。

**撤回（withdraw）【v2.3 第三十八轮定稿，behavior-withdraw-redesign.md】**：撤回＝已办理人收回本人当次 `approval + agree`（`person_key` 互认 `user:` 前缀），流程回到本人节点重办；仅限表决行（咨询/协办/reject 不可撤），同一原票只可撤一次（守卫改查 `wf_task_history` 的 `outcome="withdrawn"` 行而非扫 outbox）。**仅当前有效轮可撤【2026-12-31 拍板】**：源节点存在 `token_no` 更大的后续已运行/在跑轮次令牌（驳回重报/循环回边等非本票撤回重建令牌）时拒绝跨轮撤旧票，保证单人节点单活跃令牌线；同源多票并入既有撤回重建令牌不受此限。**追加留痕（append-only）**：不 UPDATE 原 `agree` 行，追加独立 `outcome="withdrawn"` 历史行（`task_id` 指向原任务、`context_payload.target_history_id` 关联原行 id），并发 `task_withdrawn`（保留旧键，追加 `new_token_id`＝重建待办所在令牌 id 恒非 None，原地减票时＝原令牌 id 而旧键 `new_token` 为 None；另含 `new_task_id/withdrawal_history_id` 等）；`vote_criteria()` 统一排除已存在同 `task_id` 撤回行的表决，故 `prev_task`/`node()`/复活名单等有效表决消费方自动不再认该票，历史时间线仍按时间顺序完整呈现「同意→撤回→再同意→再撤回」。**重跑语义（废下游进展闸门）**：引擎不做「下游有进展就不许撤」的业务裁决（业务权限归宿主）；`replay_safe` 标记 deprecated 仅为第三方兼容保留，不再用于拦截撤回。撤回时计算影响集合（源令牌 + 源节点下游盆内未完令牌 + 源令牌 `token_no` 之后的已完结下游令牌），取消下游未完令牌（`call_activity` 级联取消未结算子实例树），下游已完结令牌保留留痕并在流程再次到达时**正常重跑**；并行兄弟分支不在下游盆内不受影响；实例变量不回滚。**普通节点重建**：原令牌未完且非串行时减 `approve_count` 原地建本人待办（重绑时限）；原令牌已完结时优先并入既有撤回重建在办令牌，否则新建令牌手动名单重建。**并行会签完结后撤回继承计数基数【v2.3 第三十九轮】**：行为声明 `WithdrawRebuildPlan(strategy=RebuildStrategy.PARALLEL_INHERIT)`【第四十轮起由策略 `ParallelInheritRebuildStrategy` 承载】且原令牌经同意侧完结（`approval_exit="agree"`）时，重建令牌继承原轮 `item_count`/`disapprove_count` 与 `approve_count-1`，只重开撤回人一席，其余人的票保持有效、不重办——否则绝对门槛出口（`task.approve_count >= 2`）在单席重建令牌上永远不可达，办结即「出口不可达」挂起。`wf_token.count_base_token_id`（Alembic `0012_token_count_base`）记录基数来源；后续撤回并入继承令牌时**分母不增、同意数递减**（被撤的票已在基数里），非同源令牌的并入仍走席位+1。令牌未完结时仍同令牌减票、不继承；否决侧完结的轮次不继承（保持单席重建）。边界：继承后分母为原应办数，显式配置「全票否决」类按全量分母的否决公式在只剩撤回人重投时可能不可达，由出口不可达兜底挂起+故障单，不静默卡死。**串行会签后缀重建**：允许串行撤回；行为 `plan_withdraw_rebuild` 声明 `strategy=RebuildStrategy.SERIAL_SUFFIX`（`SerialSuffixRebuildStrategy`）与 `participants` 后缀名单（取自 `wf_token.serial_roster` 快照，转办/加签同步维护，存量 NULL 快照按已办历史+现时名单惰性回填），取消源令牌后统一新建令牌按 `serial_roster[index:]` 从第一棒重办，上游已办者不重办。**节点撤销契约**：`NodeBehavior.on_withdraw(ctx, reason)`（源收 `source_withdrawn`、受影响下游收 `upstream_withdrawn`）默认空实现，不得改变路由；`performs_external_work=True` 且未覆写时注册阶段发一次 WARNING。钩子每次在独立保存点内执行，失败回滚保存点并同步截断事件缓冲、恢复命令归因/变量 before 快照/延迟故障单清单，**不阻断撤回**——撤回照常提交并落 `node_withdrawn`（effect 仅描述当前事实 source/cancelled/completed，不承诺未来 replay）与 `node_withdrawal_failed`（含 error 详情与 actor）事件。外部补偿首选 outbox 消费者异步幂等处理；允许钩子里直连外部系统（best-effort 自担）。模拟实例跳过 `on_withdraw` 且不投 outbox。**等待节点防重按轮次作废**：受影响令牌上的订阅行（含旧 matched）置 `superseded` 留痕不删行；`publish_message` 与 `correlate_message` 的 `message_id` 防重均排除 `superseded`（正常未撤回 matched 仍防重，消息启动定格不被作废），使重跑的新订阅不被旧轮次定格吞消息或误回放旧回执。撤回仍归类实例修改类动作，开放面业务授权归宿主。**撤回重建策略注册表【v2.3 第四十轮】**：`WithdrawRebuildPlan` 收敛为纯数据 `{strategy: RebuildStrategy | str, participants: tuple[str, ...]}`（`mode`/`reject_flag`/`inherit_counts` 字段退役），重建算法迁入 `EngineConfig.withdraw_strategies`（`WithdrawRebuildRegistry`，内置四种策略对象）——引擎 `task_rework` 只读策略 `cancels_source` 属性并调用 `strategy.rebuild(kernel, ctx, request)`，对策略名与重建形态零分支；第三方注册自定义策略名即可扩展新撤回重建形态。
**任务状态（对齐现状存储，不新增状态列）**：活表 state ∈ `ready | completed | cancelled`；「已认领」＝ ready 且 assignee 已固定（不设独立 claimed 态）；终态语义在历史的 outcome 里（agree/reject/transfer/auto_pass/withdrawn/assist/assist_cancel/cancelled；✓ 现状值 + v2.3 增 assist_cancel）。已被他人认领再认领 → `TaskNotAvailableError`。

**动作的票数语义【v2.3 定稿，2026-10-09 拍板】**（会签计数 item_count/approve_count/disapprove_count 只被下列动作改变）：

- **transfer（转办）＝票随人走**：原任务归档为 transfer（不计票），新任务完成后正常计一票——即「这一票由被转办人代为行使」，审计上谁代行有记录。转办不增加也不减少应办总数。
- **add_countersigner（加签）＝加签人各占一票**：item_count 随名单同步增加，每个加签人完成即计票——加签是「增加表决权」，不是「只增加把关人」。**基名单＝加签时刻现时求值**（节点取人表达式当下重解析 ∪ 旧手动名单 ∪ 新人，非进入时快照——组织/变量在节点存活期变化会带来名单漂移，为明文语义【v2.3 第二十轮，审计 D3】；快照语义列 v2.4 议题）。**分母与可办名单同口径【v2.3 第二十二轮，多智能体对打修复】**：现时求出的基名单经创建同款的委托替换后再算 item_count（修前按表达式原始名单算——有委托的会签创建时已替换+去重，一加签分母虚高，全票/缺省出口永远差一票）；**第二十五轮补上「发起人席位移交」同口径**（与创建同管线：席位移交 → 委托替换；上级已在名单时创建撤掉发起人席，加签少这一步同样分母虚高）；存下的名单仍是原始人名，复活时按当时的策略/委托再替换。**加签人与门槛【同轮，设计定案】**：出口公式说了算——全票（`approve_count >= item_count`，加签人计入 item_count）或相对比例下，加签人是必要票；绝对门槛（如 `>= 3`）下，门槛达成时尚未投票的席位（含加签人）由引擎自动通过归档（outcome=auto_pass、reason=exit_reached）——绝对门槛的含义就是「票可以被门槛吸收」，要让加签人必审请用全票/相对出口（设计期 `exit.bare_threshold` 告警文案同步提示）。若业务想要「只要意见、不改票权」的形态，用 consult（咨询，已实装【v2.3 第三批】：意见任务 + 主任务软挂起）或 assist（协办，不挂起主任务），两条路天然分流，不引入按加签组归并票数的机制（对标产品按加签组归并算一票的形态不采纳——行业对拍：主流引擎无票数概念，无从对齐，且归并会让 item_count 与任务行数失去对应）。
- assist/complete_assist 不计票（委派是「看一眼/搭把手」，不改变节点完成条件）✓ 现状。

**表决行（名单类查询的统一口径）【v2.3 第十九轮，2026-10-10 拍板】**：任务历史行记录的是「任务行的终结」而非「人的表态」——转办、协办、咨询、会签出口自动通过都会落行，但都不是一票。「**表决行**」＝审批类任务（task_type=approval）＋真实表态（outcome ∈ agree/reject；超时代投经 complete 落 agree，acted_by=system:timeout 留归因）。五个名单类查询位统以此口径（单一谓词 `tasks/vote.py`）：① 驳回复活名单；② 判断面 prev_task / node() 的「最近任务/最近轮人物」；③ auto_pass_participated；④ auto_pass_previous；⑤ 撤回下游进展判据①。**两处裁定**：auto_pass（机器代投）不算表决——复活不拉、参与不算，一次代投不得滚成终身代投；转办人不算「已参与」——票由被转办人代为行使（上文 transfer 条款），多问一次人优于替人投一票。串行会签下一棒另用「**轮次消耗行**」口径（审批类且已终结：transfer/auto_pass 也算消耗、不重派；协办/咨询不算——否则吞掉下一棒致无声死锁）。走查背景：此前六处消费方各自 `outcome != "cancelled"`，转办/协办/咨询行渗入名单——单人节点挂起、会签应办数膨胀、prev_task 读到协办收口行改变路由、跳过策略静默代投、串行会签无声死锁、撤回误拦（六例实测，回归 `tests/semantics/test_outcome_semantics.py`）。

**超时【v2.2 定稿：deadline 列表形态，对齐 WS-HumanTask】**：任务可挂一组有序动作 `deadlines: [{after_minutes, action}]`（自进入节点起算，after_minutes 必须为正整数，同一节点上限 8 条；**自然分钟直算到期时刻**（`now + after_minutes`；【v2.3 第二批定稿】after_minutes 恒为自然分钟——历史耗时全行业一律墙钟、零引擎按人算日历，双日历口径不做，WorkCalendar 死端口已删除（见 §9）；将来若需工作日口径，按 Flowable 形态重立：节点级具名日历+引擎级注册表+发布期校验名字）。动作枚举五种：

| action | 行为 |
|---|---|
| notify | 提醒，不处理（多条 notify deadline＝多级预警：T-3 天、T-1 天…各提醒一次） |
| reassign | 按 4.2 CEL 表达式改派人（超时求值可用 task.*） |
| escalate | **目标由图纸给**（`escalate_to` CEL 表达式，必填）：求值出人 → 升级改派并记 `task_escalated`；求值出空 → 故障单，不静默丢。引擎不含「上级」概念（spec §5.5 分工铁律）——科层组织图纸写法 `escalate_to='manager_of(task.assignee)'`【v2.3 第十四轮】 |
| auto_approve | 自动通过 |
| auto_reject | 自动驳回 |

- `auto_approve`/`auto_reject` 会终结节点等待，之后的 deadline 不再触发；`reassign`/`escalate` 改写等待人后，剩余 deadline 继续对新任务计时。
- wf_task.due_at 物化首条 deadline 的到期时刻（due_before 过滤与排序用，§12）。
- **现状 `TimeoutPolicy{due_minutes, strategy}` 是单条 deadline 的退化形态**（strategy=notify → `[{after_minutes, notify}]` 一一映射），validate 兼容读取旧字段、semantic diff 视两种形态等价。
- 形态依据：WS-HumanTask 1.0（OASIS 标准）即「多 deadline 各挂 escalation（notification / reassignment）」；个别 SaaS 实现把预警水位写死成五个字段，属劣化形态。Camunda 7/Flowable 无内建人工任务升级（要边界定时器＋监听器自搭），procedo 直接取标准形态。
- 实例级时限是**另一个字段**（图纸顶层 `deadline`，第 7 章），不混在任务 deadlines 里。

**AI 的位置**：assignee 可以是任何主体（人/AI/外部系统），一律裸 id 字符串——引擎不区分、不记录主体类型（是不是 AI 归宿主身份系统）。AI 领待办/办理/驳回与人同一条路；引擎与目录不提供任何 AI 专属设施（身份表/凭证/状态机/问责链均不设）【v2.3 第十七轮：Agent 域整体移除】。谁有权限点，属权限插件（M9），内核只记事实。

### 5.2 系统任务（service_task）

**一句话定义**：流程走到这个节点由**程序自动执行**一段动作，不需要人参与。执行体分两种形态：

| 形态 | 怎么跑 | 适用 |
|---|---|---|
| **引擎内动作（action）**✓ | 图纸写 `action: "send_slack", params: {...}`，动作是注册进 HandlerRegistry 的 Python 函数，引擎调它 | 和宿主同进程的轻动作 |
| **外部 worker 领取**【v2 新增】 | 节点声明任务类型（如 `job_type: "http_call"`）→ 引擎生成一条 wf_job → 外部程序（脚本/AI 代理）**领走执行、干完汇报** | 重活/异构技术/独立部署 |

**外部 worker 的领取-汇报协议【v2】**（对齐 Zeebe 语义）：

1. `activate_jobs(types, max, visibility_timeout, request_timeout)`：批量领活。领到即「租」住（写 worker_id + lease_until）；
2. 干完 `complete_job(job_id, output)`；失败 `fail_job(job_id, error, retries, backoff)`——还剩几次重试由 worker 自己报；
3. **租约到期没交货 → 别人可以重新领，原持有者亦不可再汇报**【第四十四轮批 1：过期即拒、不自动续租——唯一真实口子是「过期且无人重领时原持有者仍可交差」】。因此交付语义是「至少一次」，worker 必须自己幂等（文档级承诺，写进 AGENTS.md）；
4. 重试参数：默认初次 1 秒、每次翻倍、单次上限 100×初次、默认最多 3 次（与现状 max_retries=3 一致）；次数耗尽 → 死信 + 故障单。

**失败不重试的口子**：`non_retryable_types` 可配错误类型清单，命中直接进故障单。

**出错处置（on_error）【2026-12-30，飞书 aPaaS 对拍借鉴件；设计=assign-and-error-handling-design.md】**：
service_task / call_activity 可声明出错处理——缺省 `fail` 不变（技术故障整笔回滚、挂起、故障单）；
`continue`＝节点进入段（声明式 on_enter + 行为 on_enter）在存档点内执行，失败**回滚到进入段之前**
（handler 写了一半的变量、嵌套命令建的行、子实例、路由审计行全部撤销；令牌与 node_entered 保留）
后照常完结、走普通出边（节点等于没做成——下游要知道出过错靠 error_mappings 写的变量）；
`route`＝回滚后在出错连线（`trigger=error`）上按 `first_match` 匹配：条件出错边按声明顺序优先求值
（`error.code`/`error.message` 分流），命中取第一条；全部条件边未命中才走无条件出错兜底边（与兜底边声明位置无关），**无一命中＝未被接住**（按原错误挂起）。`error_mappings` 在处置时刻求值写入实例变量
（写方 `node_error_mapping`）。处置**不落故障单**（故障单＝需要人介入），落 `node_error_handled` 事件 +
一行路由决策（`mode=on_error`，快照带错误码/消息）。命令级缓冲随回滚复原（区间内事件不投 outbox、
新触及的实例退出归因集合、变量改前快照复原、handler 内嵌套命令失败的延迟故障单作废）。
`call_activity` 的出错处理覆盖**子流程在启动命令内失败**（含子流程首节点即失败整笔回滚）——子流程进入
人工等待后再出故障属故障单域（子挂起、父等待，管理员 resolve）。handler 抛 `NodeError(code, message)`
（`procedo.api` 导出）带码出错，出错分支按码分流不必解析消息文本。只属于会调用外部代码的两种节点——
其它节点的失败是图纸/配置缺陷，兜底分支救不了（设计期 `on_error.kind_unsupported` ERROR）。

**当场重试（retry）【第四十四轮批 2，同步异步收口】**：`service_task` 可声明 `retry: {max_retries, backoff_seconds}`
（缺省不重试）。动作失败时在**同一命令内**原地重试：每次尝试包一层存档点并复原命令级缓冲
（`engine/pipeline/command_mark.CommandMark`——与 on_error 处置同一份复原清单，单源），失败尝试的库内写入、
事件、变量留痕全部回滚；退避走真实时间（不推进 `config.now()`），逐次翻倍、单次上限 60 秒；全部失败才抛
`EngineExecutionError`（消息带「已当场重试 N 次」）交给既有 on_error。只治「几秒内能完」的抖动——重试期间
流程事务不提交、发起方请求一直挂着；长耗时 / 跨进程重启的活仍走手工接线（handler 内 `create_worker_job` + `wait`）。
幂等键字段**不做**（第二轮复核）：去重责任在被调用方 / handler，引擎只保证整笔重放 / 当场重试时变量已回滚。
预置调用器 `procedo.contrib.callers`（`sql_execute` / `http_request`）是实现例子不是契约、不做留痕，见该模块 docstring。

### 5.3 两个辅助节点

- **传阅（cc_task）**：给某些人「看一眼」，生成传阅件（可标已读），**不产生待办、不卡流程**（恒 any 推进）✓。
- **子流程（call_activity）**：把另一个流程定义当一个节点调用。父等不等由 `wait_for_completion` 决定
  （缺省等＝子实例结算才继续；不等＝发起即走、不回传），子是否绑父树由 `independent` 决定（缺省绑树；
  独立子不参与父级联、归属仍经 parent_id 可查）【第四十四轮批 1】✓；input/output mappings 做变量进出（右侧写 CEL 表达式，4.2）。

### 5.4 主体（Subject）：统一写「一个人/角色/代理/部门」

**两种字段两套写法【v2.3 第十四轮口径修正】**：
- **人字段写裸 id**（规范写法）：`assignee` / `candidate_users` / `recipients` / `start_user` 等指向具体人的位置写目录里的 id 原样（`u_zhang`、`bot1`；AI 代理同写法）【v2.3 第十六轮：`agent:` 写法已零兼容删除】。
- **组字段带前缀**：`candidate_groups` 写 `role:{name}` / `org:{code}`——前缀是**组引用的类型标签**，引擎与目录实现都按 `split_group` 解析（`org:` 即部门树，认领时按目录判断归属）。

**`user:` 前缀的地位（诚实口径）**：前缀**在部分路径上互认**、并非全局归一——
- 互认（已实现）：候选判定（`tasks/candidates.py::person_key` 剥前缀比对，认领守卫与候选查询维度共用）、任务查询非空 `assignee` 过滤（`assignee_query_values`，F-P2-06）、目录 `manager_of`（两种物化都剥）；
- **不互认**（原样字符串比较）：委托替换、`auto_pass_originator`、`originator_to_manager`、`handled_assignees`（串行换棒已办过滤）、认领后的 `assignee` 比对（含 `unclaim` 对认领人的核对，另 `serial_roster_of` 回填与席位快照去重亦为原样比较）。

因此混写（同一人在不同字段一半带前缀一半不带）在互认路径上看着正常、在不互认路径上静默错过（如发起人自动通过失效）。**推荐一律裸 id**；要全库归一需在引擎各比较点统一走 `person_key`，属独立批次。

**挂账 backlog（2026-12-31 拍板登记，暂不改运行代码）**：人 id 比较点统一 `person_key` 独立批——覆盖 `unclaim` 认领人核对、`handled_assignees` 换棒过滤（含 `user_task.on_task_completed` 成员判断）及 `serial_roster_of` 回填/席位快照去重，并统筹其余不互认路径。归一前 `unclaim` docstring、`docs/API.md` 与手册 06 已明示：认领与取消认领入参当前须保持原字符串写法一致，建议统一裸 id。

（此前 §5.4 曾要求人字段也带 `user:` 前缀，但引擎多数路径从不解析它——两个目录实现当时一个认一个不认，是一句引擎不兑现的承诺。前缀的实际价值在组引用：它是类型标签。人是不是 AI 由宿主目录决定，不走字符串装饰，引擎也不记录该事实【第十七轮：acted_as_agent 标志已随 Agent 域移除】。）

内核**不存**用户表、不校验人是否存在（对齐 C7 IdentityService 惯例）；表达式里的取人由宿主注册的函数完成（5.5），引擎需要的「人↔组」关系判断走 OrgDirectory 端口（第 9 章）。

**宿主视角使用模型（三句话）**：进——发起时给 `initiator`，节点取人要么图纸直接写 Subject、要么从契约输入（`input.approver`）拿、要么注册自定义函数教内核算；记——token 表记走到哪个节点、task 表记谁在办、history 表记谁办过（含身份快照，5.6）；出——查询 API（我的待办、实例详情、搜索）随时读这些事实。内核是「只认 id、不管 id 是谁」的流转记账引擎。

### 5.5 参与人解析：类型系统【v2.1 定稿：函数零内置，内核只保语法】

**分工铁律**：取人词汇（组→人的函数）全部由宿主注册，**内核注册表出厂为空**；内核只保留「语法」——类型词汇、注册契约、兼容性检查、传播规则。理由与节点注册表同源：官方不该在表达式求值器里焊死词汇（师徒制、项目制组织根本没有 manager），且内置表与类型枚举必然漂移（v2.0 的 org 返回类型缺口即例证）。

**类型词汇（参数与返回共用，另含 CEL 原生标量 string/number/boolean/list/map）**：

| 类型 | 含义 | 形态 |
|---|---|---|
| one_user | 单个人，查无可为 None | Subject 字符串 |
| users | 多个人（已展开） | list[Subject] |
| groups | 组引用（未展开） | list[Subject]，元素限 role:/org: |
| mixed | 混合集 | ParticipantSet |
| bool | 谓词 | 布尔 |

数据形态统一为 `ParticipantSet`（one_user/users/groups 由引擎自动提升）：

```
ParticipantSet = { subjects: [<id>],             # 具体主体（人/AI 代理的裸 id，已展开）
                   groups:   [role:*|org:*] }    # 组引用（未展开，保留动态性）
```

**两个槽不可拍平**：组引用在候选制下不展开（明天入组的人能认领明天的待办），指派/会签制下展开定格（快照语义）。组展开＝**直接成员，不含子部门**；要含子部门，宿主注册递归函数自行实现。

**注册契约**：宿主经 `ExpressionFunctions` 端口（第 9 章）注册，必须声明参数与返回类型，校验器做使用位置兼容性检查（P0-1 PoC 验证点：类型签名喂给 CEL 静态检查）：

```python
register("team_leader",  fn, params=["one_user"], returns="one_user")
register("on_call",      fn, params=[],           returns="users")
register("finance_path", fn, params=[],           returns="groups")
register("approvers_of", fn, params=["one_user"], returns="mixed")
```

**`procedo.contrib` 便利包**（可选，一行挂上，纯基于 OrgDirectory 端口实现）：`manager_of(one_user)→one_user`（返回其上级；吃 `org:` 返回部门负责人——数据由宿主目录自定；吃 `role:` 设计期报错）、`manager_chain(one_user, number)→users`（沿管理链上溯；n>0 取第 n 级、n<0 直到顶层）、`manager_at(one_user, number)→one_user`（只取第 N 级上级；链不够长返回 null）、`users_with_role(string)→users`、`users_in_org(string)→users`（部门直接成员——取人位按部门展开的唯一写法【第十八轮】）、`has_role(one_user, string)→bool`。负责人类词汇（org_of、dept_leader 等）若目录无端口支撑，由宿主注册。

| 使用位置 | 接受的返回 | 引擎行为 |
|---|---|---|
| assignee（单人） | one_user | 进入节点展开定格为 1 人；空 → no_participant_policy；**多人＝错误**（`ParticipantCountMismatchError`【v2.3 第十八轮】） |
| assignees/会签 | users、mixed | 展开定格为 N 人；**未声明 multi_instance 而解析出多名＝错误**——宽松并行退役，多人必须显式声明会签【v2.3 第十八轮】 |
| candidate 槽（candidate_users ∪ candidate_groups 联合声明） | users、groups、mixed | mixed 自动拆槽：subjects 计入 candidate_users，groups 计入 candidate_groups；groups 保留引用，认领时再展开 |
| 连线条件 | 表达式整体必须为 bool | 见下 |

**连线条件三规则**（条件不操作集合结构，只比较与谓词）：① 单主体是字符串，`==` 直接可用；② 多人集合是字符串列表，`in` 成员测试可用；③ 组的问题用谓词：`has_role(vars.last_handler, "finance")` 返回 bool，不把组展开进条件。

**查无结果的传播（语义契约，宿主函数须遵守）**：函数查无一律返回 None/空集合，**不抛异常**；组合表达式中 None 短路传播（整个取人表达式结果为空）；落到取人位置后走 no_participant_policy。异常只留给「目录服务不可用」类技术故障 → 故障单（对齐第 8 章错误二分）——抛异常的宿主函数＝宣告技术故障，引擎照此处理。

**规范化（引擎统一处理）**：None→空集合；空集合→no_participant_policy；subjects 槽出现 role:/org: → 设计期报错（写错槽，规则 `participant.group_in_subjects`——**第十八轮兑现**，字面量级静态检查，表达式求值结果不可静态预判）；去重＋按字符串排序（目录返回顺序不可信，排序保证解析结果确定、审计可重放——重放靠任务定格快照＋走线记录，不重新取人；实现为保序去重，排序为后续项）。

**检查强度（诚实声明）**：Subject 在 CEL 里本质是 string，静态检查只保证「是个字符串」，不保证「是合法 Subject」；槽合法性由运行时规范化兜底（上一条）。

| 求值时机 | subjects | groups |
|---|---|---|
| 进入节点（指派/会签） | 展开定格进任务 | 同样展开定格 |
| 进入节点（候选制） | 定格为候选 | 保留引用，认领时展开 |
| 超时 reassign/升级 | 重新求值（可用 task.*，见 C.4） | 重新求值 |
| 条件求值 | 即时比较 | 走谓词即时 |

（位点统一注：assignee/assignees/recipients 为**进入节点**逐项 CEL 求值；会签出口在**每次办理后**以当前计数求值；子流程输入映射在子实例启动时按父上下文求值、输出映射在子完结时按子上下文求值；静态检查对全位点同一套——见 4.3。）

### 5.6 身份快照（actor_context）【v2.1 新增：审计的严肃性要求】

**问题**：流程审计要回答的不只是「当时是谁审的」，还有「**他当时是谁**」——岗位、角色、部门。组织数据在宿主那边且会变，一年后光有 `user:zhangsan` 和时间戳，答不出「张三凭什么有权限批这笔单」。

**机制（内核管定格的时机，宿主管定格的内容）**：

- 任务完成的**事务内**（complete/reject/transfer/auto_pass 等所有动作），引擎调 `OrgDirectory.snapshot(subject)`，把返回 dict **原样**存进 `wf_task_history.actor_context`（JSON 袋，上限 4KB，超限拒收）；内核不解析、不校验、不理解内容。
- 默认实现返回 `{}`（裸跑/单测不受影响）；想要完整审计的宿主自行实现，存什么、存多细是宿主的审计策略（如 `{"dept", "title", "roles"}`）。
- 必须在完成事务内定格：事后补录存在时间窗口，组织一变补出来的就是错的；history 本来就 append-only，写入即不可篡改。
- 归因只有一条：`acted_by` 记实际操作者字符串（人/AI 一律裸 id，引擎不区分）。

**可选加强（记下不做）**：身份快照解决「他是谁」，审计有时还要「**为什么是他**」——assignee＝`manager_of(张三)` 定格成李四，一年后上级已换成王五。同款机制可在节点解析参与人时把解析依据（当时的上下级关系）一并定格，成本略高，待真实需求出现再做。

## 6. 流程定义的版本与发布【v2 定稿】

### 6.1 哲学三句与一个承诺

**发布即不可变；实例钉快照；默认不迁移。**设计承诺：**运行中实例只读自己的 definition_snapshot，定义表对它们只写不读**——定义被更新甚至删除，在跑实例无感。**start 永不读磁盘**：启动事务内 SELECT 最新 published（数据库），磁盘文件未经 deploy 对运行时完全不可见，变更边界＝deploy 时刻（deploy 前新实例全走旧版、之后全走新版，无意外分裂；漏部署检查靠 definition_drift 对账，不靠引擎监听文件——自动部署属 CI 职责）。由此推出：进程内定义缓存（key=code+major+revision）永不失效，**无缓存一致性协议**（无 TTL/无失效广播/无外部缓存）；多副本不需要 LISTEN/NOTIFY（PG 的留作未来优化）；`start(code)` 不带版本时在启动事务内现查 latest published——**运行中程序不需要感知定义更新**，展示与对账需求由事件+查询满足（6.5）。

不迁移的立场（用户定稿）：迁移不做；逃生门＝开发人员自行改库（文档须明确哪些表能动及后果，优先引导用 move_token 做单实例手术）。适用边界：实例生命周期以天/周计的审批场景；数月级长流程超出本设计假设。

### 6.2 状态机与 draft 的取消【v2 定稿】

状态只有两个：`published`（活跃，接新实例）→ `retired`（不接新实例报 `DefinitionRetired`，在跑跑完，行保留）。**DB 无 draft 状态**（终态砍掉，单一事实源：编辑态在 git/设计器本地）；对现状 draft/published 的迁移随 P0-4 处理。恢复 retired＝重新 deploy 同内容为新版本。版本号：`code + major + revision`，同 code 允许对老 major 继续发 revision（维护分支）；新实例默认最高 published，可显式钉版本启动——**只给 major 时取该分支最新 revision，revision 不可单独指定【第二十六轮】**。

### 6.3 破坏性判定：机制、默认规则、输出、时机

- **机制**：每条规则＝semantic_diff 的检查器（注册式，同节点注册表哲学）；默认六条，宿主可加严/放宽；deploy 可 `force_major`/`allow_minor` 覆盖（**必须带 reason**，进事件）。
- **默认规则**（与已发布最高版本比对）：R1 input 契约破坏＝required 扩大或既有字段类型变化（含收窄、enum 缩小）；R2 索引契约破坏＝searchable 集合变化；R3 节点身份破坏＝已发布节点 code 被删或同 code 节点 kind 改变；R4 拓扑语义破坏＝任一节点入边集合变化；~~R5 调用方式破坏~~【第四十四轮退役：定义顶层 `invocation` 已删除，编号不复用】；**R6 响应契约破坏【2026-12-30】**＝响应输出字段被删 / 响应 schema required 扩大或既有字段类型变化（加字段、放宽不算）。semantic_diff 同步列出 response.mappings/code/message 的变化。
- **输出（可解释硬要求）**：`VersionVerdict{next_major, next_revision, breaking, triggered_rules:[{rule,detail}], content_hash, identical_to?, override?}` → 进 deploy API 响应、事件载荷、日志；AI 可先跑 verdict 预演（只判定不落库）。
- **时机**：deploy 事务内、写库前判定；内容哈希与某已发布版本相同 → **幂等去重**（不产生新版本、返回既有版本号、**不发事件**）；并发撞车由 (code,major,revision) 唯一索引兜底重试。

### 6.4 定义生命周期事件（outbox 投递，instance_id 为空）

| 事件 | 载荷 | 触发 |
|---|---|---|
| definition_deployed | code, major, revision, breaking, triggered_rules[], content_hash, published_by, is_new_code, override? | deploy 事务提交 |
| definition_retired | code, actor, reason | retire 提交 |
| definition_purged | code, actor | 物理删除提交（仅 CLI --force，且校验无实例引用该版本） |

### 6.5 感知更新的五种姿势与 CRUD 面

| 谁想知道 | 姿势 |
|---|---|
| 宿主 UI「有新版本」 | 订阅 definition_deployed |
| 「多少在跑实例钉旧版」 | 按定义版本过滤实例的查询 API |
| AI/CI「git 与库是否一致」 | `definition_drift(git目录)`：未部署/库多余/库落后 三张清单 |
| 部署审计 | definition_deployed 事件流 |
| 内核自身 | 不需要（6.1 三机制） |

CRUD：新增与更新＝同一操作 `deploy`——**纯数据写入（INSERT 一行），应用零重启零重打包，秒级生效**（下一条 start 即用新版）。三入口：CLI（`procedo deploy 文件`）/ HTTP（`POST /v2/definitions/deploy`，designer「发布」按钮即此）/ MCP 工具。git 文件是可选增强（想要 PR 审查的团队走 git→CI→deploy），非必经；纯设计器用户可无文件直接发布。定位＝`get_definition(code, major?, revision?)`（缺省 latest）＋ `list_definitions(code_prefix, status, latest_only)`；删除两级＝`retire`（软删默认）＋ `purge`（物理删，CLI 专用、--force、无实例引用校验）。同批部署多定义原子（全成或全不成）。

### 6.6 快照与审计

实例抄全文 snapshot（图纸 JSON 通常几 KB，10 万实例≈数百 MB，可接受；引用化优化不做）。`wf_process_definition` 补 `published_by/published_at/content_hash` 列。**审计四件套**（每件不可变，合起来回答「当时发生了什么、凭什么发生」）：definition_snapshot（当时按哪版图纸走）＋ actor_context 身份快照（他以什么身份操作，5.6）＋ wf_task_history（什么时间、什么动作、什么结论）＋ 走线记录（流程怎么走的）。「当时谁能审什么」＝实例 snapshot + 部署事件流 + 身份快照。资源（表单/权限）版本沿用同款哲学：发布不可变 + 定义引用资源版本（M8 落地）。

## 7. 等待与唤醒【v2 新增语义；2026-10-09 实施 ✓】

流程停下来等三样东西，语义各不同：

| 机制 | 等什么 | 语义 |
|---|---|---|
| 定时器（现状 timeout/timer job ✓，成文） | 等到某个时刻 | UTC 计时；到期发 `timer_fired` 再推进。实例暂停期间冻结，恢复后按自然时长顺延 |
| **消息**（✗ 新增） | 等一个外部事件带数据来 | 发布 `publish_message(name, correlation_key, payload, message_id, ttl_seconds)`。等待节点登记订阅 `(name, correlation_key)`——correlation_key 是 CEL 表达式（4.2），求值结果如报销单号用于匹配。**先到的消息进缓冲区**（wf_message_buffer，message_id 唯一防重，TTL 过期清理），订阅出现时按先来先服务关联；关联成功 → 载荷按节点 output 映射写入变量（与人工任务完成的写入路径同一条）→ 推进。订阅生命周期：节点离开（完成/取消/实例终止）即关，暂停期间保持。消息也可启动实例（start_on_message，见 7.1） |
| **信号**（✗ 新增） | 等一声广播（不带数据） | `signal(name)`：唤醒所有在等这个名字的订阅。与消息的分工：信号只唤醒不写数据，消息带数据且点对点 |

**实例时限（deadline）【v2.2 新增】**：图纸顶层 `deadline: {after_minutes, strategy}`，strategy ∈ mark（实例打超时标记＋发事件，流程继续跑）/ cancel（作废）/ terminate（终止）。发起时按自然分钟折算 deadline_at 物化进实例表，到点由 timer job 触发 `instance_deadline_reached` 事件并执行策略；实例已完成则静默不触发。暂停期间冻结、恢复后顺延（与节点定时器同规则）。依据：Temporal 的 Workflow Execution Timeout 是原生实例级超时（限制实例总生命周期）；BPMN 系引擎无原生等价物（要拿子流程包住主流程再挂中断型定时边界事件）——procedo 取声明式字段，不逼用户画「定时炸弹并行分支」。

**终止/取消＝砍树（子树级联）【v2.3 第十五轮】**：`terminate` / `cancel` 与实例时限的 cancel/terminate 策略都是**整树动作**——父实例进入终态时，未结算子实例（含暂停/挂起中的）递归同置终态，待办撤销落历史（outcome=cancelled）；已结算子不动。顺序契约：先把树内全部未完令牌撤光、再逐实例落终态（子先父后）——`resume_parent_if_waiting` 只在父令牌仍 unfinished 时推进，先撤令牌保证子终态不误唤醒中间层。事件：父终态事件携带 `cascaded_instances` 清单，每个级联子发同款终态事件并带 `cascade_from` 溯源。多实例提前收工（§8.3 completion 命中终止剩余 running 子）**不走此语义**——那是完成侧的「提前下班」，paused/suspended 子属管理员域不动；管理员砍树不豁免暂停子（对齐 Camunda/Zeebe 子树终止，行业标配）。

**暂停的拦截范围【v2.3 第二十轮，初学者问答审计 D2】**：暂停＝冻结。拦截清单——任务动作面（办理/驳回/认领/转办等）、消息消费与定时器触发（冻结期间不推进）、外部变量写（`update_variables` 拒，冻结快照取证语义；修数据路径＝resume → 改 → 再 pause）、完成跃迁（`finish_instance` 与 `move_token` 到 end 均拒——终态只从运行态走，清档请 resume 或改用 cancel）。**管理员手术明文允许**：activate_node / cancel_node / move_token（到中间节点）在暂停实例上照常可用且不改变暂停态（处置冻结实例的运维通道）；cancel/terminate 不拦（砍树对暂停子照常结算）。

**挂起（suspended）的拦截面【拍板 1/2，2026-10-11】**：挂起与暂停在两个位点对齐——① 消息消费：挂起实例的订阅不消费（与暂停同拦，消息落缓冲），故障恢复（incident resolve 的 resume/retry）后 retro_poll 补消费；② 定时器：调度面 collect 过滤已含挂起（P0-5）。**明文差异**：外部变量写（update_variables）在挂起期**放行**——这是有意的「故障期修数据通道」：管理员修完引发故障的变量值再恢复实例，避免 resume 后故障复发（拍板 2：确认为设计意图，非漏网）；暂停期仍拒（冻结快照取证语义不变）。

### 7.1 start_on_message：消息启动实例【v2 新增，2026-10-09 定稿】

定义顶层声明 `start_on_message: [{name, correlation_key?, input_mappings?, start_user?, business_key?}]`（列表可多条，常见一条）——**启动订阅＝定义派生**：published 定义即生效、retire 即失效，不落订阅表（部署动作天然增删订阅，零表结构变更）。

- **匹配顺序**（publish 内，同事务）：在途节点订阅优先（既有 FCFS）→ 启动匹配 → 缓冲。同一消息先喂给在等实例，未被消费才可启动新实例。
- **消息上下文**：`payload.*`（消息载荷）+ `now`。实例尚不存在——initiator/prev_task/instance 等不可用（静态检查同 mapping_output 先例：变量引用不查，payload 形状消息侧才知；语法与函数注册表照查）。
- **correlation_key**（可选）：声明位表达式对消息上下文求值，结果须 string 且**等于 publish 携带的 correlation_key** 才命中（防串单）；未声明 → name 命中即启动。
- **input_mappings**（可选）：右侧表达式于消息上下文求值 → 启动变量，过 input 契约 start 边界（越界拒收，P0-6）。
- **start_user**（可选表达式，须 string）：缺省合成 `message:{name}`（initiator 解析为此值，归因可追溯）。
- **business_key**（可选表达式，须 string）：→ 实例业务键（招标单号等对账场景）。
- **幂等与防重定格**：重复 publish 同 message_id 在匹配前静默忽略（既有）；启动消费把消息定格为 matched 订阅行（node_id=`(start)`），进「buffer ∪ 订阅定格」防重并集——同 message 至多启动一个实例。
- **不回溯缓冲**：部署时刻起算——部署前到达的缓冲消息不被启动匹配消费（避免「一部署冒出一批实例」的意外）；缓冲消息仍只在节点订阅登记时被反查（第 7 章既有语义不变）。
- **事件**：命中启动＝process_started（payload 增 `start_message: {name, message_id}`）+ message_correlated（定格记录配套，node_id=`(start)`）；message_received 三路统一先发（立即关联/消息启动/入缓冲/correlate 入口，载荷带 message_id）。
- **错误语义**：声明位表达式求值错 / 非 string → **技术故障**（错误二分，第 8 章）：publish 命令失败（消息不落库不缓冲），错误信息带定义 code 与表达式——不静默吞、不伪装成未命中。
- **版本语义**：start_on_message 变更＝定义内容变更（content_hash / minor 续发）；不新增破坏性规则（在途订阅为派生态，无残留状态需迁移）。

### 7.2 等待节点（wait）【2026-10-09 实施，wait-node.md v3 设计】

三模式合一（Conductor WAIT 先例）：**等消息**（订阅式关联，基建与第 7 章消息机制同源）、**等时长**（纯延时）、**两者竞速**（先到者决定走向——SF 回调+TimeoutSeconds 形态）。多事件竞速与等齐用图组合表达（并行分支 + any/all 汇聚），无事件网关节点。

- **进入**：实例上下文求值 correlation_key 一次并快照（非 string=技术故障）→ `subscribe` 登记（反查缓冲，消息先到 FCFS）；声明 timeout 则登记 timer Job（`kind="wait_timeout"`）。`message`/`timeout` 至少其一（validator 把关）。
- **命中**（同事务）：matched 定格（message_id 防重）→ 载荷按 `output_mappings` 白名单写入（右侧表达式于消息上下文 `payload.*`+`now` 求值，裸投影缺键得 None；未声明=全量合并，Zeebe 默认同款；均过 input 契约 node_output 边界）→ 推进。**推进仅对等待节点**（NodeBehavior.advances_on_message 标志中介——宿主在任意节点上的纯订阅用法保持仅关联不推进）。
- **到时**：订阅行置 `elapsed` 留痕 → `timer_fired` 事件（spec §7 定时器行承诺兑现）→ 推进（无载荷写入）。竞速仲裁零新代码：命中与到时各经 touch 乐观锁，先落者赢、后到跳过（不重试不死信）。
- **取消清理**：`cancel_token` 经行为 on_cancel 钩子（全仓首个调用点）关订阅+删到时 Job——any 汇聚竞速收尾/终止/实例时限统一覆盖。
- **暂停**：全动作拦截原则——订阅保持、命中落缓冲（TTL），恢复后 open 订阅反查补消费；定时器冻结恢复顺延（既有规则）。
- **结果词汇**：`wait.result`（matched|elapsed）、`wait.message_name`、`wait.message_id`（signal 唤醒=null）——仅出边条件、不落实例变量；路由审计快照钉 wait 键。
- **配套面**：`correlate_message`（同步关联：不缓冲、命中回传签收凭证 {instance_id/node_id/business_key/definition_code}、无人在等 None、重复幂等回放——Zeebe correlate 端点同款）；`waiting` 反查（open 订阅谁在等，CLI `procedo message waiting`）。api 面零新符号（dict 返回）。
- **明确不做**：周期性触发（调度域，用户裁定）、等到绝对时刻（CEL 日期表达式后置）、边界事件/中断式等待（长期观察）。

## 8. 错误模型：什么算「业务上的不通过」，什么算「系统坏了」

**二分原则**：业务上的失败（审批驳回、表单不合格）是**流程语义**，走图纸里画好的路；系统故障（接口连不上、表达式算错）不是流程语义，**停下来等人修**（故障单），绝不假装成驳回。

| 类别 | 例子 | 处理 |
|---|---|---|
| 业务失败 | 审批驳回；output 不符合 input 契约（拒绝提交）；**流程响应的 outcome=failure【2026-12-30】**（结束节点声明的业务结果只进结果信封，实例状态恒 completed——业务被拒不触发运维告警；引擎级 `failed` 留给技术故障语义） | 驳回走 reject_target；契约不合格当场拒收——都不产生故障单 |
| 被接住的节点出错【2026-12-30】 | action 抛错但节点声明了 `on_error`（continue/route） | 不算故障单：出错段回滚后按声明处置（走出错连线 / 忽略继续），`node_error_handled` 事件 + 路由决策行进审计面；出错连线无一命中回落到下一行 |
| 技术故障 | action 抛异常、CEL 求值错、**响应映射求值错 / 输出不合 response.data_schema【2026-12-30】**、外部 worker 重试耗尽、**声明式钩子未注册/执行异常【2026-10-13】**、**推进深度超限（深直通链递归栈溢出，命令边界归一）【2026-10-13】** | 先自动重试（5.2）；耗尽 → 死信 + 故障单（state=open）。人工处置：`resolve_incident(incident_id, action, actor)`，五动作 resume/cancel/retry/skip/fail 均已实装；孤儿故障单（首节点失败、实例未落库）只能用 resume/retry 关闭（skip/cancel/fail 返回 409）。根因没修好，故障单会再冒出来（允许复发，成文） |

## Part B：接口层（怎么跟内核打交道）

## 9. SPI 端口（内核的标准插座，内核只依赖协议）

现有 1 个端口 ✓（默认实现保证内核可裸跑可单测）：`ExpressionFunctions`（表达式函数注册，见下）；目录查询面＝`participants.OrgDirectoryLike` 四方法最小面（引擎内部协议，非 spi 端口）。（**死端口收口，2026-10-09**：Notifier 删除——notify 动作实际直接 `record_event` 落 outbox，事件即内核原生通知面，端口零消费多余；ResourceProvider 删除——M-B 预声明零消费，落地时按实际形状重声明；**WorkCalendar 删除【v2.3 第二批 A5】——全仓零消费的死端口，且行业对拍确认双日历口径零实现（历史耗时一律墙钟、C7 按人算的参数是死参数、Flowable 已删）**；将来要工作日超时按 Flowable 形态重立（节点级具名日历+注册表+发布期校验），不复活本端口。VariableStore 端口于变量 I/O 批删除——零引用零实现：变量持久化由实例行 JSON 列承担，schema 边界校验落在 contract.py 四边界，外部读写走 §11 RuntimeService 变量面。）**死符号收口，2026-10-12（公开面零消费守卫批）**：`Clock` 协议删除——可注入时钟实际由 `EngineConfig.now`（裸 `Callable[[], datetime]`）承载，全仓 FakeClock 十二处一致注入 config.now，协议本身零实现零注解消费；`EventSink` 协议删除——outbox 消费者接收裸 `Callable[[envelope], None]`，webhook 落地时按实际形状重声明；spi 的四方法 `OrgDirectory` 协议删除——与 `participants.OrgDirectoryLike`（引擎真实消费面，`EngineConfig.org` 的注解类型）概念重复且零消费，组引用语义（role:/org:）已并入该协议文档。三者与快照里 `InstanceState` 零引用（内核全用字符串字面量）同批盘点暴露——InstanceState 保留并接线（内核状态读写全位点改引用枚举成员/`TERMINAL_INSTANCE_STATES`/`FROZEN_INSTANCE_STATES`/`UNSETTLED_INSTANCE_STATES` 常量），`tests/test_api_dead_symbols.py` 固化守卫（公开面符号全仓零引用即红灯，豁免须显式登记理由）。

**找人分工（v2.1 定稿）**：取人（组→人）＝表达式词汇，全部宿主注册（5.5，内核零内置，contrib 三个便利函数基于本端口实现）；关系判断（人→组）与身份定格＝**引擎自己的行为**，走本端口——方向相反，自定义函数表达不了（「我的待办」要算张三属不属于 role:finance，是引擎在问，不是图纸在问）。

【v2】新增端口、重构目录面（签名如下；ResourceProvider 曾在此预声明，2026-10-09 死端口收口删除；EventSink 与四方法 OrgDirectory 协议经 2026-10-12 死符号收口删除，见上段）：

```python
class OrgDirectoryLike(Protocol):        # ✓ v2.1 瘦身定稿：引擎消费的目录查询面（participants 包；前四方法为引擎必需最小面）
    def is_member(self, user: str, group: str) -> bool: ...        # 人→组：候选命中判断（引擎查「张三属不属于这个组」）
    def subjects_in(self, group: str) -> list[str]: ...            # 组→人：候选列表展开（直接成员，不含子部门，5.5）
    def manager_of(self, user: str) -> str | None: ...             # 转上级（*宿主词汇的数据源*，如 contrib 的 manager_of 函数；引擎自身不再消费【v2.3 第十四轮】）
    def snapshot(self, subject: str) -> dict: ...                  # 身份快照：完成事务内定格操作者当时的岗位/角色/部门（5.6）
    # 其余为宿主函数与既有解析管线使用的丰富面（user_exists/users_with_role/delegation_of/admins 等）

class ExpressionFunctions(Protocol):     # ✓ CEL 自定义函数来源（4.3，已接线；contrib.cel_vocabulary 三词汇）
    def functions(self) -> Mapping[str, Callable]: ...
```

**目录的默认实现与强制程度（显式选择，不强制实现）**：默认给**静态目录**（配置文件写死映射，小团队、demo、CI 裸跑够用）；空配置时四方法返回 False/[]/None/{}。validate 对「图纸用了 role:/org: 组主体而目录为空配置」给**警告**（deploy 不拦，后果＝组待办无人能认领，宿主部署时已见过警告）；escalate 目标由图纸的 escalate_to 表达式给出（5.1），不再要求目录实现 manager_of。纯服务编排、agent 编排类宿主根本不用组主体，完全不需要实现目录。**命令内读会话【第二十六轮】**：命令进行中，目录只读查询复用当前命令会话（`persistence/session_scope`），不再另开会话——内存库 StaticPool 单连接下，另开会话关闭时的 ROLLBACK 会把外层已 flush 未提交行抹掉（早期手册推荐的「内存引擎 + DB 目录示例（DirectoryStore）」装配修前启动即 LockConflictError）。

铁律（CI 强制）：内核模块 import 任何插件包即红灯。

## 10. 领域事件

【出错处理批，2026-12-30】`node_error_handled` 入册（46 个）：节点出错并被 `on_error` 接住——载荷
`{activity_code, token_id, on_error: continue|route, code, message, selected}`（selected＝route 选中的
出错连线）。处置不落故障单，订阅方要告警「兜底分支触发了」靠它；模拟实例事件静默口径不变（试跑报告
经路由决策行 `snapshot.error` 呈现 `errors_handled`）。

现有 13 个 ✓（process_started/completed/cancelled；node_entered/exited/cancelled；task_created/completed/rejected/claimed/transferred；incident_raised；job_dead_lettered）。【v2】增补 14 个：process_paused / process_resumed / process_terminated / definition_deployed / definition_retired / definition_purged / task_escalated / timer_fired / instance_deadline_reached【v2.2】 / message_received / message_correlated / sub_process_started / task_withdrawn / incident_resolved。【变量 I/O 批，2026-10-08】增补 variables_updated（仅外部变量更新命令发射，payload 含 actor 与逐键改前/改后值）。幂等部署（内容哈希相同）不发 definition_deployed（降噪）。

【收编批，2026-10-13】**枚举即全集**：此前 12 个事件以裸字符串实发、不在 `DomainEvent` 枚举——全部入册，守卫测试钉住「引擎代码字符串实参必须 ∈ 枚举值集」。`incident_resolved` 本批起随 resolve_incident 发射（拍板③）；**task_delegated/task_resolved 从本清单划掉**（与 task_transferred、assist/consult 专属事件语义重复，零实现零补发）。端口口径：`ctx.emit` 对宿主仍是开放事件名（自定义业务事件合法，如宿主的 payment_executed），枚举只承诺**引擎自发事件**全集。

【事件面修复批，2026-10-13】四项收口（依据当日事件 review，四提交）：

- **全序与时钟（A1/A2）**：事件 id 为可排序串 `{usec:016x}{nonce:06x}{counter:010x}`（时间前缀+引擎 nonce+进程内计数），`ORDER BY (occurred_at, id)` 即事件全序——同命令内按发射顺序（修前微秒平局随机定序，实证 start 节点先退后进）；`occurred_at` 统一取 `config.now()`（命令时刻，与任务/令牌同源；修前列默认墙钟）。
- **信号补全（A3–A7）**：`message_received` 三路统一先发（立即关联/消息启动/入缓冲/correlate 入口都发，载荷带 message_id——修前仅缓冲分支发，名不副实）；取消族统一咽喉＝`cancel_token` 逐任务发 `task_cancelled`、节点级 `node_cancelled{by=原因}`（撤回/终态级联/竞速/驳回/MI 收工/故障跳过/管理员七路——修前仅故障跳过一路，撤回下游取消对订阅方失明）；auto_pass 四处归档统一发 `task_auto_passed{reason: strategy|exit_reached|node_rejected|admin_finish}`，策略命中的幻影任务不再发 task_created；补 `task_unclaimed`/`task_assist_finished`；删 `node_failed` 成员（全仓零发射，节点故障的真实信号＝incident_raised+挂起）。枚举 43 个成员。
- **载荷契约（B1–B4）**：task 族统一带 `activity_code`+`task_type`（同名事件同形——修前转办克隆的 task_created 与主路径不一致）；`task_completed`/`task_rejected` 带 `comment`（驳回理由进事件）；`incident_raised` 带 `incident_id`（与 resolved 可配对）；`node_entered`/`node_exited` 带 `token_id`（并行分支可区分）；`process_started` 带 `major`/`revision`；`sub_process_started` 带 `child_definition_code`/`parent_node`；`timeout_warned` 带 `task_id`/`activity_code`。契约由 tests/test_event_payload_contract.py 钉死。
- **口径（C1/C2）**：事件表默认即审计历史——`purge_delivered` 缺省**不清理**（宿主显式传 retention_days 才删；修前默认 90 天会静默删审计）；`history_level=activity` 白名单＝process_/node_/incident_ 前缀（故障告警不再被该档吞掉，task_*/message_* 仍只在 audit/full 档）。`remove_instance` 只删已送达事件行、**未投递行保留待消费**（复核批改口：事件是跨实例的审计事实，删除实例不连坐事件流；运行时数据按全树 id 同删）。

【复核批，2026-10-13 18:00 定时任务】九提交收口（fd5d8da→7381e84，事件 review 复核的剩余项）：

- **归因与定位**：`EngineExecutionError.activity_code`——节点作用域四个内核帧（activate/advance_after_task/finish_wait/驳回出口）经 `attribute_node_error` 咽喉标注（只补不覆盖），`incident_raised` 载荷带节点定位；`cancel_token` 咽喉带 actor——`task_cancelled`/`node_cancelled` 与已办 `acted_by` 归因发起人（修前一律 system）；克隆 `task_created` 的 actor=发起人（修前=被指派人）；assist/consult/countersigner/escalated 四族补 activity_code；`task_withdrawn` 两分支键集统一。错误族迁 `engine/errors.py`（kernel 再导出兼容）。
- **行为缺陷**：finish_instance 终态守卫+强制完成令牌补发 `node_exited`；incident resume/retry 补推进（`advance_unfinished_tokens` 与 pause 恢复共用——挂起期子实例完结不再永久卡父）；MI 提前收工走 `cascade_terminate` 整树级联（孙实例不再孤儿）；三处手工完成路径（user_task 全员自动通过/wait 三路收口/驳回）补声明式 on_exit。
- **两级事件语义（成文）**：状态层（process_completed/cancelled/terminated、node_entered/cancelled）回答「流程现在什么样」且是终态契约三件套；动作层（`*_by_admin`）回答「谁动了手术」——同一操作两层各自完整，终态唯一化会破坏「终态 ∈ 三件套」订阅契约，不做。`process_finished_by_admin` 补 `end_status`。
- **缺位信号**：`sub_process_completed`（父侧子完成信号——先落事件再判唤醒，挂起期唤醒落空也留痕；载荷 sub_instance_id/child_definition_code/end_status/parent_node；MI 逐子与级联终止同点覆盖）；`process_suspended`（incident 挂起与 process_paused 对称，带 incident_id+activity_code）；`process_resumed` 补到 incident resume/retry/skip 三路（incident_resolved 保留为故障单生命周期层）。`node_cancelled.by` 统一语义标签（级联缺省 `instance_terminated/cancelled`，MI 传 `multi_instance_completion`）。枚举 45 个成员。

**补点名（2026-10-14 review 批——此前 §10 只逐字点名 36/45，其余以族称带过，读者无法从本文重建全集）**：上文未逐字点名的 9 个为 `task_assist_created` / `task_assist_cancelled` / `task_consult_created` / `task_consult_finished` / `task_countersigner_added` / `cc_created` / `node_activated_by_admin` / `node_cancelled_by_admin` / `token_moved_by_admin`。已删除成员（勿再订阅）：`task_delegated`、`task_resolved`（与 task_transferred/assist/consult 语义重复）、`node_failed`（零发射删除）。

- **信封**：CloudEvents 1.0.2——type=事件名，id=outbox 行 id（可排序唯一串，消费端按 id 去重），source=`procedo://{engine_id}`，data=事件字段。
- **交付保证**：事件与业务变更**同一个数据库事务**写入 outbox（transactional outbox，库形态独有优势）；分发为至少一次，消费端需幂等（IdempotentSink 为进程内参考实现；消费器无 SKIP LOCKED/CAS，多副本同跑会重复投递——跨进程去重由业务侧落库幂等兜底）。
- **不发什么**：引擎内部写变量不发事件（防刷屏——任务提交/钩子/映射的变量变更走 wf_variable_history 留痕表，见 14 章；血缘查询可得）；外部变量更新命令例外，发 variables_updated（低频高关注）；传阅已读不发（查询可得）。**模拟实例不发任何事件【第二十六轮】**：`variables_updated` 此前绕过 simulated 静默直接 append 事件缓冲，REST/MCP 对模拟实例调 `update_variables` 会惊动订阅方——现已归位。

## 11. Python API（进程内调用，四组）

| 组 | 方法 | 现状 |
|---|---|---|
| 定义 | `deploy / validate / dry_run / semantic_diff / verdict(预演) / get_definition / list_definitions / retire / purge / definition_drift` | ✓ 全部（P0-4/P1-6；get_definition 参数为 code/major/revision） |
| 实例 | `start_process(code, variables, start_user, business_key?, major?, revision?, idempotency_key?, reuse?)`；`pause / resume / terminate / get_instance`；`update_variables(instance_id, updates, *, actor, reason?)` / `variables_of(instance_id)` / `variable_history(instance_id, *, name?, limit, offset?)`【变量 I/O 批，2026-10-08】；**`start_process_result(code, *, …) → InstanceResult{instance_id, state, result}` / `instance_result(instance_id)`【2026-12-30 同步调用批；第四十四轮删 `sync` 参数】**（同步调用不等待不开线程：启动命令跑到静止，终态带结果信封、仍在跑 result=None；对任何流程都照常发起）；**`simulate`【v2.3 第十二批 A10】（整图试跑→SimulationReport：条件边真求值、service_task 恒 stub、wait 冻结为卡点、事件不投 outbox、报告复用路由审计）** | ✓ 全部（幂等三策略 P0-5；pause/resume/terminate P1-3；分页为 offset 式非游标） |
| 任务 | `get_task / list_tasks / claim / unclaim / complete / reject / transfer / assist / complete_assist / add_countersigner / consult / complete_consult`（v2.3 A8）/ `withdraw`（撤回，含下游进展闸门）/ `list_cc_tasks / mark_cc_read`；`anticipate(task_id, outcome) → {node_exit, instance_complete}` | ✓ 全部（anticipate 只读预判，P1；清单补齐于 2026-10-13 收尾批——§5.1 早已实现而本表漏记） |
| 系统 | `signal / publish_message`【v2】；`activate_jobs / complete_job / fail_job`【v2】；`list_incidents / resolve_incident / move_token` | ✓ 全部（消息 P1-1；worker 租约 P1-2；resolve 五动作 P1-4） |

启动幂等三策略：`reject`（撞 key 报错，默认）/ `return_existing`（返回已有实例）/ `allow_duplicate`（明示放弃幂等）。任务完成侧幂等已由历史表 idempotency_key 支撑 ✓。

**anticipate（只读预判）【v2.2 新增】**：给定任务与假想 outcome，返回 `{node_exit, instance_complete}`——预判「照此提交后节点是否出、实例是否完」。纯读：不落库、不改任何状态（读 token 会签计数＋出口规则即时计算）。用途：UI 的「你是最后一个审批人」提示、AI 预审。主流引擎无等价 API（Camunda/Flowable/Zeebe/Temporal 均未提供，源自对标产品的产品化创新），是 procedo 的 AI 原生差异点。

## 12. REST API（web 包，C8 v2 风格）【v2 大部分新增】

> **落地状态（2026-10-12，openface-plugin-design.md；2026-12-31 批 2 改判）**：本面原作为 contrib/rest
> 插件实施；批 2 起作为参考示例工程位于 `examples/rest/`（随 sdist 不进 wheel，可拷入宿主改框架/鉴权）。
> 实施差异：① 发起端点 `POST /v2/instances` 为本节缺口补齐（原文只列动作没列发起）；
> ② 分页游标为 offset 语义（`page.after`，`before` 不支持）；③ tasks 的
> flow_code/priority/due_before 三过滤维**已开放**（【第三十二轮】`list_tasks` 扩参 + REST/MCP/CLI 透传；
> priority 同时补上节点声明面 `UserTaskSpec.priority` 0–100）。

- 搜索：`POST /v2/{definitions|instances|tasks|jobs|incidents|messages|events}/search`，请求体 `{filter, sort:[{field,order}], page:{after?/before?, limit}}`（游标分页）；响应带 `next_cursor`。

  > 【收尾批，2026-10-13】messages/search 已实施（filter：name / correlation_key 前缀 / kind: buffer|subscription / state；两源合并时间倒序）；sort 仍未实施。
- tasks 过滤维度：state × assignee × candidate × flow_code × instance_id × priority × due_before（后两项依赖 wf_task 的 priority/due_at 列；【第三十二轮】已在 `list_tasks` 与 REST/MCP/CLI 全面开放，priority 语义＝精确值，due_before＝`due_at <= 给定时点`）。
- 已办查询与实例详情【2026-10-24 取人对打修复批】：`POST /v2/tasks/history/search`（filter: instance_id/assignee——任务终态行从待办表删除入 wf_task_history，tasks/search 的 state 词表收窄为 `ready|null`，`completed/cancelled` 曾是恒空死档）；`GET /v2/instances/{id}`（详情，对齐 §11 get_instance，对打实证详情 404 只能靠 search 拼凑）。
- 动作：`POST /v2/tasks/{id}/{claim|unclaim|complete|reject|transfer|assist|complete_assist|consult|complete_consult|add_countersigner|withdraw}`（后四动作【2026-10-24 取人对打修复批】补齐三面同构——spec §11 动作全集此前 REST 面欠账，对打实证 fin1 需 consult 无路）；`POST /v2/instances/{id}/{pause|resume|cancel|terminate|signal}`；`POST /v2/messages/publish`；`POST /v2/jobs/activate`（长轮询：request_timeout 参数）；`POST /v2/jobs/{id}/{complete|fail}`；`POST /v2/definitions/deploy`；`POST /v2/definitions/{code}/retire`；`GET /v2/definitions/{code}?major=&revision=`（purge 仅 CLI，不出 REST）。
- **同步调用 + 结果查询【2026-12-30 同步调用批，设计=sync-invocation-design.md】**：`POST /v2/instances` 缺省形状不变（200 `{instance_id}`）；`body.sync=true` 请求同步——流程在启动命令内跑完 200 返回 `InstanceResult{instance_id, state, result}`（结果信封 outcome/code/message/data），仍在跑（含人工任务/等待的流程）202 返回同形（`result: null`）；【第四十四轮：`invocation=async` 的 422 拒绝随字段删除——同步请求对任何流程照常发起】`GET /v2/instances/{id}/result` 结果查询（不存在 404）。`process_completed` 事件载荷带 `result`。
- 只读预判【v2.2】：`POST /v2/tasks/{id}/anticipate`（body 携带假想 outcome，返回 `{node_exit, instance_complete}`，不落库不改状态）。
- 变量读写【变量 I/O 批登记，随 /v2 批实施】：`GET /v2/instances/{id}/variables`（值全集）；`PATCH /v2/instances/{id}/variables`（body 为 `{name: value}` 合并写，校验三门槛：白名单/类型/非终态，语义见 docs/product/kernel-v2/variable-io-api.md）；`GET /v2/instances/{id}/variables/history`（游标分页，可按 name 过滤）。写需 scope `instances:variables`（engine-v1 02-权限模型）。
- 错误体统一 `{"error": {code, message, details}}`。
- **运维面收尾【2026-12-28，多智能体对打 FINDINGS #7/#12/#15】**：`POST /v2/definitions/validate`（只校验不发布——设计时 + 部署期 L3/L4 与 deploy 同入参同严格度，返回 `{ok, issues}`）；deploy 响应新增 `warnings`（WARNING 级逐条，ERROR 照旧 422）；`POST /v2/incidents/{id}/resolve`（body `{action, actor}`，五动作词表在路由层收敛为 422）；`claim/unclaim` 认领人读 `X-Procedo-Actor`（`body.user` 兼容，全缺 422 指路）——此前全站只有这两个动作不读身份头。**契约面批【第二十七轮】**：认领人优先级与全站 actor_of 对齐（`body.actor` > 头 > `body.user`）；messages/search 翻页由路由层按 offset 切片（修前 offset 只放大 SQL LIMIT，第二页恒第一页）；全部搜索 filter 与消息/任务动作入参做形状守卫（坏输入 422，不再裸 500/静默降级）；`reject` 支持 `variables`；孤儿故障单 `skip` 改 409 指路 resume/retry。

## 13. MCP 工具（M7 落地）

> **落地状态（2026-10-12 实施；2026-10-13 收尾批增至 19；2026-12-28 修复后复查增至 21）**：已作为 contrib/mcp
> 插件实施（设计 openface-plugin-design.md §3：catalog 纯 dispatch + lowlevel
> Server 传输壳；批 2 起工具契约核留 wheel `procedo/contrib/mcp`，stdio 传输壳示例在 `examples/mcp/server.py`，
> 源码/sdist 根目录启动 `python -m examples.mcp.server`）。

首批 18 个：validate_spec / dry_run / deploy / **definition_drift**（AI/CI 对账，6.5）/ list_definitions / start_instance / query_instance / signal_instance / publish_message / **update_instance_variables**（外部改值，随 M7 落地，入参出参复用 §11）/ list_my_tasks / claim_task / complete_task / reject_task / **anticipate_task**（AI 预判提交后果，只读，v2.2）/ pause_instance / list_incidents / resolve_incident。入参出参直接复用第 11 章的 pydantic DTO（tasks/models.py 已为 MCP 预留 typed DTO ✓）。

【收尾批，2026-10-13】增 **resume_instance**（拍板④：pause 无 resume 不对称——AI 暂停后需人走 REST/CLI 兜底；恢复暂停是低风险对称动作，内核 resume_process 已就绪）。

> **定位（2026-12-28 运维面收尾；同日修复后复查修订）**：MCP 冻结在 **21** 工具，不再扩——补 `cancel_instance` / `terminate_instance`（用户拍板：与 REST 三面同构优先于工具数冻结；此前 AI 经 MCP 起的实例走错只能换 REST/Python 收尾）。冻结面的其余表述不变，不再扩——AI 集成者走 Python 门面（`skills/approval-workflow`），MCP 只服务运行时操作者。MCP 与 REST 共享同一服务层（`procedo.api`）但不合并：协议不同（stdio JSON-RPC vs HTTP/ASGI）、进程模型不同（独立进程 vs 可挂 ASGI）、依赖权重互不传染；各自的外部契约快照互不相干。工具描述同步补边界：`resolve_incident` 的 skip 手术范围与孤儿故障单只能 resume/retry 关闭；`publish_message` 的关联键求值失败（含载荷缺键）是 publish 技术故障；`deploy` 建议先 `validate_spec` 看 WARNING。**【第三十二轮·三面同构】cancel_instance/terminate_instance**：入参 instance_id/actor（必填）/reason；语义与 REST `POST /v2/instances/{id}/cancel|terminate` 相同（级联撤令牌与未结算子实例、terminate 联动关闭 open 故障单），返回 `{instance_id, state}`（state 读回）。
**【2026-12-30 同步调用批】三面同构（工具数仍冻结 21）**：`start_instance` 增入参 `sync`（true＝同步调用，返回 `{instance_id, state, result}`；非布尔报参数错）；`query_instance` 返回增 `result`（结果信封，未完成为 null）。
**【第二十七轮】校验口径兑现**：`validate_spec` 改走 `pre_deploy_issues`（设计时 + L3/L4），deploy 响应附 `warnings`；`reject_task` 支持 `variables`；`resolve_incident` 直调也校验五动作词表；`list_my_tasks` 的 `completed/cancelled` 死档收窄并指路 REST 已办查询。

## Part C：实施层（怎么开工）

## 14. 持久化变更清单

现有 11 表保留（见 3.4）。变更：

| 表 | 变更 |
|---|---|
| wf_process_definition | version:int → (major, revision)；加 breaking 标记列；补 published_by / published_at / content_hash（6.6） |
| wf_process_instance | state 扩 paused/terminated；加 idempotency_key（有值时与 definition_code 联合唯一）；加 deadline_at（实例时限物化时刻，7 章）【v2.2】；加 result（JSON，结果信封 FlowResult，迁移 0010）【2026-12-30】 |
| wf_task | 加 priority / due_at |
| wf_task_history | 加 actor_context（身份快照 JSON 袋，上限 4KB，完成事务内写入，默认 {}，见 5.6）【v2.1】 |
| wf_job | 加 worker_id / lease_until / next_retry_at |
| wf_incident | resolution 枚举扩 retry/skip/fail |
| wf_message_buffer（新表） | name, correlation_key, message_id（唯一）, payload, expires_at, received_at |
| wf_message_subscription（新表） | instance_id, node_id, name, correlation_key, state(open/matched) |
| wf_variable_index（新表） | instance_id, name, value_text, value_num |
| wf_variable_history（新表，变量 I/O 批 2026-10-08） | instance_id, name, old_value, new_value, source, acted_by, created_at；追加只写，全写方覆盖（任务提交/钩子/外部命令），命令尾 diff 产生，值相等跳过 |
| wf_route_decision（新表，F3 路由审计 2026-10-08） | id（可排序串，2026-10-14 review 批）, instance_id, token_id, source_activity, mode, edges JSON（逐条件边 result）, selected JSON, snapshot JSON, created_at；无条件路由也落行 |
| wf_designer_draft（新表，设计器批 C4 2026-10-11） | code, name, content（语义）, seq, open, layout（画布，读写拆合）, updated_at；published_versions 是 RepositoryService 方法非列 |

迁移走 Alembic 基线（与多副本欠账合并排期）。

**存储策略（与宿主库的关系）**：

- **默认同库**（PG 独立 schema；SQLite/MySQL 靠 wf_ 前缀隔离）。理由：事务性 outbox 要求事件与业务变更同事务（工单更新+流程推进+事件落库，要么全成要么全不成），跨库即失效；备份一致性；少运维一个库。
- **分开的三种例外**：多副本 sidecar（procedo 独立 PG，outbox 降级为至少一次）；宿主库不在支持矩阵；合规强制隔离。
- **支持矩阵**：SQLite（开发默认）/ PostgreSQL（生产一等）/ MySQL（社区尽力）。**不做 NoSQL 后端**（outbox 依赖关系型事务）。
- **日志边界**：领域事件/已办历史/定义版本**必须进库**（审计与状态同事务是根基）；**应用运行日志不进库**（走 logging/OTel 标准通道——库不是日志系统）。outbox 设保留策略（消费确认后可清理/归档，默认 90 天可配）。

## 15. 模块布局（目标）

```
procedo/
  definitions/          # + versioning.py（major/revision 判定）
  expr/cel.py           # ✓ CEL 求值（已替换 asteval；formula.py 已删除；条件单轨化后 groups 亦退役，§4.1）
  engine/
    message_service.py  # ✗ 第 7 章消息
    job_service.py      # ✗ 5.2 领取-汇报
    runtime_service.py  # ◐ pause/resume/terminate/幂等启动
    （其余四服务/ops/kernel/routing 保持）
  events/envelope.py    # ✗ CloudEvents 封装
  spi/ports.py          # 8 端口
  contrib/              # ✗ v2.1 便利包：org 词汇三函数（基于 OrgDirectory 端口），可选一行挂上
  contrib/              # wheel 内插件位：hostkit/conformance/scaffold/mcp 契约核/vocabulary 等
# 2026-12-31 改判（覆盖原「web/rest/mcp 进驻 contrib 插件位」）：examples/{rest,web,mcp,org_directory}/ 为参考工程，随 sdist 不进 wheel
  participants/ web/ cli/ jobs/ persistence/（保持）
```

## 16. 开工清单（每项有验收，按依赖排序）

| # | 任务 | 验收标准 |
|---|---|---|
| P0-1 | CEL PoC：cel-python 函数注册/类型检查/超时/性能 | bench 脚本 + 换绑决策记录 |
| P0-2 | SPI 定稿：OrgDirectory 四方法（is_member/subjects_in/manager_of/snapshot）＋静态目录默认实现＋contrib 便利包＋CI import-linter | 内核 import 插件时红灯演示；空配置目录＋图纸用组主体 → validate 警告测试 |
| P0-3 | CloudEvents 信封 + outbox 消费器 | 消费端按 id 幂等测试 |
| P0-4 | major/revision 判定（接 semantic_diff）＋取消 draft 状态迁移＋幂等去重＋VersionVerdict 报告 | 破坏性/兼容性表驱动测试；同内容重复部署不增版本不发事件；override 带 reason 进事件 |
| P0-5 | 启动幂等三策略 | 并发同 key 竞态测试 |
| P0-6 | input 契约三边界校验（发起/任务提交/节点输出） | 越界拒收测试 |
| P0-7 | all 汇聚放行判定（2.3 可达性语义，修复现状死锁）【v2.2】 | 包容分支未命中时汇聚放行测试；未完令牌在途时等待测试；循环迭代不因旧 settled 令牌提前放行测试；含驳回重入 all 汇聚子图测试；死循环守卫（max_node_loops）回归 |
| P1-1 | 消息服务（两新表+TTL 缓冲+关联） | 消息先到竞态测试 |
| P1-2 | Job 领取-汇报+租约 | 租约过期重领测试 |
| P1-3 | pause/resume/terminate+事件 | 暂停期 timer 冻结测试 |
| P1-4 | 错误二分落地（resolve action 扩枚举） | 三类错误路径测试 |
| P1-5 | wf_variable_index | 索引与变量同事务一致性测试 |
| P1-6 | 定义生命周期：retire/purge（--force+无实例引用校验）/definition_drift/按版本过滤实例查询 | purge 拒绝被引用版本测试；drift 三清单测试 |
| P1-7 | 身份快照：actor_context 列＋snapshot 完成事务内回调＋历史/查询带出【v2.1】 | 完成事务内写入（组织变更不影响已定格内容）测试；默认空实现裸跑不受影响测试；4KB 超限拒收测试 |
| P1-8 | 超时演进：deadline 列表＋实例级 deadline＋escalate 兜底（5.1/7 章）【v2.2】 | 多级预警按序触发测试；auto_approve 后剩余 deadline 不触发测试；旧 timeout 字段兼容读取与 semantic diff 等价测试；实例到点 mark/cancel/terminate 测试；暂停期 deadline 冻结测试；escalate 查无上级→故障单测试 |
| P1-9 | anticipate 只读 API（11/12/13 章）【v2.2】 | 会签中途预判正确（含比例出口）测试；调用后实例状态零变化测试 |

**DoD**：P0/P1 全过；测试不低于现基线（207）且新语义均有覆盖；`validate → deploy → start(幂等) → claim → complete → 审计查询` 在单 SQLite 文件上零配置跑通；AGENTS.md 与本文同步；CI（mypy/ruff/pytest/import-linter）全绿。

---

## 附录 A：对标依据

见 [kernel-v2-plan.md](../kernel-v2-plan.md)（Temporal / Zeebe-Camunda 8 / Flowable / LittleHorse / CloudEvents 官方文档，核实于 2026-10-07）。

v2.2 增补对标的直接来源（核实于 2026-10-07）：对标产品行为逐文件对拍（clean-room，出处材料仅本地留档）；Flowable `InclusiveGatewayActivityBehavior` 源码（静态可达性＋活跃执行扫描）；Zeebe 汇聚包容网关 issue camunda/camunda#10031（8.1 仅分叉 / 8.6 补齐汇聚，激活三条件）；WS-HumanTask 1.0（OASIS 标准——多 deadline 挂 escalation）；Temporal Workflow Execution Timeout（原生实例级超时）；OR-Join 语义对比论文（Global vs. Local Semantics of the BPMN 2.0 OR-Join——部分 BPM 引擎的 OR-join 死锁/死循环双漏检）。

## 附录 B：评审记录

### 第一轮（2026-10-07，v0.9→v1.0，一致性/完备性）

修正 8 处：事件计数 14+11；4.7 任务状态机与存储不符（claimed/assisted 非独立态）；wf_job 现状已有三级重试；CloudEvents id 改为 outbox 行 id；P0/P1 与上游计划矛盾拆分；facade 补 add_countersigner/CC；start_on_message 幂等语义；REST 过滤字段补列。

### 第二轮（2026-10-07，v1.0，开工者视角）

修正 4 处：消息订阅生命周期、载荷映射规则、升级无上级兜底、文档定版。

### 第三轮（2026-10-07，用户反馈，v1.0→v2.0 整体重写）

用户指出四类问题，重写响应：
1. **要素未定义清/扩展性不明** → 新增第 2 章：节点/连线/推进策略三要素逐一给定义+字段表+「无网关」设计说明+BPMN 映射表+两层扩展机制+自定义节点完整示例（§2.6 的验证标准：加新要素=注册，不改内核）。
2. **数据结构缺失** → 新增第 3 章：图纸 JSON 顶层全字段表、七种节点字段表、九张运行时表逐列清单、完整图纸示例。
3. **人工/系统任务定义不清+黑话** → 新增第 0 章名词速查表（20 条大白话）；5.1/5.2 每节以「一句话定义」开头并写明产生/完成/卡住路径；全篇术语以第 0 章为准。
4. **结构混乱（CEL 混在各处）** → 表达式独立成第 4 章（三种写法各管一摊+使用位置唯一清单），其余章节只引用不重复定义。

重写时对照代码修正 v1.0 的三处失实：①变量声明现状是设计器元数据不约束运行时（3.2 显式区分「声明」与 v2 新增「契约」）；②超时策略现状枚举是 notify/auto_approve/auto_reject（v2 扩展而非替换）；③公式现状是 asteval 沙箱、结构化条件组保留不动（CEL 只替换 formula 一支，非全量替换）。

### 第四轮（2026-10-07，v2.0 重写后自评审，交付前审计）

审计方法与结论：
1. **结构完整性**：grep 全部章节标题——§0 名词速查 + Part A（1–8）+ Part B（9–13）+ Part C（14–16）+ 附录，无缺章；用户四点反馈逐一有对应章节（要素→§2、数据结构→§3、大白话与任务定义→§0/§5、表达式独立→§4）。
2. **交叉引用**：全部「见 x.y／第 n 章」引用与实际章节对得上（0/2.2/2.6/3.2/3.3/3.4/4.1/4.3/5.1/5.2/7/9/11/14）。
3. **残留检查**：v1.0 三处失实（asteval 全量替换、超时策略枚举、变量声明约束力）无残留；「claimed」仅存在于「不设独立 claimed 态」的说明性文字。
4. **字段对拍**：要素字段表逐项来源于 flow.py / node.py / builtin.py / orm.py / behavior.py 现场读取，非记忆。
5. 修正 1 处本稿小出入：§9 标题「新增 3 个端口」与代码块列出 4 个类的出入，改为「新增 3 个、扩展现有 2 个」。

### 第五轮（2026-10-07，多轮增补后的整体一致性评审）

背景：v2.0 定稿后经历七轮增补（§5.5 参与人类型系统、附录 C 类型清单、§3.5 存储层级、§14 存储策略、§6 版本定稿重写、§10/§11/C.3/P0-4/P1-6 联动），重点查跨章节不一致。发现并修正 6 处：

1. **§3.1 status 字段与 §6.2 矛盾**（最重）：§3.1 仍写 draft/published，与「取消 draft」定稿冲突。改为 published/retired 并标注迁移随 P0-4。
2. **§14 定义表变更行缺列**：§6.6 定的 published_by/published_at/content_hash 未落进持久化变更清单。已补。
3. **org_of 函数三处不一致**：仅在附录 C.4 出现，§4.3 内置白名单与 §9 OrgDirectory 协议均缺。两处补齐。
4. **§2.5 service_task 字段表缺外部 worker 形态**：§5.2 说「节点声明 job_type」，字段表却只有 action/params。补 mode: handler|worker。
5. **§12 REST 缺 retire 端点与单查**：补 `POST /v2/definitions/{code}/retire` 与 `GET /v2/definitions/{code}`；确认 purge 仅 CLI 不出 REST。
6. **§13 MCP 清单缺 definition_drift**：§6.5 明确 AI/CI 靠 drift 对账，而 MCP 是 AI 主入口。加入，首批 15→16。

其余核对通过：事件计数 14+13、C.3 枚举与各章一致、§3.3 示例 JSON 与新状态机一致、交叉引用有效、术语表无 draft 残留（§3.1 修复后全篇仅 §6.2/P0-4 的迁移说明性文字提及 draft）。

### 第六轮（2026-10-07，v2.0→v2.1，找人函数定稿）

用户发起两轮讨论后定稿四项，同步修复前三轮遗留三处硬伤：

1. **参与者函数零内置**：内核函数注册表出厂为空，取人词汇全部宿主经 ExpressionFunctions 注册，内核只保类型系统与校验（§5.5）。理由与节点注册表「官方插件不吃小灶」铁律同源。四个原内置函数中三个挪 `procedo.contrib`（§15 新增目录）；部门类词汇（org_of/dept_leader）数据源无端口支撑，归宿主。
2. **OrgDirectory 瘦身为引擎必需四方法**（is_member/subjects_in/manager_of/snapshot）：取人（组→人）归表达式词汇，关系判断（人→组）与定格归引擎——方向相反，后者无法用自定义函数表达。默认实现＝静态目录（空配置四方法返回 False/[]/None/{}）；validate 对「图纸用组主体而目录空配置」警告；不强制宿主实现。
3. **身份快照 actor_context**（§5.6 新增、§3.4/§14/§16-P1-7 联动）：任务完成事务内调 snapshot(subject) 把操作者当时的岗位/角色/部门原样定格进 wf_task_history（JSON 袋 4KB 上限，内核不解析）。动机：审计要回答「他当时是谁」，不能只记 id。§6.6 落「审计四件套」公式。可选加强（解析依据快照「为什么是他」）记下不做。
4. **类型词汇统一＋硬伤修复**：返回类型枚举 subject/subjects/groups/participants/bool → **one_user/users/groups/mixed/bool**（参数与返回共用，消 org 缺口）；超时示例 `manager_of(assignee)` → `manager_of(task.assignee)`（C.4 task.* 可用范围扩「超时策略求值」）；候选槽接受 mixed 自动拆槽（消「混合 ParticipantSet 用不到候选」）；补 None/空传播三规则、组展开「直接成员不含子部门」、Subject=string 检查强度诚实声明；§3.3/§4.2 示例裸 originator 统一为 initiator（与 C.4 命名空间一致）。

### 第七轮（2026-10-07，v2.1→v2.2，语义基准对拍＋开源引擎对标）

背景：以 对标产品行为逐文件对拍内核设计，再对标 BPMN / Activiti 血统（Flowable、Camunda 7）/ Zeebe 8 / Temporal / WS-HumanTask，落七项修改：

1. **§2.3 all 汇聚放行判定定稿**（本轮最重要，正确性修复）：现状「等全部直接入边 settled」在上游条件分支未命中时永久死锁。改为可达性语义（除已停靠令牌外无未完令牌可达即放行；只看未完令牌，旧 settled 令牌不算数），与 Flowable（静态可达性＋活跃执行扫描）、Zeebe 8.6（#10031）同族；对标产品「来源无令牌＝满足」为同步建令牌模型下的简化特例，因 v2 消息节点引入异步到达不可沿用，故一步到位。§2.4 映射表两行联动（并行/包容汇聚都指回 2.3）。
2. **§5.1 超时改 deadline 列表形态**（对齐 WS-HumanTask「多 deadline 各挂 escalation」）：`deadlines: [{after_minutes, action}]` 五动作（notify/reassign/escalate/auto_approve/auto_reject）；多 notify＝多级预警（个别 SaaS 写死五个预警水位字段的标准替代形态）；escalate＝**图纸给目标**（`escalate_to` CEL 表达式，必填；v2.3 第十四轮起引擎不再调 OrgDirectory.manager_of）→查无转故障单；现状 TimeoutPolicy 为退化形态，validate 兼容、semantic diff 等价。§2.5/§4.2/§3.3/C.3/C.5 联动。
3. **实例级 deadline 新增**（§3.1 字段/§3.3 示例/§3.4+§14 deadline_at/§7 语义/§10 事件）：Temporal 原生 Workflow Execution Timeout 同款；BPMN 系需子流程边界定时事件建模，procedo 取声明式字段。新事件 instance_deadline_reached（增补 13→14）。
4. **§5.1 驳回落点豁免 auto_pass 成文**：现状靠解析器 manual_participants 短路隐式实现（行为等价于对标产品同规则实现），升格为语义保证，防「发起人驳回→重提交→又被跳过」打转及未来重构丢失。
5. **anticipate 只读 API 新增**（§11/§12/§13，MCP 首批 16→17 加 anticipate_task）：预判提交后果，主流引擎无等价物，定位 AI 原生差异点。
6. **§1 非目标 +2**：提交时自选下一节点（BPMN 系引擎均无此路由模式，输出变量＋条件边建模——推翻讨论初稿「加 allow_target_choice」的倾向，§2.4 落建模指引）；催办归宿主/通知插件。
7. **开工项 +3**：P0-7（汇聚放行）、P1-8（deadline 演进）、P1-9（anticipate）。

讨论过但**不采纳**：审批托付按流程限定作用域（delegation_of 加流程参）——与第六轮「OrgDirectory 瘦身为引擎必需四方法」定稿冲突，托付替换可在宿主目录/表达式层组合实现，记下不做。对拍确认不借的对标产品设计：驳回复活改写历史行（procedo 新任务行＋cause_token_id 更优）、Redis 分布式锁、引擎内线程池异步推进、connection 空节点、实例 bak 归档体系、单 int 版本号。


### 第八轮（2026-10-09，v2.2→v2.3，行业对标两轮定稿）

背景：先以 对标产品行为逐文件对拍内核现状（A 档 11 项候选；对标明细两篇已移出仓库、仅本地留档），再以主流开源引擎源码级对拍校准（[delta-industry-benchmark.md](./delta-industry-benchmark.md)：Camunda 7.23/8、Flowable 7、Temporal、SpiffWorkflow、Conductor）。用户拍板采纳综合建议。本轮落 spec 四项：

1. **动作票数语义定稿（§5.1 新增块）**：transfer＝票随人走（转办不增减应办总数、被转办人完成计一票）；add_countersigner＝加签人各占一票（item_count 随名单同步增加）；assist 不计票。「不占票的加签」用 assist/consult 表达，两路分流——对标产品按加签组归并算一票的归并形态不采纳（主流引擎无票数概念无从对齐，且归并破坏 item_count 与任务行数对应）。
2. **驳回复活圈定「最近一轮」（§5.1 驳回条款）**：复活名单＝目标节点最近一个已完结令牌（token_no 最大）名下办理人，多轮驳回名单不膨胀；无完结令牌才回退全量历史。同时声明与主流的**刻意差异**：BPMN 系引擎重入时按定义重新解析办理人，procedo 复活原办理人（国内审批语义），原名单为空时兜底走表达式解析。
3. **前视式自动跳过列入非目标（§1）**：「他后面还会审、这关免审」（participateLater 形态）——主流引擎零实现（GitHub 全域 lookAheadParticipants 零命中）、需用未来变量决策、失效模式是审批链空洞且审计不可见；向后看三策略（auto_pass_originator/previous/participated）覆盖真实诉求，前视信息只做 anticipate 只读提示。
4. **WorkCalendar 表述诚实化（§5.1 超时）**：现状＝自然分钟直算（端口零消费，spec 原文「按 WorkCalendar 折算」与实现不符）；行业事实＝历史耗时全行业一律墙钟、零引擎按人算日历（C7 按人算的 Task 参数是死参数、Flowable 已删），**双日历口径明确不做**；端口收敛方向（删除或仅接 deadline 到期折算）随第二批拍板。

撤回下游守卫（撤回策略与取消范围的拍板④）由下游闸门自然覆盖，其 spec 条款随第二批 A2 实施落地。行业对标三大事实与四批实施排序见 delta 文档；实施纪律新增一条共识：**可见优于静默**（本轮所有引擎坑几乎都是静默形态——静默删子任务/默认不清理/静默截断人数/静默跳过校验）。

### 第九轮（2026-10-09，v2.3 续，对标第二批实施）

第八轮拍板后的第二批落地（依据 A1/A2/A5 的行业修正版），落 spec 三项：

1. **撤回语义定稿（§5.1 新增块，拍板④落地）**：撤回＝取消当前全部未完令牌+原节点新建（"取消当前+新建上游"，不改写历史，对齐全行业"完成不可变"铁律）；**下游闸门**＝正向可达下游（图遍历不评条件）存在人工进展（非取消已办，或 user_task/call_activity 的已完结令牌）即拒绝并提示改用驳回，错误携带进展明细；穿透节点（branch/cc_task/start/end）的即时完结不拦（对齐行业穿透节点不拦口径；pilot leave 实证 branch 即刻完结曾误拦，首版实现即踩此坑后修正）。闸门生效后取消范围不再需要精细算法（拍板④由本闸门自然覆盖）。撤回归类**实例修改类**动作，授权归宿主开放面。行业零实现，procedo 首创。
2. **动作表与 available_actions（§5.1 新增块，A1 修正版落地）**：动作可用性＝引擎声明表按 (state × task_type × 认领态) 判定（tasks/actions.py），**不是**节点级配置；`TaskInfo.available_actions` 服务端算完下发——主流引擎均无此面（三引擎任务响应逐字段核实），AI/前端拿到任务即知能做什么。分组：work（complete/reject）/dispatch（transfer/assist/add_countersigner/claim/unclaim）。
3. **WorkCalendar 端口删除（§5.1 超时/§9，A5 收口）**：全仓零消费死端口；行业对拍定论＝历史耗时全行业一律墙钟、零引擎按人算日历（C7 按人算的 Task 参数是死参数、Flowable 已删），双日历口径不做；after_minutes 定稿为恒自然分钟。将来要工作日超时按 Flowable 形态重立（节点级具名日历+引擎级注册表+发布期校验），不复活本端口。公开面符号删除（api 快照测试同步）。

同批工程事实：实现中发现并修复首版闸门的穿透误拦（见 1）；并行会话的等待节点 WIP 同处工作区，全量套件的两例红（registry/world_catalog）属该 WIP 的未完成状态，与本批无关。

### 第十轮（2026-10-09，v2.3 续，对标第三批 A8 落地）

第三批启动（A8 先行实装；A11/A10 因并行「等待节点」WIP 占用 validator*/behaviors.py 落点，先出设计稿待其落地后动工——simulation-dryrun-design.md / deploy-validation-design.md）：

1. **consult 咨询实装（§5.1 动作全集/票数块/动作表联动）**：「先收集意见、原办理人最后拍板」＝派生 task_type=consult 意见任务（独立工作项：独立记录/意见/审计，不建 deadline、不进会签计数——**意见不占票**，outcome=agree/reject 由 type=consult 区分语义）；**主任务软挂起**＝同链（root_task_id 链，转办保持链）存在未完 consult → 主任务所有动作被拦（守卫挂 _claim_task_action 咽喉，覆盖 complete/reject/transfer/assist/加签，不引入新任务状态——意见全交回即解禁，复活零成本）；最后一条交回发 task_consult_finished 事件；主任务自身 deadline 时钟照走（咨询不豁免时限）。与 add_countersigner 分流：占票的加签/不占票的咨询。行业修正落地：不抄 C7 delegation 的 assignee 轮转。
2. **MRO 教训（工程）**：Mixin 桩模式要求提供方在 MRO 中先于消费方桩——TaskConsultMixin 位于 TaskOpsMixin 之后导致其守卫实现被桩遮蔽；守卫改为内联自含查询（task_actions.py），跨 Mixin 派发不再依赖基类顺序。

### 第十一轮（2026-10-09，v2.3 续，对标第三批 A11 落地）

部署期引用校验 L3+L4 实装（definitions/validator_deploy.py，由 deploy 在事务内调用——与纯设计时 validator*.py 分居：这两层要查库/查注册表/查目录）：

1. **L3 定义内引用**：call_activity 引入 `binding` 字段（§2.5）——deployment 绑定＝目标未发布 deploy 期 **ERROR**（Zeebe deployment binding 同义）；latest（缺省）＝**WARNING**（子流程可独立部署、运行期解析最新版，先子后父合法）；自引用（递归流程首版）合法跳过。service_task handler 未注册＝**WARNING**（实施修订：先 deploy 后 register_handler 是既有合法模式，测试即此用法）；strict 升 ERROR。
2. **L4 目录实体存在性**：取人位（assignee/assignees/candidate_users/recipients/reassign_to）CEL 表面量经 `subject_exists` 钩子（duck-typing 探测 org 丰富面，不动 SPI 四方法）；False＝WARNING、strict ERROR；None＝静默跳过（目录未实现该能力，零噪音——行业一致：组织实体引用部署期不校验，procedo 自持目录有能力做但默认不拦发布）。
3. **纪律落地**：`EngineConfig.strict_deploy_validation=False`（缺省）——全部 L3/L4 默认 WARNING 留痕（logger），可见优于静默；True 时升 ERROR 拦发布（fail-fast）。字面量提取 `string_literals`（lark AST，STRING_LIT token——宿主于 validator_deploy.py，cel.py 行数红线）。
4. A10（模拟试跑）设计稿就绪待下一批（simulation-dryrun-design.md；落点 behaviors.py 已随等待节点批释放）。

### 第十二轮（2026-10-09，v2.3 续，对标第三批 A10 落地——模拟试跑第二层）

模拟实例（simulated）实装（simulation-dryrun-design.md 第二层；第一层令牌模拟仍属 dry_run 域）：

1. **入口与标记**：`start_process(..., simulated=True)` 与 `RuntimeService.simulate(code, variables) -> SimulationReport`；实例行 `simulated` 列（迁移 0002）。条件边按初始变量**真求值**（与令牌模拟层的显式选择相反）。
2. **行为分支五点**（kind 知识住在行为里——`NodeBehavior.performs_external_work` 类属性声明外部副作用，引擎核心零 kind 分支，kind 守卫测试实证）：user_task 进入即完成（approval_exit=simulated，不建任务、不走 auto_pass 票数语义）；service_task 恒 **stub**（行业共识：模拟绝不执行真实副作用）；cc_task 不建传阅件；call_activity 递归传播 simulated（子实例同标记）；wait 冻结为卡点（不订阅、不建到时 Job——**卡点即报告发现**）。
3. **隔离（行业空白，procedo 一等公民化）**：事件不投 outbox（`CommandContext.suppress_events`——试跑不得惊动订阅方；路由审计行不受影响=报告数据源）；不建任何 Job（含实例时限）；`history.instances()` 默认排除模拟实例（`include_simulated=True` 可含）。
4. **报告**（engine/simulation.py，F2 现查模式不预存）：终态＋令牌时间线＋stub 清单（performs_external_work 节点到访）＋卡点（首个未完令牌所在）＋路由轨迹（wf_route_decision 现查——F3 资产天然数据源）。**报告诚实呈现覆盖度**：stub 与卡点都是发现。执行错（如公式错）按既有二分直接抛给试跑调用方（模拟失败=定义会挂， Caller 即诊断对象）。
5. 真实路径零影响（回归断言：真实启动仍建任务/发事件）；builder 产 FlowNode extra 袋的 getattr 惯例延续（同第十一轮）。

### 第十三轮（2026-10-09，v2.3 续，对标第四批 A9 落地——多实例子流程，对标系列完结）

Zeebe inputCollection/outputCollection 契约实装（multi-instance-call-design.md）：

1. **fan-out**：subjects 逐个解析（取人语义：查无传播→零子实例＝节点立即完成，skip 语义）＝每人一个子实例（`parent_index` 列记迭代序，迁移 0003）；输入映射按子求值并注入保留标识符 `subject`（catalog@mapping_input——`input_mappings={"dept": "subject"}` 每子拿自己的切片）。
2. **汇聚**：completion 公式（注入 `child_total/child_completed/child_failed`，catalog@completion 新位点）**只做提前收工**——命中即终止剩余 running 子（撤令牌与待办，对齐 terminate 形态；suspended/paused 属管理员域不动）；缺省 all＝全员结算；失败计数入 `child_failed`，公式可表达「一子失败即阻断」（completed==total）或「忽略失败」。**不做失败机制**（C7 教训：提前完成丢失「谁反对」）。
3. **聚合**：collect＝输出按 parent_index 对齐聚合 list（失败子位＝null 占位，下标稳定、完成序无关）；merge 仅限单子（validator ERROR 拦 MI+merge——多子逐子覆写即 last-wins，C7 公开痛点）。
4. **validator/catalog**：subjects 空/merge+MI/completion 空三规则（ERROR）；`subject`、三计数入目录（目录即版本承诺：加词=小版本）；completion 位接入 iter_expression_positions（表驱动静态检查）。
5. **工程**：subprocess_mi.py 拆分（行数红线）；builder extra 袋 dict→CallInstanceConfig 归一（`_mi_config`，同第十一轮 getattr 惯例）；迁移幂等化（基线 create_all 新库已含列则跳过——alembic 幂等测试实证 batch 多列追加的伪循环依赖，改 `op.add_column`+存在性守卫）。

**对标四批（A 档 8 项 + 修复 + 竞态窗）就此全部完结**：第一批修正确性、第二批立守卫、第三批上能力面、第四批 Zeebe 契约。行业修正版清单与拍板记录见 delta-industry-benchmark.md（对标明细两篇已移出仓库）。

### 第十五轮（2026-10-09，v2.3 续，收口批：时钟统一＋终止级联）

来源：收口盘点两处已核实语义缺口（与 escalate 批同日并行会话撞号——本批提交信息中写作「第十四轮」，登记序以 spec 为准：escalate 批先入，本批为第十五轮；提交 541369c/de8bb03）。

1. **时钟统一**：全表达式位 `now` 与 worker Job 租约/退避恒取 `EngineConfig.now`。盘点发现 8 个装配位点（路由条件 evaluation_variables、取人 resolve_subjects、会签出口 exit_reached、超时改派 fire 位、子流程映射、MI completion、消息 correlation 写入/启动匹配）装配上下文时未传 `now`（`expression_context` 缺省墙钟），worker Job 三处（create run_at/领活租约/失败退避）直用 `utc_now`——FakeClock 下被测对象与测试时钟不同源（route_audit 挂账「审计时刻与任务时刻不一致」同根，一并收口）。修复形态：三函数增 `now` 参数、十四调用点显式穿针（含 Review 补漏的驳回复活路径 reject_flow 侧 disapprove_exit——办理侧与驳回侧同一节点出口同一时钟；不是缺省改时钟——引擎位点必须显式传，缺省墙钟保留给无引擎装配面并写入文档）；`tests/semantics/test_clock_unification.py` 每位点一个「假钟阈值」判例（实施前 8/8 红、实施后全绿——判别力依赖阈值定在假钟未来/墙钟过去的区间）。
2. **终止/取消＝砍树**（§7 新段）：terminate/cancel/实例时限 cancel/terminate 三入口共用 `terminate_cascade`——未结算子实例（含暂停/挂起中的）递归同置终态、待办撤销留痕、父事件带 `cascaded_instances` 清单/子事件带 `cascade_from`。翻转 `tests/suite/test_construct_subprocess` 曾钉住的「孤儿运行」开放问题钉子；`test_terminate_cascade.py` 六走查（整树/孙层/暂停子/已结算不动/时限策略/无子空清单）。

### 第十六轮（2026-10-10，v2.3 续，`agent:` 写法零兼容删除——主体统一裸 id）

来源：用户裁定「彻底把 `agent:` 删掉」（2026-10-10）。背景：第十四轮已定「人字段＝裸 id」，`agent:` 前缀在引擎内零解析、零语义（§5.4 明文「是不是 agent 走 acted_as_agent 标志与宿主目录，不走字符串装饰」），仅余目录参考实现两处剥离兼容与审计展示写法——纯装饰；保留它反而制造「同一主体两种写法」在非互认比较点静默失配的隐患（§5.4 诚实口径段同款问题）。

1. **删除范围**：① `DirectoryStore.manager_of` 与静态 `OrgDirectory.manager_of` 的 `agent:` 剥离（AI 代理与用户一样写裸 id；裸 id 找不到人时按 agent 表找 owner 的能力不变）；② 目录写审计 subject 裸化（`agent:{id}` → 裸 id，操作类型由审计 action 承载）；③ §3.2/§5.1/§5.4、docs/API.md 与端口 docstring 写法收口；④ 测试钉零兼容（旧写法查无返回 None，不静默命中）。
2. **零兼容**：`agent:{id}` 写法（含存量图纸）不再被解析——`manager_of("agent:x")` 人表、agent 表都查无返回 None；escalate 位这样写会在 fire 时出故障单（可见错误，不静默）。
3. **保留**：Agent 一等身份（目录 AgentRow/凭证/状态机/owner 问责）与「AI 可作 assignee」能力原样；`user:` 前缀互认保留（§5.4）。

### 第十七轮（2026-10-10，v2.3 续，Agent 域整体移除——引擎对 AI 无治理职能）

来源：用户裁定「对 agent 本身没有任何审核与治理的职能」（2026-10-10，承第十六轮的进一步收缩；推翻第十六轮第 3 条「保留 Agent 一等身份」）。判断依据：AI 与人在行为上无法区分（同一待办通道、同一办理 API），引擎不该也无法区分主体类型；AI 的身份、凭证、问责、治理一律归宿主身份系统。

1. **删除范围**：① 目录 Agent 域全量——org_agent/org_agent_credential 两表、注册/状态机（trial-active-suspended）/凭证签发吊销校验/owner 查询、manager_of 的「找不到人按 agent 找 owner」特例（manager_of 回到纯人语义：人→部门主管、`org:`→部门负责人、查无 None）；② 引擎归因链——complete/reject/update_variables 的 as_agent 参数、wf_task_history 与 wf_variable_history 的 acted_as_agent 布尔列、CLI --as-agent、variables_updated 事件的 as_agent 字段、TaskHistoryInfo/VariableChangeInfo 字段、CommandContext.write_as_agent；③ 迁移 0004 删表删列（幂等，downgrade 不提供）；④ 测试净删 17 例（agent 生命周期/凭证/owner 升级/AI 快照定格），覆盖矩阵 org.agent_* 条目同步。
2. **保留**：「AI 可作 assignee」能力不变——AI 是普通主体（裸 id 字符串），领待办/办理/驳回/候选认领与人同一条路。超时自动办的 actor=system:timeout 语义不变（原 as_agent=True 实为「系统代办」的混用，随删一并澄清）。`user:` 前缀互认保留（§5.4）。
3. **归因口径**：历史与变量流水的归因＝acted_by 字符串（谁就是谁）；「这一步是不是 AI 办的」不再是引擎可回答的问题——宿主如需人机区分，自管主体命名空间或外挂审计映射。engine-v1 01/02 的 Agent 身份与 agent_credential 设计随批废止（权限模型 L1 收为 user_token/api_key 两类，AI 经宿主凭证以普通 principal 接入）。

### 第十八轮（2026-10-10，v2.3 续，取人语义收口——单人多人报错/组引用设计期拦截/护栏不写死）

来源：2026-10-10 用户对取人四问走查的裁定（单人节点配多人应报错；组引用要么报错要么展开；空解析应报错【核实为既有缺省，未动】；max_participants 不应写死）。组引用路线的行业对拍：BPMN 流派（Camunda/Flowable 等）组概念住候选池（认领时查目录），assignee 位误写组名同样静默；SaaS 流派创建时展开成具体人；**无任何引擎在 assignee 位做隐式展开**——故取「设计期报错」路线，错误消息指向两条正路（候选池 / CEL 展开函数）。

1. **单人节点多人＝错误**：未声明 `multi_instance` 而解析出多名 todo → `ParticipantCountMismatchError`（技术故障：挂起+故障单，首节点整笔回滚）——宽松并行退役，多人必须显式声明会签（声明与行为一致；skipped/auto_pass 不计多人）。零兼容：既有依赖宽松下发的定义需补显式 `multi_instance`。守卫住 `Kernel.resolve_participants` 咳喉（串行重解析不受影响——该路径必带 multi_instance）。
2. **人员位组引用＝设计期 ERROR**：`participant.group_in_subjects`——subjects（assignee/assignees/recipients）与 reassign（超时改派/升级目标）位的 `role:`/`org:` 字符串字面量发布期拦截（兑现 §5.5 规范化条款的既有承诺，此前代码未实现）；候选槽同引用合法（candidates 位跳过）；`user:` 前缀与裸 id 不拦。运行期不做前缀特判（§5.4 裸 id 铁律）。字面量提取复用 `string_literals`（lark AST）。
3. **contrib 补 `users_in_org(string)→users`**：`subjects_in("org:…")` 直接成员——取人位按部门展开的唯一写法（此前只有 `users_with_role`；`manager_of` 只取负责人一人）。
4. **`max_participants` 缺省 1000→None**：内核不替宿主选数值，显式配置才启用；三消费方（解析/传阅/加签）均已兼容 None（加签侧 `task_rework` 原 `>` 直比较改走 None 判断——本轮修出的实缺陷）。
5. **测试**：`tests/semantics/test_participant_strict.py` 13 例（四收口+users_in_org 决定性判例）+ 既有宽松夹具 13 文件补显式 `multi_instance`（行为不变、声明显式化）。

### 第十九轮（2026-10-10，v2.3 续，表决行统一口径——名单类查询收口）

来源：转办通知问题的排查走查扩成全库审计——「谁真正办过这一票」谓词全库缺失，六个名单类消费方清一色 `outcome != "cancelled"`，转办/协办/咨询/自动通过行渗入名单（六例实测：单人节点挂起、会签应办数膨胀违背票随人走、prev_task 读到协办收口行**改变路由**、auto_pass 策略**静默代投**、串行会签**无声死锁**、撤回误拦）。两处语义裁定（用户拍板「都收紧」）：auto_pass 不算表决（一次代投不得滚成终身代投）；转办人不算已参与（票由被转办人代为行使，多问一次人优于替人投一票）。

1. **§5.1 表决行条款**（本轮主条款）：表决行＝审批类任务＋agree/reject；轮次消耗行（串行会签专用）＝审批类且已终结。五+一位点统接 `procedo/tasks/vote.py` 单一谓词（`vote_criteria`/`consumed_turn_criteria`，SQL 下推）：驳回复活名单、prev_task·node() 判断面、auto_pass_participated、auto_pass_previous、撤回进展判据①、串行会签下一棒（behaviors 的 handled_assignees）。
2. **会签票数三计数不受影响**（TokenRow 计数器，dispatch 类动作不触计数——审计确认安全面）；历史查询面（已办列表含协办行）维持展示语义不变；`wf_route_decision` 历史 snapshot 不迁移（如实记录当时计算值）。
3. **validator 新规则 `user_task.exit.misplaced`**（走查顺带发现的不同族问题）：approve_exit/disapprove_exit 写在节点顶层会被 extra 袋静默收下，行为只读 multi_instance 内同名字段——出口公式零告警失效、静默回退全票。设计期 ERROR 指路（可见优于静默）。
4. **测试**：`tests/semantics/test_outcome_semantics.py` 行种类×消费动作矩阵（复活/路由/跳过策略/串行下一棒/撤回闸门/validator 错位），断言钉走查探针事实；既有测试全量回归（纯 agree 路径行为不变——谓词对其无差）。

### 第二十轮（2026-10-10，v2.3 续，初学者问答审计 D1–D6 拍板落地）

来源：初学者问答审计（docs_research/语义问答审计-2026-10.md，31 问四分类：17 安心/9 缺条款/5 未定义/3 矛盾）——用户认可全部审计建议后一次落地四笔提交（78dbdf9→ab97289）。

1. **D1 迟到到达吸收（§2.3）**：any 竞速收尾从「直接前驱集合」扩为 `graph.racing_basin`（直接前驱恒计入；途经其他多入边节点即止）——两跳以上长臂躲过旧取消名单会让**已完结节点被迟到到达二次激活重跑**（重复审批/重复副作用）。全量回归逼出两轮判定修正（纯结构可达误杀环回等待臂、剪掉直接前驱丢旧收尾语义）。
2. **D2 暂停拦截面（§7）**：完成跃迁拒 paused（finish_instance 与 move_token 到 end 同拒——终态只从运行态走）；update_variables 拒 paused（冻结快照，修数据＝resume→改→再 pause）；管理员手术（activate_node/cancel_node/move_token 到中间节点）**明文允许**且不改变暂停态；cancel/terminate 不拦（砍树对暂停子照常）。
3. **D4 出口不可达兜底（§4.1）**：user_task 全部待办办结而两侧出口均未达成 → 挂起+故障单（绝对门槛遇人数不足、缺省全票下混合票不再静默卡死）；配套 WARNING `exit.bare_threshold`（裸数字门槛提示改相对式）。**D3 条款化**：加签基名单＝加签时刻现时求值（非快照），漂移为明文语义。
4. **D6-b 引用检查收紧（C.4）**：删除「图纸零声明整体跳过」豁免——引用非保留标识符即 ERROR；盲区实证＝ai_review_demo 裸 assignee 藏在豁免后。**D6-a**：binding 两值都不锁运行期版本（部署校验文案+§2.5 明示）。**D5**：list_tasks 的 candidate 默认含已认领（组合 assignee="" 才是池内口径，docs/API.md）。**附带**：ProcessVariable 补入 api 公开面；竞态残留窗修复（对手在 claim-flush 后提交删行 → ObjectDeletedError 命令边界归一 TaskNotAvailableError，tests/edge 全量套件时红实证）。
5. **乙类九条顺带条款化（本附录下方「第二十轮随批条款」）**：first_match 边序、驳回侧撤销标记、驳回归零范围、重提任务可见性、复活关联、子流程驳回边界、委托时点、move_token 两坑、候选计票。
6. **测试**：+17 例（late_arrival 3/pause_admin_surface 5/exit_unreachable 6/m4 裸 id 语义升级/wait 夹具改写），905 全绿；存量修补＝examples 七模板与 13 测试文件补变量声明（纯增量）。

**第二十轮随批条款（乙类 B1–B9，审计已定行为补成文）**：① first_match 并列命中＝flows 数组声明序取第一条真边（重部署按新序；§2.4）。② 驳回侧剩余待办撤销＝outcome auto_pass＋文案「节点已否决」＋cause_token_id（不复用 approve 侧 on_exit；§5.1）。③ 驳回归零＝取消**全实例**未完令牌（不限兄弟臂、不评条件），已完臂成果保留、复活后汇合靠 join_gate 不重跑（§5.1）。④ 驳回到发起人：重提任务只带固定提示不带驳回 comment；实例变量不清（显式携带才合并）（§5.1）。⑤ 复活新任务 created_at/deadline 全部重算，活任务行不带 cause_token_id（关联查历史侧）；会签计数按 token 隔离从零起步（§5.1）。⑥ 子流程内驳回性以子实例为界（传父节点码＝断言失败），不终止子实例、父 call 持续等待（§5.3）。⑦ 委托只在取人解析时刻判窗替换，窗口结束已派待办不归还、无回扫（§5.4）。⑧ move_token 直调 activate 绕过 all 放行门（现状保持）；挂起实例上 move 后实例仍 suspended 不自动恢复（§2.3/§11）。⑨ 候选制一张共享待办 item_count=1，谁认领谁办理计一票（§5.5）。

### 第二十一轮（2026-10-14，全仓 review 修复批——四份报告 docs_research/，12+ 提交）

来源：全仓 review 四批（开放面 REST+MCP 深读 / designer+web / 修复代码回归审查 / 横切专项），6 P0+15 P1 全部实证修复；本条录语义级变更（行为级细节见各提交与 docs_research/ 四报告）。

1. **故障单×实例状态交叉守卫（§8）**：resolve(resume/retry) 仅接受 suspended——修前 terminate 不联动关单，对残存 open 单可把**已终止实例复活为 running**（零未完令牌永久卡死）；paused 指路 resume_process。terminate/cancel 级联**整树联动关闭 open 故障单**（resolution=`instance_{end_status}` 非五动作标签；resolve 自身 cancel/fail 传 close_incidents=False 防事件双发）。skip 对终态实例拒绝（防僵尸令牌）。
2. **correlate 实例定向（§7.2）**：`correlate_message` 增 `instance_id` 参数——signal 面（REST/MCP）只消费本实例的 open 订阅，**防串单**：修前全局 FCFS 下两实例等同 (name,key)，对 B 发 signal 会把消息消费给 A（回执核验只防误报成功、防不住副作用落错单）。定向模式不做启动匹配；publish 路径（全局 FCFS）零变化。
3. **withdraw 重复撤回守卫（§5.1）**：本人在本节点已有在办待办即拒绝第二次撤回——修前双击/重试产出双令牌双待办，其一永久无人收口。按「本人在办」判定而非按节点（并行会签他人的在办不拦合法撤票）。
4. **错误归因帧补口**：wait 收口的路由调用与驳回的声明式 on_exit 入归因帧（修前 activity_code=None——incident 定位/挂起定位/on_fail 三面同时失效）；on_fail 多令牌逐个执行。
5. **开放面契约（§12/§13 对应面）**：REST instances/events 分页 limit+1 探测（修前 next_cursor 恒 None 第二页不可达）；InputContractError→422；NaN/数值字段归一 422；RequestValidationError 统一错误体；transfer 缺 to_user 422（孤儿任务根除）；update_variables 终态拒改 409（挂账兑现）。MCP：业务错误 isError=True 统一 JSON；McpToolError/UnknownToolError/McpConflictError 三分类；写工具 actor 必填（兑现本设计 §127 承诺）；三查询工具分页；state 白名单。
6. **物理与文档**：wf_event_outbox (occurred_at,id) 复合索引（迁移 0006）；wf_route_decision id 改可排序串（修前随机 UUID——路由轨迹顺序随机）；instances/paged_tasks 列表 id 次键。spec §10 补 9 成员点名、§14 列名修正；API.md/integration.md 计数与漂移收口。

### 第二十二轮（2026-12-28，多智能体对打修复批——三个已复现缺陷 + 一条设计定案）

来源：多智能体对打（AI 设计师冷启动 + 人物角色只经 REST/MCP 对打 + 脚本化异常矩阵，产物 out/agents_battle/FINDINGS.md 本地留档），三个真缺陷均先红测试后修；行为级细节见各提交。

1. **出口不可达兜底与触发票同事务（§4.1）**：兜底在投票命令内抛错致整笔回滚——投票人拿 500、任务回 ready、票与理由零留痕，故障单文案却用回滚前的数字。改为有命令上下文时同事务挂起+开故障单（票落账、三计数与持久态一致；守卫拆 `engine/exit_guard.py`）；无上下文/模拟实例保持抛错。处置口径成文：resolve skip 或 cancel/fail；resume 对卡死节点不适用（命令回滚）。
2. **deploy 与 validate() 同入参（§2 / 手册 04）**：deploy 调 `assert_valid(definition, node_registry)` 不传表达式函数注册表与目录配置——未注册函数、参数个数不符的定义经 REST 与 MCP 的 deploy 均 200，运行期才挂起并留孤儿故障单。新增 `assert_deployable`（入参单源），deploy 改走它；「谓词误用取人位发布期拦」自此在 deploy 面兑现。运行期闸门「须返回人或人列表」改由声明返回 users、实际返回布尔的宿主函数覆盖。
3. **加签分母与可办名单同口径（§5.1）**：加签算 `item_count` 的基名单按表达式**原始**名单重算——有委托的会签创建时已「替换+去重」，一加签分母虚高（3→5，实际 4 人），全票/缺省出口永远差一票，全员同意后照样出口不可达。现时求出的基名单补创建同款的委托替换后再算分母（D3 现时求值保留；存下的名单仍是原始人名，复活时按当时委托再替换）；`_delegation_replace` 转公开 `delegation_replace`。
4. **加签人与门槛（§5.1，设计定案）**：出口公式说了算——全票/相对出口下加签人是必要票；绝对门槛下门槛达成时尚未投票的席位（含加签人）由引擎自动通过归档（加签≠必审）。要让加签人必审，用相对式出口；只想要意见用 consult。`exit.bare_threshold` 告警文案与手册 06 同步提示。

### 第二十三轮（2026-12-28，REST 运维面收尾批——多智能体对打 FINDINGS #7/#12/#15）

来源：上一轮对打遗留的「该修」清单按最新定位（AI 当集成者、Python 进程内为主）分档后的小批。各条均先红测试后改；行为细节见 `tests/test_rest_maintenance_surface.py` 与 `tests/suite/test_ledger_strategy_auto_pass.py`。

1. **REST 故障单处置端点（§12）**：`POST /v2/incidents/{id}/resolve`（五动作，body `{action, actor}`；动作词表在路由层收敛为 422——内核未知动作是裸 ValueError 会落 500）。此前只有 MCP 的 resolve_incident 能处置，独立部署的运维被迫换通道。
2. **只校验不发布 + deploy 响应告警（§12）**：`POST /v2/definitions/validate` 返回 `{ok, issues}`，口径＝`RepositoryValidationMixin.pre_deploy_issues`（设计时 + 部署期 L3/L4，与 deploy 事务内两道校验同入参同严格度）；deploy 响应新增 `warnings`（WARNING 级逐条；ERROR 照旧 422）。修前 REST 发布通道看不到任何设计期/部署期告警，AI 设计师只能起内存引擎彩排。
3. **claim/unclaim 走身份头（§12）**：认领人读取顺序＝`X-Procedo-Actor` > `body.user`（旧写法兼容）> `body.actor`；全缺 422 指路。修前全站只有这两个动作不读身份头，漏传时错误消息里的用户名是空的。
4. **账本 oracle 补策略自动通过（测试基建）**：`assert_vote_ledger` 的旧文案「auto_pass 归档不动计数」漏了创建时的参与者策略命中（`approve_count = len(skipped)`，归档行 outcome=auto_pass、事件 reason=strategy）。修正为「表决行 + 策略自动通过 − 撤票 == 计数」，对打里串行会签实例的账本判例自此可通过。
5. **MCP 定位与文档收口**：MCP 冻结 19 工具，不与 REST 合并（协议/进程模型/依赖权重不同；共享面在 `procedo.api` 服务层，不在传输层）；工具描述补 skip 手术范围、孤儿故障单关闭路径、消息缺键口径、deploy 先 validate_spec。手册 07/08、API.md、integration.md、SKILL.md 同步：发起口与修改口闸门不对称（start 只过 input 契约）成文。

### 第二十四轮（2026-12-28，全仓 review 批 0——五个 P0）

来源：全仓 review（六面并行深读 + 主会话读码复核与探针实证；报告 `docs_research/全仓review-2026-12-28.md` 本地留档）。五条均先红测试/探针后修，五个独立提交。

1. **撤回只接受审批表决行（§5.1）**：`withdraw` 入口补 `task_type == "approval"` 校验。修前只校验 `outcome=agree` 与本人：咨询人把意见交回后撤回，会在主节点令牌上重建一条 approval 待办——咨询人凭空得票、原审批人被 auto_pass（探针实证）。咨询/协办意见不是票，一律拒绝（回归 `tests/semantics/test_withdraw_vote_rows.py`）。
2. **命令内嵌套引擎调用复用外层事务（§8 命令原子性）**：新增命令上下文（ContextVar）——命令内再调引擎公开 API（模拟查桩的根实例上溯、宿主 handler 内读 history 等）不再另开会话，直接在外层会话/事务内执行；异常随外层一起回滚。修前内存库（StaticPool 单连接）下嵌套会话关闭时的 COMMIT/ROLLBACK 会把外层已 flush 未提交行提前落库，模拟失败会留下 running 半提交实例（探针实证）。故障单记录等「回滚后独立事务」路径在事务结束后恢复上下文，语义不变（回归 `tests/semantics/test_command_atomicity.py`）。
3. **示例页 JS 字面量转义（contrib/web）**：`_demo_page` 的 `code` 经 `json.dumps` 后再转义 `<`/`>`/`&` 为 `\u003c` 等。修前 `</script>` 可提前结束脚本块（反射 XSS；配置定义目录时同源还有文件写面）。补 `</script>` 回归。
4. **设计器发布门禁（designer）**：`saveNow` 返回成功/失败；发布前必须保存成功，且只允许 `defInfo.source === 'db'`（顶栏入口同步收窄）。修前保存失败仍继续发布＝发出库里上一版草稿；db 形态下打开本地文件（source=local，保存只导出）也能点发布＝发出库中同 code 的另一份定义（review P0-4）。
5. **PG 夹具重置护栏（测试基建）**：`PROCEDO_TEST_PG_URL` 指向的库名不含 `test` 时必须显式 `PROCEDO_TEST_PG_RESET_SCHEMA=1`，否则套件拒绝运行。修前每个测试前无条件 `DROP SCHEMA public CASCADE`——变量指错即整库 schema 被删（review P0-5）。

### 第二十五轮（2026-12-28，全仓 review 批 1——内核语义边界六条）

来源同第二十四轮（报告本地留档）。六条均先红测试后修、六个独立提交。

1. **协办收口按主任务链（§5.1）**：主任务终态收口协办时按 `root_task_id` 过滤（修前扫描整个令牌——并签 A/B 同令牌，A 办结会把 B 发起的协办也归档成 `assist_cancel`，受托人 `complete_assist` 报「任务不可操作」）。
2. **模拟机器人每轮只办一个待办（模拟域）**：修前拿一次 pending 快照连办，第一条办结触发会签出口 `auto_pass` 其余待办（行已删），循环继续用陈旧 id → 报「任务不可办理」被当成停点，报告假卡死（流程其实健康）。
3. **L4 豁免展开型词汇参数（部署期校验）**：`users_with_role('eng_lead')` / `users_in_org('d_eng')` 的角色名/部门码不再交 `user_exists` 当人查（修前 strict 部署校验把推荐写法判 `participant.subject_unknown` ERROR 拦发布）。
4. **加签分母补发起人席位移交（§5.1）**：加签的基名单走与创建同一条管线（席位移交 → 委托替换）。修前只补委托：上级已在名单时创建撤掉发起人席，加签把原席算回去，全员同意仍出口不可达。
5. **撤回/驳回取消下游展开子实例（§5.1/§7）**：取消 `call_activity` 令牌时按 `parent_token_id` 把未完结子实例整棵子树同事务置 cancelled（子先父后，`cascade_from` 溯源）。修前子实例继续 running、待办在办，父侧重入再起一个（外部动作重复/孤儿）。
6. **MI 空 subjects 在 completion 前短路（§2.5）**：0 子时直接按「空集合＝立即完成」收口，completion 公式不参与判定（修前 `child_completed >= 1` 恒假，节点永久 unfinished、无故障单的静默挂死）。

### 第二十六轮（2026-12-28，全仓 review 批 2——基础设施四条）

来源同前。四条先红测试后修。**两条结构性项明确挂账**：连接守卫（`_ConnectionGuard` 嵌套归还双释放/RLock 自动释放假设不成立，review B11）与模拟虚拟时钟注入 `config.now`（review B14）需要专门设计（显式租约/时钟上下文），单列一批，不在本轮硬改。

1. **目录读复用命令会话（§9）**：新增 `persistence/session_scope`（命令上下文绑定会话，按引擎/SQLAlchemy Engine 双口径匹配）；目录读路径（queries/roles/delegation）经 `directory/read_scope.read_session` 复用外层会话。修前手册推荐装配（内存引擎 + `DirectoryStore(engine.session_factory)`）命令内取人即另开会话、关闭 ROLLBACK 抹掉外层行 → 启动 `LockConflictError`。
2. **只给 major 取该分支最新 revision（§6.2）**：`_published_row` 补 `order_by(revision desc).limit(1)`；revision 单独指定改为 422 语义错误。修前 SQLite 按插入序返回最旧 revision——`start_process(major=1)` 跑 v1.0 而非 v1.2，`get_definition(major=1)` 同样。
3. **已办按人查询取最近 + REST 翻页（§11/§12）**：`task_history` 的降序条件从「instance_id 与 assignee 都不给」改为「instance_id 为空」（按人＝最近优先，并补 id 次键）；REST `/v2/tasks/history/search` 取 `offset+limit+1` 后本层切片——修前按人返回最旧 200 条且第二页不可达。
4. **模拟实例不发 variables_updated（§10）**：`_sync_variable_history` 对 `instance.simulated` 跳过外部更新事件（修前该事件绕过 `record_event` 的模拟静默直接进 outbox）。

### 第二十七轮（2026-12-28，全仓 review 批 3——REST/MCP 契约面八条）

来源同前。各条先红测试后修；REST 与 MCP 各一提交、示例与 SKILL 一提交。

1. **messages/search 翻页（§12）**：offset 由路由层切片（`page_payload`），修前只放大 SQL LIMIT——第二页恒第一页、游标不终止、深 offset 放大成千万行扫描。
2. **输入形状守卫全覆盖（§12）**：messages/jobs/incidents/events/instances 的 filter 值、publish 的 name/payload/message_id/ttl、tasks 的 users/target/outcome、complete/reject 的 variables 全部路由层守卫；修前 `name=["m"]` 存成 `"['m']"`、`users="u2"` 静默空操作、多处裸 500。
3. **`reject` 支持 variables（§11/§12）**：REST 与 MCP 同补（内核本就支持）——SKILL 契约 4「驳回理由经 variables 回写」不再只有 Python 门面能原子做到；`complete` 的非 dict variables 由静默丢弃改 422。
4. **错误映射（§8/§12）**：新增 `InstanceStateError`（status=409）——孤儿故障单 `skip`、paused/终态实例 `resolve resume` 不再裸 ProcedoError/assert 落 500；deploy 的 `target_major` 路由层形状守卫 + `_baseline` 改抛 `DefinitionError`（422）。
5. **认领优先级（§12）**：claim/unclaim 改为与全站 `actor_of` 同序（`body.actor` > 头 > `body.user` 兼容），修前与其它动作相反。
6. **MCP 校验口径（§13）**：`validate_spec` 改走 `pre_deploy_issues`；deploy 响应附 `warnings`；`resolve_incident` 动作词表校验、`list_my_tasks` 死档收窄、`reject_task` 补 variables。
7. **jobs/activate 线程池（§12）**：同步写命令 `activate_jobs` 移 `run_in_threadpool`——修前 async 路由在事件循环线程上做 DB 写，SQLite 锁竞争会卡死全部 /v2 请求。
8. **示例与 SKILL（§5.5 消费面）**：todo_center 候选池查询补 `assignee=""`（他人已认领任务不再进「我的待办」、本人不重复）；SKILL 契约 1 配方同步；金额非数值 422。

### 第二十八轮（2026-12-28，全仓 review 批 4——测试与 CI）

来源同前（纯工程质量批，无内核语义变化）。

1. **迁移漂移真检测**：新增 `compare_metadata` 对 `upgrade head` 库的空差断言（旧测试是当前 metadata 对当前 metadata 的自证循环，ORM 加列忘写迁移永不红）；旧库升级指引改为 `stamp 0001_baseline` 后 `upgrade head`——直接 `stamp head` 会让 0002–0008 的存在性守卫整体跳过，早期 create_all 旧库永久缺列。
2. **CI 补齐**：`needs_http` 真服务器冒烟与 designer（`npm ci` + `npm run build`）进入 gates workflow——此前两档永不执行。
3. **假绿收紧**：钩子写入测试断言路由真选中条件边；CEL 错误截断改单元级；一票否决回退与模拟咨询停点改精确断言。
4. **版本与卫生**：designer `package.json`/`package-lock` 版本纳入守卫并跟随 `procedo.__version__`；版本元组比较单源；删除失效的 gateway 迁移脚本；todo_center 惰性应用（import 无建引擎副作用）。

### 第二十九轮（2026-12-28，全仓 review 批 5——文档收口）

来源同前（纯文档修正，无行为变化）。

1. **操作指引**：`procedo tick` 示例改 `--db`（CLI 不读 `PROCEDO_DB`）；默认内置调度归于 REST 进程（设计器 web 缺省关且不连运行时库）；`PROCEDO_DB` 适用面三处统一（REST/MCP/Alembic；嵌入式用 `EngineConfig`、设计器用 `PROCEDO_DESIGNER_DB`、CLI 用 `--db`）；目录协议补 `is_member`（内核候选判定直接消费）；手册 06 deadlines 改 dict 写法；手册 07 simulate 隔离口径更新；SKILL 设计器挂载与变量声明修正；API.md 的 `fail_job` 参数与 MCP 工具名对齐真实签名。
2. **spec 自身漂移**：事件 id 可排序串、`task_type` 补 consult、定义文件只支持 JSON、contrib 词汇六个、`TaskNotAvailableError`、工作日历表述清除、`message_received` 三路先发、`resolve_incident(incident_id, action, actor)`、C.5 冲突族改名。
3. **产品文档**：engine-v1 00/03 补 Agent 废止注记（04 已有）；designer-simulation-plan 批 3 补排练面移除注记；product/README 状态、scaffolding-plan 本地路径去承诺；README 的 MCP 定位与测试数；全量相对链接校验零断链。

### 第三十轮（2026-12-28，全仓 review 批 6——守卫与账本）

来源同前（工程守卫批，无行为变化）。

1. **投影守卫改 AST 并收紧**：`from procedo import <子模块>` 不再整体放行（`from procedo import engine` 可绕过门面，2026-12-28 review X12）；docstring 示例不误伤；`import procedo`（元数据）与 contrib 层内自引用保留；新增守卫自检用例。
2. **kind 分支守卫扩形**：单引号、字面量在左、`in (...)`/`not in (...)` 形态均纳入扫描——引擎核心零 kind 分支铁律的扫描面补齐。
3. **账本覆盖延伸**：wait 消息命中与候选认领两条确定性走查接入 `assert_instance_ledger`（票数/已办对账/终态契约）。

### 第三十一轮（2026-12-28，修复后复查批——命令内再进引擎 / 加签分母 / 传输面守卫）

来源：全仓 review 批 0–6 落地后的复查（docs_research/全仓review-2026-12-28.md 第十节）。

1. **命令内再调用引擎（统一规则）**：命令内（handler、声明式钩子）调任何引擎入口都复用当前命令会话——`runtime.variables_of` / `messages.waiting` / `messages.list_messages` 改走命令管线（修前自开会话：内存库把外层命令挂死、文件库对在途实例报不存在）；目录写（`DirectoryStore`）加入当前命令事务并包一层存档点（修前内存库半提交、文件库必然 `database is locked`）。**嵌套写命令＝独立原子单元**：存档点执行，失败只回滚这次调用、事件缓冲截掉回滚区间、触及的实例在外层提交后以独立事务记故障单并挂起（外层可捕获异常继续；外层整体失败只记外层错误、不重复）——修前嵌套失败被吞会留下半提交（票记成同意、待办消失、无故障单）。**变量归因在嵌套边界分段结算**（外层段按外层归因、嵌套段按嵌套归因，并恢复外层归因与事件静默标志）——修前整条命令被嵌套的归因覆盖。SQLite 边界：外层尚未写过时的只读嵌套（引擎内部定义查询）不开存档点（避免钉住读快照导致 WAL 下并发写者冲突）；pysqlite 传统事务模式下存档点前按需补 BEGIN（否则外层只读过时 RELEASE 会提交整个事务）。
2. **加签分母（K4-R）**：加签重算分母走创建同一条名单管线「求值 → 自动通过策略分流 → 发起人席位移交 → 委托替换」（`participants/roster.evaluated_roster`，创建与加签共用）；分母＝自动通过席 + 委托替换去重后的待办席 + 名单外的已加签人数（按席位计数，不再按人名并集）。修前漏了策略分流：与 `auto_pass_participated` / `auto_pass_previous` 组合时被策略跳过的人被换座/弃座，分母少 1，加签人一票即全员出口。§5.1「与创建同管线」条款由本条兑现。
3. **传输面入参守卫（REST + MCP）**：REST 四个路由文件的全部请求体字段进表驱动矩阵（`tests/test_rest_input_guard_matrix.py`，AST 完整性守卫——新字段未进矩阵即红）；数字字段严格整数/数值（字符串、小数、1e400/inf 一律 422）、文本字段不再 `str()` 强转（对象一律 422——修前 `to_user` 传对象落库成假办理人）；`complete_consult` 的 opinion 词表在路由层收敛（非字符串不再落 409）。MCP 同口径（`contrib/mcp/_args.py`，19 工具读参位点全接入，矩阵 `tests/test_mcp_input_guard_matrix.py`），`call_tool_result` 非业务异常兜底为 `isError=True`＋`InternalError` 统一体（内部细节只进服务端日志）。
4. **小项**：`InstanceStateError` 入公开面（REST 409 语义）；`instances`/`paged_tasks` 降序排序次键改 `id.desc()` 同向；文档修正：手册 06/11/12 的调度默认（设计器 web 缺省关、REST 独立进程缺省开）、integration 认领人优先级、SKILL 候选池写法、AGENTS 篇数。

## 附录 C：类型清单（须提前定义的全集）

原则：**跨边界的类型提前定，业务语义类型不进内核**（Money/TicketPriority 之类由插件用 JSON Schema format 扩展表达）。五条边界：图纸↔引擎、表达式↔变量、函数↔校验器、API/事件↔外部、数据库↔代码。

### C.1 值类型与 JSON↔CEL 映射【v2 定义】

变量域 = JSON Schema 原生类型：string / number / boolean / array / object / null ＋ format 白名单（date-time / date / uuid / uri）。

| JSON | CEL | 落盘规则 |
|---|---|---|
| string | string | 原样 |
| string + format:date-time | timestamp | 落盘回 ISO 8601 UTC 字符串 |
| number | int / double | 统一 number，整数值比较自动 unify |
| boolean | bool | 原样 |
| array | list | 原样 |
| object | map | 原样 |
| null | null | 原样 |
| —（表达式内可用） | duration | **变量域永不出现**；落盘转秒数（number） |

### C.2 主体与参与人（见 §5.5）

Subject：人字段＝**裸 id**（`u_zhang` / `bot1`，引擎不解析前缀）、组字段＝`role:{name}` | `org:{code}`【v2.3 第十四轮，见 5.4】；ParticipantSet 两槽；函数类型词汇（参数与返回共用，另含 CEL 原生标量）：one_user/users/groups/mixed/bool。

### C.3 状态枚举（全部封闭，validate 拒绝未知值）

实例 running/paused/completed/cancelled/terminated；定义 published/retired（**v2 取消 draft**）；任务活表 ready/completed/cancelled；已办 outcome agree/reject/transfer/auto_pass/withdrawn；令牌 unfinished/finished；Job scheduled/…/dead-letter（值开工时对齐现状）；故障单 open/resolved 及处置 resume/cancel【v2 扩 retry/skip/fail】；推进 any/all；路由 first_match/all_match；会签 parallel/sequential；deadline 动作 notify/reassign/escalate/auto_approve/auto_reject【v2.2 列表形态】；实例时限策略 mark/cancel/terminate【v2.2】；无人策略 raise/to_admins；幂等复用 reject/return_existing/allow_duplicate。

### C.4 表达式命名空间与内置函数签名【v2 定义】

| 命名空间 | 类型来源 |
|---|---|
| input.* | 按 input JSON Schema |
| payload.* | 消息上下文（仅 start_on_message 位，7.1）：消息载荷，形状消息侧才知（静态不查引用） |
| vars.* | 运行时（静态检查按声明：已声明图中引用未声明变量＝ERROR〈位点〉.variable.unknown——对齐 §4.3 与实现【2026-10-10 审计对齐，此前的「降级为警告」为残留旧文本】；图纸未声明任何变量时**同样检查**——引用非保留标识符即 ERROR（「空声明豁免」已删除【v2.3 第二十轮，审计 D6-b 收紧】：无 variables 段的图纸不再把引用错误推迟到运行期） |
| task.* | **位点相关快照**（静态检查：非可用位引用 task.* 即 ERROR task_unavailable）——超时改派位 ✓：{id, assignee, outcome:null, created_at, deadline_at}（fire 时注入，活任务无 outcome）；会签出口位 ✓：{item_count, approve_count, disapprove_count}（每次办理后注入）；条件求值/输出映射位注入为后续项（开放问题 C5） |
| initiator | subject |
| instance | 实例全局事实 {id, started_at, business_key}（全位点注入；started_at 为 datetime 与 now 同口径，可直接做时长运算；dry-run/公式试算面注入占位形状；2026-10-09 落地） |
| now | datetime（引擎统一时钟 naive UTC；一次装配钉一时刻，expression-dataface F1；**全引擎位点恒注入 `EngineConfig.now`【v2.3 第十五轮时钟统一】**——FakeClock 下条件求值、任务时限与路由审计同源；`expression_context` 缺省墙钟仅供无引擎装配面：dry-run 静态预检、web 公式试算） |
| prev_task | 上一站已完成任务快照 {assignee, outcome, comment, finished_at, used_time}（条件+取人位；查无不注入，F2；used_time 为自然时长口径——暂停剔除待定） |
| item / index | 按数据展开（multi_instance.items）的第 k 条数据 / 序号（**仅子流程输入映射位**：items 模式按子求值时注入；index 从 0 起、与 collect 聚合下标一致；subjects 模式注入 subject 同理；2026-12-30） |
| error | 节点错误 {code, message}（**仅出错连线条件位与 error_mappings 位**：节点出错并被 on_error 接住时注入；code＝NodeError 的 code，其余取原始异常类名；2026-12-30 出错处理批） |
| node("code") | 引擎注入函数 → 平铺 {assignee, outcome, comment, finished_at, used_time, runs, skipped, item_count, approve_count, disapprove_count}（runs=已结束轮数；票数取最近轮令牌三计数；查无＝固定形状：人物 null 计数 0，F2） |

contrib 签名（便利包，可选，纯基于 OrgDirectory 端口实现）：`manager_of(one_user)→one_user`（返回其上级；吃 `org:` 返回部门负责人；吃 `role:` 设计期报错）、`users_with_role(string)→users`、`has_role(one_user, string)→bool`。部门类词汇（org_of 等）数据源无端口支撑，由宿主注册。自定义函数注册必须带全签名（参数＋返回，词汇表见 5.5）；内核注册表出厂为空。词汇目录（标识符＋函数，含中文 label 与位点）权威在 `expr/catalog.py`。

### C.5 词法与单位规则【v2 定义】

- code：`^[a-z][a-z0-9-]{0,99}$`；**组引用**：`^(role|org):[A-Za-z0-9_@.\-+]+$`（人字段＝裸 id，不设前缀约束）；id 一律 UUID 字符串。
- searchable 变量仅限 string/number/boolean（object/array 标 searchable → validate 报错）。
- correlation_key 表达式必须求值为 string（否则设计期报错）。
- 会签出口＝CEL 布尔公式（4.2；缺省＝该侧全票），旧专用语法 BNF 已随位点统一退役。
- 单位：时长一律分钟（after_minutes），落盘秒数；金额无单位纯数值；时区全 UTC。
- deadlines：after_minutes 必须为正整数；同一节点上限 8 条；顶层实例时限 deadline 为单对象（非列表）。
- priority 取值 0–100（小→大＝低→高），默认 50。

### C.6 错误与 DTO

异常四族：定义类（DefinitionError：UnknownNodeKind / InvalidDefinitionData / 校验失败）／运行类（handler、求值异常）／冲突类（LockConflictError / DuplicateStartError / TaskNotAvailableError）／插件类（插件自定义）。每族映射 REST `error.code`。对外 DTO：TaskInfo / TaskHistoryInfo / InstanceInfo / EventInfo（✓ 已有）＋【v2】JobInfo / IncidentInfo / DefinitionInfo / 搜索请求响应（filter+sort+cursor）。

### 第三十二轮（2026-12-28，修复后复查第二批——「把问题都修掉」）

来源：全仓 review 修复批落地后的复查清单全量清账（用户逐项拍板；MCP 一项明确
「当然要保持一致」）。范围跨内核/传输/设计器/测试资产四处。

1. **MCP 与 REST 三面同构补齐**：19→21 工具，补 `cancel_instance` / `terminate_instance`
   （§13 已同步；冻结裁定由用户修订为「与 REST 一致优先于工具数冻结」）。
2. **待办三过滤维开放**（§12 已改注）：`list_tasks` 扩 `flow_code` / `priority` /
   `due_before`，REST tasks/search、MCP list_my_tasks、CLI `task list` 三面透传；
   `priority` 补节点声明面 `UserTaskSpec.priority`（0–100，缺省 50）——此前只有
   字段与默认值、无任何写入口。
3. **独立进程装配第四钩子**：`PROCEDO_SETUP` 增 `org(db_file) -> CoreOrgDirectory`，
   在词汇解析前调用（DB 版目录 + 默认词汇组合可用）；优先级 显式参数 > PROCEDO_ORG >
   setup.org。
4. **历史时刻与排序收口**：已办行/变量血缘行的 `created_at` 改走 `config.now()`
   （修前列默认墙钟）；历史行 id 改引擎可排序串（同事件 id 形）——冻结钟/虚拟钟下
   `ORDER BY created_at, id` 仍保插入序；variable_history 查询补 id 次键。
5. **竞速收尾归因**：`cancel_racing_arms` 取命令上下文 `write_actor`（任务办理＝
   办理人、超时策略＝system:timeout），无发起人的自动推进才记 system。
6. **内存库连接守卫重做（B11）**：RLock+双事件释放 → 显式计数租约（checkout 压栈、
   reset 弹栈、记录 GC 时租约 __del__ 兜底）——修前嵌套会话会把锁提前放掉（串行化
   失效）、属主线程死亡不自动释放（挂死他人）。
7. **模拟虚拟时钟接入引擎时钟（B14）**：ContextVar 感知的 now 包装装到
   `EngineConfig.now`，只在本上下文生效；simulate 与 scenario 两个驱动入口全程在
   上下文中，推钟后新建的定时器/审计时刻按虚拟「现在」计（修前按墙钟，长序列到期
   顺序错乱）。
8. **随机结构词汇扩参**：random_gen 8→13 类块（新增候选认领 / 咨询 / 协办 / 加签 /
   委托），执行计划与 runner 同步扩动作；120 迭代随机套件全绿。
9. **设计器三点 + REST 响应模型**：readonly 审计面加载最新发布版（无发布版回退草稿，
   顶栏徽标）；样式全部作用域化到 `.procedo-designer`（宿主页不污染，守卫测试）；
   依赖声明改 peerDependencies（宿主提供 React/ReactFlow）；REST 端点补
   response_model（`contrib/rest/_responses.py`；自由形状响应保持 dict 并注明）。
10. **长尾**：`trace_instance`/`events`/`task_history` limit 参数化（缺省全量）；
    `runtime.list_instances` 并入 `history.instances`（薄别名）；start_on_message
    声明按定义行 id 缓存；`_binary_op_count` 口径修正（比较/三元计入、一元号不计，
    拆 expr/cel_guard.py）；演练台 withdraw 进词表 + `--history-limit` 可调。
11. **环境**：仓库根目录 db 残留清场（8 文件移到 /tmp 备份，不删）；conftest 启动
    守卫生效（无残留时普通 `uv run pytest` 即可）。

### 第三十三轮（2026-12-28，终态收尾与撤回重建——随机动作风暴偶发失败的根因清账）

来源：上一轮收口复验时随机套件偶发失败（10 个哈希种子 ×120 迭代挂 2 轮，单跑不复现）。
最小化后是一个家族——实例落终态、取消 `call_activity` 令牌时只处理了令牌本身。
§2.3「到达 end 的收尾」与 §5.1 撤回条款已同步。

1. **结束节点收尾**：`EndBehavior` 进入时先做竞速收尾，再取消实例内其余全部在途令牌
   （`Kernel.cancel_inflight_tokens`，`by=instance_completed`）。修前只有汇聚到 end 的
   竞速臂会被取消：两个分支各通向不同结束节点时，先到的一支完成实例，另一支的令牌与
   就绪待办留在已完成的实例上（手册成文契约「其余在途臂收尾取消」未兑现）。
2. **终态后停路由**：`Kernel.route` 逐边前与连线钩子后各判一次实例终态。修前节点同时
   连向 end 与人工节点时，end 先被激活、实例完成，另一条出边照样激活出僵尸令牌；钩子里
   嵌套终止同理。
3. **子实例跟随结算**：`token_children` 的取消路径从「撤回/驳回」扩为正表（另含竞速收尾、
   故障跳过、管理员取消/挪动、实例完成收尾）；`finish_instance`（管理员强制完成）经
   `cascade_terminate` 连带结算在办子实例。修前竞速落败臂、管理员取消/挪动 call 节点、
   强制完成父实例都留下 running 子实例与就绪的子待办（父终态⟹子终态不变量失守）。
   多实例提前收工（paused/suspended 子不动）与终止级联（整树）不改，避免双发终态事件。
4. **撤回并入**：原令牌已完结且节点上已有撤回重建的在办令牌时，并入该令牌（新增一席、
   名单同步），不另建令牌（`engine/withdraw_support.py`，下游闸门一并迁入）。
5. **加签分母**：手动名单建的令牌（撤回重建/管理员激活）席位＝其自身名单去重人数，
   不再按定义取人重算。
6. **撤回拒绝措辞**：暂停/挂起实例上撤回提示「实例已暂停或挂起，恢复后才可撤回」
   （修前一律「实例已结束」，与随后恢复即可撤的事实矛盾）。

回归：`tests/semantics/test_terminal_closeout.py`（7 例）+ `test_withdraw_rebuild.py`
（3 例），全部先红后绿；1712 全绿五道门全过；随机套件 10 种子 ×120 迭代全绿。

### 第三十四轮（2026-12-30，同步调用 + 流程响应契约——飞书 aPaaS 对拍第一项落地）

起因：对拍飞书 aPaaS「流程」手册后，用户裁定「同步调用 + 流程响应契约」要做（对「AI 生成应用」
调用体验提升最大：调一下拿结果，不必轮询/订阅再拼）。设计=sync-invocation-design.md。

1. **定义层**：~~顶层 `invocation`（auto/sync/async）~~【第四十四轮删除】+ `response`（mappings 字段→CEL、data_schema、
   默认 code/message）；结束节点 `outcome`/`response_code`/`response_message`。
2. **结果信封** `FlowResult{outcome, code, message, data}` 落 `wf_process_instance.result`（迁移 0010）；
   结束节点求值写入，`complete_instance` 对未写入的 completed（管理员强制完成）按流程级默认补算——
   **completed 实例恒有 result**；cancelled/terminated 为 NULL。`process_completed` 载荷带 result。
3. **同步调用不等待不开线程**：启动命令同步跑到静止，`start_process_result` 同一事务内读回
   `{instance_id, state, result}`；~~`async` 声明的同步请求在建实例之前拒绝~~【第四十四轮删除】。
4. **业务失败与引擎 failed 分开**：`outcome=failure` 只进信封，实例恒 completed（业务被拒不触发告警）。
5. **校验**：~~sync 声明含 user_task/wait 设计期 ERROR；子流程可同步性部署期核验（async/含阻塞节点 ERROR
   拦发布、未发布 WARNING）~~【第四十四轮随 invocation 删除】；响应映射走全位点单轨 CEL 检查（新位点 `response`，node()/prev_task 可用、
   task.* 不可用）；坏 data_schema ERROR。
6. **三面**：REST `sync:true`（200/202~~/422~~）+ `GET /v2/instances/{id}/result`；MCP `start_instance`
   增 `sync`、`query_instance` 增 `result`（工具数冻结 21 不变）；CLI `instance start --sync`/`instance result`；
   设计器~~「调用方式」~~【第四十四轮删】「响应契约」两节 + 结束节点响应分组（end 不再单例，调色板成功/失败两预设）。
7. 公开面 +4 符号（FlowResponse/FlowResult/InstanceResult/~~InvocationNotSupportedError~~【第四十四轮删】），API_VERSION 1.1→1.2。

~~发现未动：`CallActivitySpec.is_synchronous` 引擎零消费（设计器可勾、运行期恒等待）——与本批正交，记 backlog。~~
【第四十四轮批 1 已处置：删字段、换两个真被引擎消费的属性，旧键设计期 / 部署期显式拒绝。】
回归：`tests/semantics/test_flow_result.py`（9）+ `tests/test_rest_sync_invoke.py`（4）+
`tests/test_sync_invoke_projections.py`（5）；守卫同步（公开面快照/REST 路由快照/错误映射表/目录位点/Alembic 元数据）。

### 第三十五轮（2026-12-30，变量赋值节点 + 流程内出错处理——飞书 aPaaS 对拍第二、三件落地）

起因：对拍结论里「成本最低」「让非关键步骤失败不再卡死主流程」的两件，用户裁定一起做。
设计=assign-and-error-handling-design.md。

1. **变量赋值节点 `assign`（第九种内置 kind）**：进入即按 `mappings`（变量名 → CEL 值表达式）求值写入
   实例变量、随即完成。求值结果归一为原生 JSON 类型（celpy 的 IntType/MapType 等子类进变量字典是隐患：
   `IntType(1) == None` 直接 TypeError）；写入口＝节点输出边界；写方 `node_assign` 进变量血缘
   （`variable_write_source` 分段结算，与嵌套命令边界同一套）；replay_safe。
2. **出错处理 `on_error`**（service_task / call_activity）：fail（缺省不变）/ continue（出错段回滚后照常
   完结走普通出边）/ route（走出错连线 `trigger=error`，按 `error.code` 分流、命中即走、无条件兜底、
   无一命中＝未接住）。进入段在存档点内执行；回滚后**命令级缓冲复原**（事件/归因集合/变量改前快照/
   延迟故障单——存档点只管行，不管这些 Python 态）。处置出口不走 on_exit、不落故障单，落
   `node_error_handled` 事件 + 路由决策行（`mode=on_error`）。`NodeError(code, message)` 上公开面
   ；`SimulationFaultError`（模拟启动阶段撞上未处置故障，422）同批上公开面——API_VERSION 1.2→1.3，104 符号）。
3. **词汇**：`error.{code,message}` 仅出错连线条件位与 error_mappings 位；`assign` 新位点；prev_task/node()
   位点扩至赋值与出错处置三位。
4. **校验**（设计期）：`on_error.kind_unsupported` / `route_without_flow` / `continue_with_error_flow` /
   `mappings_without_handling`、`flow.error.is_default` / `only_exit` 全 ERROR，`flow.error.unconditional_first`
   WARNING、`assign.mappings_empty` WARNING；出错连线条件走全位点单轨检查（`error.condition.*`）。
5. **普通路由不见出错连线**：`ProcessDefinition.normal_outgoing`（统一路由装配 `route_outgoing` 与基类/分支 `get_outgoing`、
   anticipate、dry-run、故障跳过）；图遍历（basin/可达性）仍把它当边。
6. **模拟故障注入**：桩 `{"$error": {"code", "message"}}`（service_task＝动作出错；call_activity＝子流程
   启动失败不建子实例），与真实 handler 抛错同路——兜底分支「到底走不走」在试跑里可验；报告增
   `errors_handled`；注入到没声明 on_error 的节点 → `SimulationFaultError`（422）。
7. **顺带修既有缺陷**：映射右侧的 `true`/`false`/`null` 被三处既有映射位（流程响应、子流程输入/输出映射）
   当「裸标识符缺键」求成 None（响应契约写 `"flag": "true"` 返回 null）——收口为 `missing_bare`。
8. **设计器**：赋值节点（calculator 图标）、服务任务/子流程「出错处理」分组、连线「出错连线」开关
   （红色虚线、词汇位点切 error_condition、默认边互斥）、模拟报告「被接住的出错」。

范围变更记《本期建设边界》backlog 附录。回归：`tests/semantics/test_assign_node.py`（9）+
`tests/semantics/test_error_handling.py`（13）+ 套件走查 `test_assign.py`/`test_error_branch.py`；
命令级缓冲复原三处逐条红绿验证（关掉即红：事件泄漏/孤儿故障单/反向血缘行）。

### 第三十六轮（2026-12-30，CEL 数值提升——整数与小数直接混算）

起因：第三十五轮随批发现、用户裁定「开干」的那个坑——CEL 规范把 int 与 double 当两种类型、不自动
转换（`amount * 0.5` / `amount > 1.5` 运行期「no matching overload」＝技术故障；设计期不做类型推断，
发布能过、跑到才炸），cel-python 另有两处静默算错（`amount / 2.0` 按整数除法得 10、`amount % 0.5` 得 0）。
对写业务公式的人与按 Skill 生成流程的 AI 都是高频坑（折扣、比例、以小时计的时长）。

1. **做法**：cel-python 把每个运算符实现成可覆盖的具名函数（`base_functions`）——`expr/numeric_ops.py`
   给出「先提升、再调原生」的版本，并入唯一求值入口的函数表（宿主同名函数优先）。不动库内部；
   Python 调用、设计器试算、模拟试跑走同一入口。
2. **覆盖面**：算术五个 + 比较四个 + 相等两个（`21 == 21.0` 为真）+ `in`（数值 ∈ 全数值列表；列表含
   非数值元素时不接管，沿用原生语义）。
3. **两条「宁可报错，不悄悄算错」**：小数除以零一律报错（cel-python 原生给 inf；提升后同一个公式不能
   因为变量今天是整数还是小数，一个报错、一个算出无穷大）；小数取余报错（原生静默截断得 0）。
4. **零变化面有对照测试钉死**：`tests/expr/test_numeric_promotion.py` 把几十条不涉混算的公式与原生
   cel-python 逐条比对（结果或报错必须一致）——整数之间、小数之间、字符串/列表/时间/时长/逻辑/uint、
   原生就报错的写法；另含 cel-python 升级守卫（目标运算符全部在覆盖表内，改名即红灯）。
5. 公开面零变化（内部模块，不进 `procedo.api`）；文档：手册 05、Skill（示例改用 `amount * 0.8`）。
   与场景断言层既有的「number 类型整数值比较自动 unify」口径一致。

### 第三十七轮（2026-12-30，多实例子流程按数据展开——飞书 aPaaS 对拍第四项落地）

起因：对拍飞书「列表循环」确认的唯一真缺口——现有多实例子流程只按「人」展开（subjects），不能对
「订单行」「资产清单」这类数据逐条开子流程；这类需求此前只能在服务节点里写 for 循环，每条的处理
过程在流程图上看不见、也放不了人工任务或等待。用户裁定「这个还是值得做的」（方案与口径记
《本期建设边界》2026-12-30 增补二/五）。

1. **不新增节点**：`CallInstanceConfig` 加 `items: list[str]`（CEL 表达式，每个须返回数组、按书写
   顺序拼接），与 `subjects` 二选一（`call_mi.source_missing` / `call_mi.source_conflict` 设计期拦；
   原 `call_mi.subjects_empty` 退役）。展开/汇聚/聚合机制原样复用：`parent_index` 记序、collect 索引
   对齐、空数组＝节点立即完成。
2. **词汇**：输入映射位注入 `item`（当前这一条）与 `index`（序号，从 0 起，与 collect 下标一致）——
   只在这一个位置可用；两种展开来源的按子词互斥（按人注入 `subject`、按数据注入 `item`/`index`，
   交叉引用＝设计期 ERROR `expression.subject_without_mi` / `expression.item_without_items`）；
   `items` 表达式在父实例上下文求值（新位点 `mi_items`，同输入映射），引用不到按子注入词
   （`call_mi.items.item_unavailable`）。
3. **边界口径**（执行方定案）：并行展开；数据不去重；某条出错其余照跑（collect 该位 null 占位），
   整体成败交给 completion 公式（`child_failed > 0` 即提前收工）；条数上限复用
   `EngineConfig.max_participants`（拒绝而非截断）；求值错/非数组＝技术故障（挂起+故障单）。
4. **顺带修两个既有缺陷**：① 展开是「建一个、激活一个」——子流程不含人工节点时首个子实例同步跑完
   即唤醒父节点做汇聚判定，此时兄弟行还没建，父节点被判成「全员结算」、聚合只剩第一条（按人/
   按数据都有；改「先建全部行、再逐个激活」，两条回归测试红绿验证）；② Mermaid 导出遇多实例子流程
   节点直接 AttributeError（标注只认会签的 `mode`）。
5. **变量类型补 `object`**：JSON 对象（按数据展开时「当前这一条」的常见形态），设计器下拉/样例/
   默认值同步；`searchable` 仍仅 string/number/boolean。
6. 拆分：展开逻辑独立 `engine/subprocess_fanout.py`（汇聚仍在 subprocess_mi.py，两文件守 300 行）；
   子流程映射结果统一归一原生 JSON 类型（与赋值/出错处置/响应映射同口径）。
7. 公开面零变化；文档：设计稿 multi-instance-call-design.md、手册 03/05/07/08、Skill 新增「清单每条
   都要走一遍」节与示例（守卫测试实跑）、README。

回归：`tests/semantics/test_mi_items.py` + `tests/suite/test_mi_items.py`（覆盖矩阵
`subprocess.mi_items`）+ `test_multi_instance_call.py` 自动完成子流程回归 + Mermaid 回归。

### 第三十八轮（2026-12-30，节点行为契约与撤回语义重构——behavior-withdraw-redesign.md 落地）

用户逐题拍板 D1–D8 后实施：① 废下游进展闸门与串行禁撤，`replay_safe` deprecated；② 追加 `withdrawn` 行不改原票，一票一撤改查历史，`vote_criteria` 排除已撤票；③ `NodeBehavior` 增 `on_withdraw` / `plan_withdraw_rebuild`（含 `WithdrawRebuildPlan`），注册表 R5 告警；④ 保存点钩子隔离（同步截断事件缓冲、恢复归因与 before 快照），新增 `node_withdrawn`、`node_withdrawal_failed`（领域事件 46→48）；⑤ `wf_token.serial_roster`（Alembic `0011_token_serial_roster`）串行后缀新令牌重建，转办与加签同步席位快照，存量令牌惰性回填；⑥ 等待节点订阅 `superseded` 状态接入 publish 与 correlate 双防重路径；⑦ 撤回不再用于拦截，宿主业务授权不变；⑧ 手册 06/10/12、API.md、Skill 与 README 增补「撤回＝非直线路径、重跑、幂等与 outbox 补偿」警示。回归：`tests/semantics/test_withdraw_contract_v3.py` 新增 + 原 `test_withdraw_*`、对拍测试按新口径改写；Alembic compare_metadata 全绿。

### 第三十九轮（2026-12-30，并行会签完结后撤回继承计数基数——用户走查「2/3 阈值通过后撤一票」发现）

实测缺陷：3 人并行会签 + `approve_exit="task.approve_count >= 2"`，两人同意通过后其中一人撤回——单席重建令牌 `item_count=1`，绝对门槛永远不可达，办结即挂起+故障单；两人先后撤回并入同一令牌 `item_count=2` 反而能过，坏不坏取决于撤回人数。用户拍板方案 A（继承计数基数，否决复活原令牌/整组重投/禁止撤回三案）：① `WithdrawRebuildPlan.inherit_counts`（并行会签行为声明，引擎只读数据零 kind 分支）+ `wf_token.count_base_token_id`（Alembic `0012_token_count_base`）；② 仅原令牌经同意侧完结时继承 `item_count`/`disapprove_count`/`approve_count-1`，只重开撤回人一席，其余人的票不重办；③ 并入继承令牌时分母不增、同意数递减；④ 未完结令牌同令牌减票、否决侧完结单席重建两口径不变；⑤ 行数红线：`IncidentRow` 自 orm.py 迁入 orm_v2（尾部再导出，导入面与共享元数据不变）。回归：`tests/semantics/test_withdraw_inherit_counts.py` 7 例（阈值可达/并签分母/全票回归/未完结减票/否决侧不继承/判断面排除撤票）；五道门全绿。

追加两修（同日，随机风暴 seed=20261037 账本实证）：并签 `join_rebuilt_token` 的同意数递减前移到「本人已有在办待办即返回」早退之前（撤票与是否补建待办无关，早退跳递减会把已撤冻结票留在基数里＝幻影票）；继承令牌上的加签分母不再按「定义名单∪手动名单」重算（会把继承分母冲小、全票出口提前达成），改为原轮应办数＋全新席位（去重口径＝手动名单∪基数令牌全部已办人）。

### 第四十轮（2026-12-30，NodeBehavior 行为契约可执行化与撤回重建策略注册表——behavior.py 全量评审整改 S0–S5）

针对 `behavior.py` 及全部内置子类的设计与继承契约评审（根因：契约声明的上下文/不变量与行为实际依赖的内核能力之间有缺口且只靠文档约束），用户拍板完整六片方案（撤回重建选 B 策略注册表、行为无状态＋显式载体），在隔离 worktree 分支 `refactor/behavior-contract` 落地：

① **S0 契约可执行化**：恢复 `NodeBehavior.__doc__`（原 `owns_pending_tasks` 排在 docstring 前致 `__doc__ is None`），四标志集中并补 `: bool` 注解，docstring 成文「无状态实例 / 钩子原地写 `ctx.variables` 不改路由 / `try_complete` 幂等无副作用」三条款；新增 `WithdrawReason` StrEnum 替代撤回原因裸字符串。
② **S1 上下文与配对**：`NodeContext` 基类补齐 `session`/`instance`/`kernel`（只读非 Optional property）/`token`/`variables`（无 setter 只读引用）/`routing_extra`/`failure` 与五个受控原语声明；`RuntimeNodeContext.variables` 返回 `instance.variables` 原地持久化；`NodeBehavior.spec_cls` 在基类 `__init__` 与 `NodeRegistry.register` 双重校验配对，9 个内置行为声明 `spec_cls` 并清除全部 `assert isinstance` 与 `# type: ignore`；下游内部函数 `ctx` 参数统一放宽为 `NodeContext`。
③ **S2 路由装配收敛**：`engine/routing.py` 新增 `route_outgoing`/`outgoing_functions`/`node_evaluation_variables`，基类/分支 `get_outgoing`、incident_skip、error_handling、anticipate 同源装配。
④ **S3/S4 完成原语与角色单一**：完成序列唯一收口于 `kernel_flow.complete_token_and_route`（死循环守卫 → 行为 `on_exit`+声明式 `on_exit` → 令牌完结 → `NODE_EXITED` → 路由）；`kernel.py` 保持薄委托（<300 行红线），推进逻辑拆入新模块 `engine/kernel_flow.py`；出错处置改由 `_finish_and_route` 传 `outgoing=error_exit.flows`（`ErrorExit.routing_override`/`ErrorExitBehavior` 退役）；`WaitBehavior.resolution`/`get_outgoing` 覆写删除，会签自动通过改走 `ctx.complete_and_route(approval_exit="agree")` 并纳入死循环防线；`Kernel.route` 参数 `behavior_override` 改 `outgoing`/`extra_variables`（经 `ctx.routing_extra` 传递）。
⑤ **S5 撤回重建策略注册表**：`RebuildStrategy`（default/serial_suffix/resubmit/parallel_inherit）+ `WithdrawRebuildPlan{strategy, participants}` 纯数据计划；新模块 `engine/withdraw_strategies.py`（`WithdrawRebuildStrategy` Protocol、`RebuildRequest`/`RebuildResult`、四个内置策略、`WithdrawRebuildRegistry` 与 `create_withdraw_rebuild_registry`）接入 `EngineConfig.withdraw_strategies`；`task_rework._withdraw` 零策略名/旗标分支。公开面 `API_VERSION` 1.3→1.4（新增导出 `RebuildStrategy`/`WithdrawReason`/`WithdrawRebuildPlan`/`WithdrawRebuildStrategy`，公开符号 104→108）。

验收：默认 pytest **1998 passed**（基线 1985＋净增 13 例），mypy strict / ruff check / ruff format --check / lint-imports / 文件行数守卫五道门全绿，`-m randomized` 30 迭代及 `PROCEDO_RANDOM_ITER=80` 加深风暴全绿；新增契约测试 `tests/runtime/test_behavior_contract.py`、`tests/semantics/test_route_outgoing_convergence.py`、`test_completion_primitive.py`、`test_withdraw_strategies.py`（含第三方注册第 5 种策略端到端撤回跑通）。
### 第四十一轮（2026-12-31，全批次 Review 撤回 v3 缺陷修复与 S0–S5 合回——batch-review-2026-12-31 F-P1-01/F-P1-02/F-P2-09）

① F-P1-01（用户拍板选项 1）：撤回 v3 补「仅当前有效轮可撤」守卫 `assert_source_round_current`——驳回重报或条件循环使源节点出现更新 `token_no` 轮次令牌后，撤回第一轮旧 `agree` 票抛 `TaskNotAvailableError`，不再在单人节点叠出双活跃令牌、重复执行下游 `service_task`；同源撤回重建令牌并入仍允许。② F-P1-02：继承计数基数令牌的加签基名单改用 `seat_holder_criteria()`（审批类 `agree/reject/auto_pass` 且未撤回），剔除咨询人、已转出办理人与已撤票行；重复加签守卫前置到写令牌之前并覆盖在办审批与继承链有效表决人（同请求重复人也拒），新建审批任务集合与 `item_count` 新增席位严格同源（修前给已有冻结票的人克隆第二张票而不加分母）。③ F-P2-09：`message_service` docstring 同步 D7 跨轮 `message_id` 防重域（未消费缓冲 ∪ 未作废订阅，superseded 退出防重），剔除本机 aliyun 镜像 `uv.lock` churn。回归：`tests/semantics/test_withdraw_cross_round_guard.py` 3 例 + `test_withdraw_inherit_counts.py` 扩充。④ 合回说明：S0–S5 策略注册表合回 `main` 时，`assert_source_round_current` 守卫保留在 `task_rework._withdraw`（先于 `plan_withdraw_rebuild` 与任何写库执行），`WithdrawRebuildPlan` 维持 `{strategy, participants}` 纯数据形态；继承基数加签修复保留在 `task_countersign_add`（新席位去重后同步进 `manual_participants`、`item_count` 与 `serial_roster`）。


### 第四十二轮（2026-12-31，全批次 Review 表达式/流程响应与 on_error 文案修复——batch-review-2026-12-31 F-P1-03/F-P1-04/F-P2-07）

① **F-P1-03**：`flow_result.resolve_flow_result` 的 `mappings` 求值结果先经共享 `native_mapping_value`（`mapping_values.py` 导出，`_native` 保留为内部别名）递归归一为原生 JSON 类型再 `_jsonable` 落库与做 `response.data_schema` 校验——修复 `BoolType` 嵌在 list/map 内落库变 `1/0` 且触发 boolean schema 误拒（`assign`/`error_mappings`/子流程映射原已归一，流程响应补齐同一入口）。② **F-P1-04**：CEL 数值混算中**比较与 `in`** 对整数/double 混型改按精确数学值比较（Python 原生 `int`/`float` 比较，不先把整数转 `float`，NaN/±inf 按 IEEE 语义），修复 >2^53 整数（雪花 ID、int64 主键）与 double 比较误判；**算术运算保持返回 double** 并在 §4.3 数值提升段写明 >2^53 舍入边界。③ **F-P2-07（用户拍板选项 A）**：`on_error="route"` 运行行为保持 `first_match`「条件出错边按声明顺序先匹配（命中取第一条），全部未命中才走无条件兜底边（与无条件边声明位置无关）」不变；将 `flow.error.unconditional_first` WARNING（rule code 不变）、`flow.error.is_default` 消息、`SequenceFlow`/`definition`/`error_handling` docstring 以及手册 `03-definition.md`、设计稿正文表述同步修正（第三十五轮历史附录旧描述由本轮取代）。


### 第四十三轮（2026-12-31，全批次 Review 子实例激活终态守卫与 assignee 查询互认——batch-review-2026-12-31 F-P1-05/F-P2-06）

① **F-P1-05**：`subprocess_fanout._activate_child` 激活前刷新子实例行状态并跳过一切非 `running` 实例（MI `completion` 提前收工已把未激活兄弟子级联置 `cancelled`，不得再激活其 `start` 节点产生僵尸令牌/任务）；`kernel_flow.activate` 增加内核级防御守卫：实例已处 `TERMINAL_INSTANCE_STATES` 时抛 `TaskNotAvailableError`（业务异常非 `EngineExecutionError`，不触发故障单挂起副作用；正常路由 `_take_flow` 与管理端 `activate_node` 既有终态守卫保持不变）。② **F-P2-06**：非空 `assignee` 在 `list_tasks` / `task_history` / `paged_tasks` / 实例内 `tasks` 查询中统一经 `candidates.assignee_query_values` 展开为裸 id 与 `user:<id>` 互认集合（`person_key` 同源），修复候选人按 `person_key` 剥前缀认领后落库为 `user:u1` 而 `list_tasks(assignee="u1")` 漏查的问题；`assignee=""` 在 `list_tasks` 中保持精确匹配未认领空值语义不变。回归：`tests/semantics/test_mi_terminal_activation_guard.py`、`tests/semantics/test_assignee_prefix_query.py`。

### 第四十四轮（2027-01-01，同步 / 异步收口——三批落地，方案 `docs_research/同步异步实施方案-2026-12-31.md`）

① **批 0 · 删除调用方式声明**：定义顶层 `invocation`（auto/sync/async）与 `Invocation` 类型整体删除——它是定义侧的「承诺」开关，但同步请求的实际行为（启动命令跑到静止、跑不完如实返回 202）与它无关，唯一真实效果是对 `async` 定义拒绝同步请求；「等不等结果」是调用方的选择（公理 2），不该由定义拒绝。随之删除：`invocation.sync.*` 设计期校验与 `check_sync_subprocesses` 部署期核验、`BLOCKING_KINDS`/`blocking_nodes`、`InvocationNotSupportedError`（公开面 108→107，`API_VERSION` 2.0→**3.0**）、R5「调用方式破坏」规则（编号不复用、R6 不改名——规则名是判定输出）、`semantic_diff` 的 invocation 差异项、`start_process_result(sync=...)` 参数（删掉 invocation 后它不再改变任何行为）、设计器「调用方式」节（`InvocationResponseSection` → `ResponseContractSection`）。**保留**：REST `body.sync` / MCP `sync` 入参 / CLI `--sync`（决定走 `start_process` 还是 `start_process_result`）、`response` 契约与结果信封。写了 `invocation` 键的定义**装载即报错**（`ProcessDefinition` 是 `extra="forbid"`；回归 `tests/test_sync_invoke_projections.py::test_spec_rejects_retired_invocation_key`）。

② **批 1 · `call_activity` 两属性 + 锁过期校验**：`CallActivitySpec` 删 `is_synchronous`（引擎零消费的假开关，设计器可勾），换可复用子流程两属性模型的 `wait_for_completion`（缺省 `true`）与 `independent`（缺省 `false`）——默认值＝现行已实现行为，存量定义不写新字段即零变化。设计期新规则组 `validator_subprocess.check_call_activity`（全部 ERROR）：不等 + 绑树 `detached_bound`（唯一非法组合；不只是对齐行业模型——父令牌发起后立即完成，父实例很快走完，`instance_completed` 收尾 / 终止级联会把刚发起的子实例一并砍掉）、不等却写 `output_without_wait`、不等却配 `mi_completion_without_wait`、独立却配 `mi_completion_with_independent`（组合校验比通用模型更严）、旧键 `legacy_is_synchronous`（`true`/`false` 一律，检测看 `model_extra`；与 `node.field.unknown` WARNING 接受双报）；部署期旧键双保险显式 ERROR（`check_deploy_references` 的 `issue()` 缺省 WARNING，不能走它），`pre_deploy_issues` 对两层同一条去重。执行：`sub_process_finished` 在多实例委派**之前**按 `wait_for_completion` 短路；`independent` 落子实例行新列（迁移 `0013_instance_independent`：幂等加列——拍板原文「裸 `add_column`」实施时实测不可行，基线 0001 是 create_all **当前**元数据、新库建表已含本列，无守卫会撞 duplicate column，故保留 `_has_column` 守卫（与老数据无关的架构要求）；不加 `server_default`、不回填——SQLite / PG 对有行表拒绝无默认值的 NOT NULL 加列，按「开发早期、无老数据」前提接受，docstring 有记），两处建行落值（创建时定格），`cancel_child_instances` 与 `cascade_terminate` BFS 过滤独立子（不收集、不进 frontier），`_terminate_running_children` 跳过独立子（草稿直通试跑不跑校验的防御）。多实例 + 不等保留（发起即走的展开）。归属永不断链。`JobService._leased_by` 补租约过期校验：过期即拒、不自动续租（唯一真实口子是「过期且无人重领时原持有者仍可交差」；被他人重领本就由持有者匹配拦住），`lease_until` 为空按未过期，比较走 `config.now()`。回归：`tests/semantics/test_subprocess_sync_async.py`（44：校验 / 执行 / 归属 / 列定格 / 级联 12 路径 × 绑树·独立 / 重放）、`test_worker_jobs.py`（+2）、`test_alembic.py`（+2）。

③ **批 2 · `service_task` 当场重试 + 预置调用器（contrib 例子）**：`ServiceTaskSpec.retry: RetryPolicy{max_retries, backoff_seconds} | None`（缺省不重试＝零行为变化；pydantic `extra="forbid"` + `ge=0` 把关形状）。动作失败时在**同一命令内**原地重试：每次尝试包一层存档点并复原命令级缓冲——复原清单从 `error_handling._restore_command_state` 抽成 `engine/pipeline/command_mark.CommandMark`（与 on_error 处置同一份单源：事件缓冲 / 路由工作栈 / 处置出口表 / 归因集合 / 变量改前快照 / 延迟故障单 / 写方归因四元组），失败尝试的库内写入、事件、变量留痕全部回滚，耗尽走 `continue` 也不随命令提交；退避走真实 `time.sleep`（不推进 `config.now()`），逐次翻倍、单次上限 60 秒；全部失败才抛 `EngineExecutionError`（消息带「已当场重试 N 次」）交给既有 `on_error`。无存档点（理论不可达）不假装能重试。模拟试跑恒 stub 不经此路。**幂等键字段砍掉**（第二轮复核）：`ServiceTaskSpec` 不加 `idempotency_key`、catalog 不加位点、不收窄 `now`、不做 `validator_service_task`——去重责任在被调用方 / handler，引擎只保证「整笔重放 / 当场重试时变量已回滚 → 同一表达式求值结果相同」。**预置调用器** `procedo/contrib/callers.py`：`sql_execute` / `http_request` 是**实现例子、不是契约**（宿主拷改或自写；复用 `register_handler`，节点 `action` 按名引用）；**不做留痕**（不发事件、不建表、不写日志 → 不新增 `DomainEvent`，`API_VERSION` 保持 3.0）；写法提醒进 docstring 与 SKILL（凭据只从宿主传入的 Engine / Client 来、SQL `:name` 驱动绑定 + 允许任意 SQL、HTTP 不限制出网、宿主 Client 默认头优先于流程参数同名头——键统一小写合并，否则 httpx 会把两份都发出去）；参数里 `$name` 从实例变量取值，结果经 `write_to` 写回；新 extra `procedo[callers]`（httpx）。回归：`tests/semantics/test_service_task_retry.py`（11）、`tests/test_contrib_callers.py`（10）。
