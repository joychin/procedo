# AGENTS.md 里程碑历史（归档）

> 2026-12-31 从 `AGENTS.md` 原样抽出的「当前里程碑」批次日志（2026-10-07 → 2026-12-31，约 1700 行），
> 抽自提交 `73b3a38`（重写前的最后一版 `AGENTS.md`）。`AGENTS.md` 已重写为现行工程说明
> （构建与测试命令 / 包结构地图 / 硬约束 / 设计文档 / 当前快照 / 下一步与挂账），
> 逐批过程细节不再进 `AGENTS.md`——追溯「为什么这么改」时读本文件，发布级变更看 `CHANGELOG.md`，其余看 `git log`。
> 本文件是历史记录：只读，不改写既有条目。
>
> **阅读说明（2027-01-02 补）**：本文件已冻结在 2027-01-01 前后的归档快照，**不再续写新批次**。
> 里面写的测试数量、API 版本（如 108 符号、`API_VERSION="2.0"`/`"1.3"`）、`AGENTS.md` 行数、模块位置与功能状态
> 都只对当时的提交成立。要查今天的现行事实，请看根目录 `AGENTS.md`（只维护现行工程约定与快照）以及
> 按当前代码核对过的 `docs/manual/`、`docs/API.md`、`docs/integration.md`、`CHANGELOG.md`。

---

## 当前里程碑

M0–M6 全部完成（headless 内核完结）：153 个测试、mypy strict 零错误、CLI demo-full 通过最终 DoD。
单实例强化（M6 后）：写命令统一 `CommandContext.touch`（乐观锁全覆盖）、Job 调度 CAS
原子认领（多副本 tick 恰一次）、web 内置调度（`PROCEDO_JOBS`/`PROCEDO_JOB_INTERVAL`）+
`procedo tick` 独立 worker、时间戳统一 naive UTC（`procedo.clock`）；236 个测试。
产品 v1（进行中，2026-10-03 定稿，范围权威 `docs/product/engine-v1/`，12 个 md（00–11））：独立部署流程引擎——
REST+MCP 双开放、目录（组织/角色/用户/Agent 映射，M-A）与权限（凭证/scope/RBAC，M-A）两支柱、
三面同构（Console/REST+MCP/Skill+CLI）、运行时开放面与数据契约 business_object（M-B）、
任务页+CLI+docker（M-C）。原二期项（FastAPI 服务层、pyflow-mcp、组织适配器、消息推送、UI）
并入 v1 主线；M7 实例迁移与 AI 行为包顺延。
内核 v2（P0/P1 全部完成，2026-10-07，范围权威 `docs/product/kernel-v2/spec.md` v2.2）：
P0-1 CEL PoC（采用 cel-python，决策记录 p0-1-cel-poc.md；换绑 expr/cel.py 待 M 系 REST/MCP 前）｜
P0-2 SPI 定稿（OrgDirectory 四方法+contrib 词汇+import-linter 入门禁 `lint-imports`）｜
P0-3 CloudEvents 信封+outbox 消费器（IdempotentSink 按 id 幂等）｜P0-4 major/revision 版本判定
（deploy 即 publish、R1-R4 破坏性规则、幂等去重、VersionVerdict、设计器草稿独立 wf_designer_draft）｜
P0-5 启动幂等三策略（reject/return_existing/allow_duplicate，唯一索引兜底）｜P0-6 input 契约三边界｜
P0-7 all 汇聚可达性放行（engine/join_gate.py）｜P1：消息服务/Job 租约 worker 面/pause-resume-terminate/
错误二分（resolve 五动作）/wf_variable_index/定义生命周期（retire-purge-drift）/身份快照 actor_context/
deadline 列表+实例级时限+escalate/anticipate 只读预判。DoD 全链路（单 SQLite 文件零配置）已验证；
下一程：REST /v2 搜索面（§12）与 MCP 18 工具（§13，M7）、Alembic 基线迁移（§14 尾注）。
代码 REVIEW 修复批（2026-10-07 第二批提交）：dead_letter 统一/消息防重收窄 message_id/暂停全动作
拦截/驳回契约/时限终态事件/文件拆分（repository·runtime·incident·anticipate·orm_v2，engine 主文件回归
≤300 行）。残留超标（既有债务，非本轮引入）：kernel.py 534、task_actions.py 470、task_service.py 364、
validator.py 368——拆解随 M 系 REST/MCP 前的重构刀处理。

当前快照（2026-10-08）：**625 个测试全绿**；web API（`procedo/contrib/web` 插件位）与设计器前端（`designer/`）已可用；
黑盒验收套件 `tests/suite`（含驳回/异常走查 demo）落地。
**变量读写接口批（2026-10-08，spec §10/§11/§12/§13/§14 + variable-io-api.md，REST 随 /v2 批、MCP 随 M7 仅登记）**：
RuntimeService 变量面（update_variables 三门槛：白名单=声明∪input schema∪既有键、保留键拒、类型对位、
≤256KB、终态拒；variables_of 只读；variable_history 血缘）；wf_variable_history 全写方留痕表
（命令尾 diff，before 快照挂 touch 与 record_event 双咽喉点，值相等跳过）；variables_updated 事件仅外部
写入发射（§10 条款改「引擎内部写不发」）；CLI instance 子命令组（vars/vars-set/var-history）；
VariableStore 死端口零兼容删除（§9 四端口）。
**重构刀清账（2026-10-08）**：kernel.py 534→281（token_records/task_records Mixin）、task_actions.py 470→213
（task_admin/task_cc/task_rework）、task_service.py 364→199（tasks/reject_flow + contract.input_schema_of）、
validator.py 368→113（validator_rules/validator_conditions）——全仓单文件 ≤300 行达成。
**CEL 换绑批（2026-10-08，P0-1 决策落地）**：`expr/cel.py`（cel-python，四护栏：2KB/链项≤256/变量≤1MB/
异常归一 FormulaError）+ `collect_references` 静态薄层原料；`ExpressionFunctions` 端口接线
（FunctionSignature 签名注册、EngineConfig 字段、routing 透传、initiator 保留标识符注入）；
validator 设计时静态检查（未声明变量 ERROR/未注册函数有注册表 ERROR 无注册表 WARNING）；
`contrib.cel_vocabulary` 三取人词汇；asteval 依赖退役、`expr/formula.py` 删除；
路由期 CEL 求值错按错误二分包 EngineExecutionError（挂起+故障单），groups 支直抛语义不变。
公式语法＝CEL（`&&/||/true/false/null/in [..]/.size()`），上限 2048 单源 definitions/flow.py。
**条件单轨化（2026-10-08，spec §4.1 v2.3）**：结构化条件组 groups 退役，`SequenceFlow.condition`
直存 CEL 公式字符串（FlowCondition/ConditionItem/ConditionOperator 三类已删）；**条件求值错误语义统一为技术
故障**（FormulaError→EngineExecutionError→挂起+故障单，groups 支直抛回滚语义退役）；设计器
EdgeForm 单轨公式编辑。范围变更已记《本期建设边界》backlog 附录。
**CEL 位点统一批（2026-10-08，spec §4.2，零兼容）**：全表达式位单语法——取人（assignee/
assignees 每项一表达式）、传阅（recipients）、超时改派（reassign_to fire 时求值 + `task.*`
快照注入，spec C.4）、子流程映射值（输入父上下文/输出子上下文）全部换绑
`expr.cel.evaluate_formula_value`（值变体，BoolType 收敛原生 bool；中文变量名不毒化求值）；
上下文构造统一 `expr/context.py`（expression_context + expression_functions_of，叶子模块防环）。
**删除**：条件 loader shim（零兼容，存量已迁移）、取人迷你语法（participants/functions.py）、
简化解析（participants/simple.py）、`EngineConfig.participant_functions` 双注册面
（contrib.org_vocabulary 退役，cel_vocabulary 成唯一注册面）、originator 魔法词（→initiator）。
**语义配套**：求值错=技术故障全位点一致；查无传播（null/空贡献空，spec §5.5）；谓词误用取人位
发布期拦（cel.root_call 根调用 returns 对位）；validator 静态检查扩至全位点（iter_expression_positions，
连线位 condition.* / 节点位 expression.* 规则名；task.* 仅改派位可用；输出映射跳过父侧未声明变量检查）；
加签重排存具体人（resolver.resolve_subjects 共用件）。范围变更已记《本期建设边界》backlog。
**会签出口统一（2026-10-08 补刀，spec §4.1 收敛「一种写法」）**：approve_exit/disapprove_exit
专用语法（all/any/>=N/>=N%）退役→CEL 布尔公式（task.* 注入三计数快照，整数乘法精确等价
百分比 ceil 语义；缺省＝该侧全票）；countersign.py 重写为 exit_reached（side 参数承载缺省），
behaviors/anticipate/reject_flow 三点接线；validator 增 exit 位（task.* 在 reassign 与 exit
位可用）；behaviors 拆出 tasks/deadlines.py 守行数红线。解锁复合条件出口与业务变量法定人数。
**表达式数据面 F0+F1（2026-10-08，设计=docs/product/kernel-v2/expression-dataface.md，已批）**：
判断面=精选事实目录（与 variable-io 读写面互补）。F0：`expr/catalog.py` 词汇目录
（initiator/now/task 条目：类型/中文标签/可用位点/备注）成为保留词与位点白名单的权威，
validator_conditions 硬编码 frozenset 退役（RESERVED_POSITIONS 表驱动，规则名不变）；
FunctionSignature 补 `label`（函数目录下发原料）+ contrib.cel_vocabulary 三函数标注。
F1：`now` 求值时刻全位点注入（expr/context.py 唯一装配点，统一时钟 naive UTC，
一次装配钉一时刻——routing/resolver 组内多公式同刻；dry-run 模拟面与 web 公式试算面
同步注入）。575 测试全绿。
**表达式数据面 F2（2026-10-08 同日，核心批）**：`tasks/facts.py` 节点事实现查聚合
（wf_task_history+wf_token；used_time 取 cost_seconds 派生 timedelta）。`prev_task`
上一站（=最近一条已完成任务，条件+取人位；查无不注入，`references_identifier`
静态预检——条件跳过/取人贡献空，温和不出故障单）；`node("code")` 引擎注入函数
（runs=已结束轮数/skipped/最近轮五字段/最近轮票数；查无=固定形状：人物 null
计数 0，返回值过 json_to_cel 才可字段选择）；接线七点（routing/behavior/branch/
incident/anticipate/cc/rework，resolver._evaluate_expressions 为取人咽喉）；validator
泛化 `*.{name}_unavailable` 位点规则 + 引擎函数目录对照（arity/位点，无注册表不误报）；
改派位 task.* 补 created_at/deadline_at。设计文档 B2 口径修正（重报后查驳回须用
node()，prev_task 因果链语义由 D 组承担）；C5 exit assignees 记开放问题。
**表达式数据面 F3（2026-10-08 同日，路由审计=合并 P2 遗留「路由决策无记录」）**：
`wf_route_decision` 表（orm_v2）一行一次路由——edges 逐条件边 {flow,formula,result
∈true/false/no_fact}、selected 激活连线、snapshot={now,prev_task,node 取值}（datetime
→ISO/timedelta→秒）；`engine/route_audit.py` RoutingAudit 收集器（routing 旁路填充，
attach_node 的 node_calls 回填 node() 读值）；三真实入口持久化（behavior/branch/
incident skip 同事务），无条件路由也落行；anticipate/dry-run 只读预演不审计；求值
失败不落行（故障单已含公式与错误）。查询面 HistoryService.route_decisions。
594 测试全绿。剩余 F4 设计器目录下发/F5 spec 收口。

**能力补足 P0 批（2026-10-08，依据 docs_research 能力基准调研的差距清单）**：
① `test(edge)` 用户动作并发竞态套件（8 例：complete×2 单引擎/双副本、complete vs
reject 真线程+双确定性交错、submit vs timer fire、pause vs 推进、多 worker 抢批+
易主 JobStateError；tests/edge/conftest.py 收敛文件库引擎工厂——同名即同库）。
② `contrib/numeric.py` numeric_vocabulary 六散件（split/abs/max/min/sort/sum，
签名+中文 label；max/min 空列表 null、sum 空列表 0、类型错→ProcedoError 技术故障；
注册全局 min 与 celpy [.].min() 共存；contrib/_registry.py 抽共享 FixedFunctions）；
`expr/cel.py` CEL_BUILTIN_FUNCTIONS 修正 startsWith/endsWith 真名+补
contains/bool/list/null_type（此前全局调用误报未注册 ERROR）。
③ `definitions/graph.py` 图遍历共享件（upstream_basin 自 join_gate 下沉 +
forward_reachable/can_reach_end）+ `validator_graph.py` 图级 lint 两规则（全 WARNING
不拦发布）：graph.subgraph.no_exit 封闭子图、join.arm.unreachable all 汇聚死臂；
判据与运行时放行门同源（join_gate 改 import 复用，语义零变化），条件未命中臂
不告警（不复活已移除的 advance.all_conditional_arm）。④ docs/integration.md 新增
「并发模型」声明节（一句话串行化模型 + 竞态测试矩阵证据索引）。624 测试全绿。

**卫生批+文档收口（2026-10-08，能力补足盘点后续；表达式数据面 F5 顺带完成）**：
① designer EdgeForm datalist 死代码块删除（datalist 挂不了 textarea 且无消费）。
② 三个贴线/超标文件拆分守 300 行红线（Mixin 组合、入口类不变）：history_service
329→283（archive_instance→history_archive.py）、validator_conditions 309→168
（check_variable_references→validator_references.py 规则组三）、scheduler 305→155
（策略执行四方法→jobs/strategies.py）；`tests/suite/test_file_size_contract.py`
行数守卫测试（procedo/*.py ≤300 行，超标即红）。
③ 过期注释清理：loader shim/asteval/变量端口表述（flow.py/conditions.py/
expr/__init__/spi/__init__/cel_poc.py）+ 包地图 expr/spi 两行对齐现役结构。
④ **F5 spec 收口**：spec §2.2 condition 字段表 FlowCondition→str(CEL)、§2.5 会签
出口字段去掉退役专用语法、§4.3 补判断面事实目录（now/prev_task/node()，
instance.* 标未实现后续项）、§11 状态列对齐 P1 实况+签名对齐（offset 分页）、
C.4 补 now/prev_task/node() 三行（形状对齐 tasks/facts.py）；expression-dataface.md
状态行标 F5 完成。
⑤ 文档现状收口：docs/API.md（save_definition/publish→deploy/update_draft 死方法名
修正+补 MessageService/JobService worker 面/pause 族/retire 族/route_decisions/
anticipate/幂等三策略）；README.md 里程碑刷新+去 headless 矛盾；llms.txt 补
docs/product/ 权威索引；integration.md 补 v2 六表+目录表+CLI 清单+resolve 五动作
+history_level audit 口径+对接面实况；designer/README API 表补 4 条+目录补 6 文件。
⑥ MCP 工具数统一为 **18**（kernel-v2 spec §13 权威；AGENTS.md 17→18；engine-v1
01 §6/00/04 加注——8 个为 M-B 首发子集，纪律不变）。625 测试全绿。

**内核收口批（2026-10-09，六提交 99b8131→6845068；用户裁定 REST/MCP=插件层后置、
先完成内核本体，范围变更由用户记《本期建设边界》backlog）**：
① SPI 死端口收口——Notifier/ResourceProvider 零消费删除（notify 实际直接
record_event 落 outbox，事件即通知面；EngineConfig.notifier 死字段一并摘除），
spec §9/engine-v1 两处/kernel-v2-plan 表述同步。
② instance.* 判断面词汇——id/started_at/business_key 全位点注入（catalog 入册/
expression_context 增参/九点接线：routing·resolver·cc·rework·子流程映射·超时
改派·会签出口；route_audit 快照钉取值；dry-run 与 web 试算面注入占位形状；
business_key 入册为本批新增决策——招标单号场景）；spec §4.3/C.4 摘「后续项」标注。
③ CLI deploy 命令（VersionVerdict 报告：major/revision/破坏性清单/幂等去重提示）
+ CLI app 级包装层测试（tests/test_cli_app.py 七例，补测试盲区）。
④ start_on_message 消息启动（spec §7.1 新节；设计提交 0e19605 **待用户复核**五点
拍板：不回溯缓冲/correlation=载荷求值键==发布键防串单/start_user 缺省合成
message:{name}/启动消费定格 matched 订阅行进 message_id 防重并集/声明表达式
求值错=publish 技术故障）——StartMessageDecl 定义字段 + engine/message_start.py
第三优先级匹配分支（在途节点订阅优先→启动匹配→缓冲；启动订阅=定义派生零新表）
+ validator 规则（node() 在消息上下文即 ERROR）+ 九例。
⑤ M-A 收口半边——org_delegation 委托表（[since,until] 窗口、单跳不递归、撤销
留痕；resolver 委托替换真正生效）+ admins=users_with_role("admin")（to_admins
兜底同源）+ 目录读缓存（ReadDirectoryMixin 进程内缓存，写操作全清）+
org_directory_audit 写审计（全部写方法带 keyword-only acted_by，缺省 system）；
store 拆 queries/delegation/audit 守 300 行；SPI 四方法定稿不动（丰富面
OrgDirectoryLike 本就承载 users_with_role/delegation_of/admins/agent_owner）。
⑥ Alembic 基线（migrations/0001_baseline=共享元数据 create_all 同源同构；
PROCEDO_DB 解析；既有 create_all 库 stamp head 对齐；create_all 与 upgrade head
并存不冲突）。**663 测试全绿**。开放面（REST /v2、MCP 18、F4 设计器目录下发）
按插件层排期，待用户启动；挂账开放问题（三契约合一/事件脱敏归属/used_time
剔除/变量历史清理/C5 出口 assignees）不阻塞主线。

**等待节点批（2026-10-09，spec §7.2 实施；设计=wait-node.md v3 六拍板点收口；行业依据=docs_research 六引擎调研）**：
内置第八种 kind=wait——三模式合一（等消息/等时长/竞速，Conductor WAIT 先例）：message（correlation_key
进入求值快照）+output_mappings（裸投影缺键 None/缺省全量合并，input 契约把关）+timeout{after_minutes}；
完成三路统一 finish_wait（matched/elapsed/signal），结果词汇 wait.* 仅出边条件不落变量（route_audit 钉快照）；
命中推进经 NodeBehavior.advances_on_message 标志中介（宿主纯订阅仅关联）；到时=timer_fired 兑现+订阅置
elapsed 留痕；on_cancel 钩子全仓首接线（cancel_token→关订阅删 Job，竞速收尾/终止统一覆盖）；暂停=全动作
拦截（命中落缓冲、恢复 retro_poll 补消费）；配套面 correlate_message（同步签收凭证/幂等回放/不缓冲）+
waiting 反查+CLI message waiting；零新表零列。周期触发明确不做（调度域）。拆分：wait_node.py/tasks/wait.py/
message_flow.py+message_query.py 守 300 行红线。多事件竞速=并行+any 汇聚图组合（无事件网关节点）。
测试 21 例（semantics/test_wait_node.py）；suite 占位批时钟闭包修复后转绿。

**公开面+插件位结构批（2026-10-09，结构评审落地三件套：立公开面/插件位/反向纪律）**：
① `procedo/api.py` 唯一公开门面（66 符号冻结：引擎四服务+消息/Job worker 面/定义
DSL/校验/试算/CEL 值求值/词汇目录/SPI 端口/错误体系/返回模型/OrgDirectoryLike）；
快照契约 `tests/test_api_surface.py` 守卫（增删=显式动作）；内核重排（spec §15）
只准动内部件，公开面路径与符号名冻结——宿主与 AI 的稳定记忆锚点。
② web 迁入插件位 `procedo/contrib/web`（contrib 升格=官方插件包：词汇插件+web
传输面，rest/mcp 进驻后同列）；uvicorn 入口/全部文档引用同步；启动命令
`uvicorn procedo.contrib.web.app:app`。
③ 反向纪律双保险：import-linter 新契约「内核不得 import 投影/插件宿主面（cli、
contrib.web）」+ 静态纪律测试 `tests/test_projection_surface.py`「投影/插件对内核
的直接 import 只准经 procedo.api」（forbidden 契约按传递闭包判定、api re-export
出边必然穿透，正向规则只能静态扫描）；cli/web/examples/contrib 全量换绑 api
（含 cli demo 与 web 试算两处函数内隐藏深路径）；契约一 source 补漏 directory。
目录残留债不动：engine 巨包拆分/tasks 改名/validator 子包化/orm_v2 收口——
随 Alembic 后重排刀（spec §15）一批处理。

**测试方案落地批 A·地基（2026-10-09，依据 docs_research/procedo测试方案-2026-10.md；
与对标批并行，工作区分离）**：
① pytest marker 体系（slow/quarantined/randomized/needs_http 注册 + --strict-markers，
addopts 默认排除后三者——重档测试显式开门，防红灯失去含义）。
② 覆盖审计第四重「引擎→矩阵」反向（test_node_features_cover_engine_kinds：
registry.kinds() 每个 kind 必须有 node.<kind> 条目；test_builtin_kinds_registered
改 KIND_* 常量集合相等——新增 kind 不入册即红灯）。
③ pilot 走查层并入矩阵：审计扫描扩至 suite+pilot 两目录，30 个 pilot 测试补
@covers（新增 subprocess.{input,output}_mapping/child_reject/child_recover、
fault.admin_move_token、version.instance_snapshot 六条目），
pilot 三处白名单外 import 合规化（ProcessInstanceRow→runtime.variables_of）。
④ 悬空检查 helper `tests/suite/invariants.py::assert_no_dangling`（显式调用不
autouse，exclude 豁免有意留运行态的实例），接入场景随机两测试。
⑤ 覆盖率口径改「照明指标，不作提交门禁」+ 回归测试带来源纪律入提交规范。
矩阵自此覆盖 tests/suite 与 tests/pilot 全部走查（678 测试全绿）。

**行业对标两轮+第一批落地（2026-10-09，spec v2.3 第八轮）**：
① 对标三篇入 docs/product/kernel-v2/：对标明细两篇（A/B/C 三档速览与 A1–A11 逐项详设，行业列
✅⚠❌；已移出仓库、仅本地留档）+ delta-industry-benchmark.md
（Camunda 7.23/8、Flowable 7、Temporal、SpiffWorkflow、Conductor 源码级对拍）。
**行业对拍撤销 A7 前视跳过**（全行业零实现+语义不可判定+失效=审批链空洞，列 spec 非目标）、
**推翻 A5 双日历**（全行业历史耗时一律墙钟、零引擎按人算）、修正 A1（state×task_type 动作表
而非节点级配置）/A8（advisory 子任务而非 assignee 轮转）/A11（默认 WARNING+strict 可选+补 L3
同单元引用层）；A9 契约按 Zeebe 定稿、A10 拆令牌模拟/打桩两层。**四语义拍板落 spec §5.1**：
加签各占一票（不占票走 assist/consult）/转办票随人走/驳回复活圈定最近一轮（与主流"重入重解析"
的刻意差异同步声明）/撤回取消范围随 A2 闸门。范围变更记《本期建设边界》backlog。
② 第一批实施（A3+A4+A6 护栏+竞态窗修复）：驳回复活按 token_no 最大已完结令牌圈定（多轮驳回
名单不膨胀）；协办随主任务 complete/reject 同事务收口（outcome=assist_cancel+事件）+ assist/
加签 root_task_id 断链修复（此前仅 transfer 写入）；EngineConfig.max_participants=1000 护栏
（解析位=ParticipantLimitError 挂起+故障单、加签位=请求拒绝整笔回滚，绝不截断）；**双 outcome
竞态窗修复**（tests/edge submit vs timer 实证的双 agree：pysqlite SELECT 自动提交语义下「读任务
→读实例」间隙对手提交会绕过版本守卫——新增 _claim_task_action 咽喉：touch+flush 立即以版本
守卫抢占实例行，再 expire 重读任务行复验，ObjectDeletedError 归一 TaskNotAvailableError；接线
_assert_operable/_complete/_reject 三点）。678 测试全绿。第二批（A2 撤回守卫+A1 动作表+A5 端口
收口）待启动。

**对标第二批落地（2026-10-09，spec v2.3 第九轮；与等待节点 WIP 并行会话同工作区，文件互不重叠）**：
① A2 撤回下游闸门：`downstream_basin`（graph.py，upstream_basin 对偶）界定本节点正向可达
下游；人工进展＝非取消已办 ∪ 工作节点（user_task/call_activity）已完结令牌——穿透节点
（branch/cc_task）即时完结不拦（对齐行业穿透节点不拦口径；**实现即踩坑**：
首版把 branch 的即时完结当进展，pilot leave 撤回被误拦，修正后判据只认工作节点）。下游有
进展→拒绝并提示改用驳回（错误带进展明细）；闸门生效后"取消全部未完令牌"与"只取消下游"
等价（拍板④自然覆盖）。withdraw 归类实例修改类动作（授权归宿主）。
② A1 动作表+available_actions：`tasks/actions.py` 按 (state×task_type×认领态) 声明动作可用性
（操作×状态声明表形态，非节点级配置）；TaskInfo.available_actions 服务端算完下发（主流引擎均无
此面——AI/前端拿到任务即知能做什么）；入口守卫接线 _assert_operable(action=...)/_complete/
_reject；分组 work/dispatch（Camunda 8 动词切分）。
③ A5 WorkCalendar 端口删除（死端口收口第三例）：spi/api/快照测试三处同步；spec §5.1 定稿
after_minutes 恒自然分钟、§9 端口清单 3→2、§3.1/附录 C 残留引用清理；将来要工作日超时按
Flowable 形态重立（节点级具名日历+注册表+发布期校验）。
测试：tests/semantics/test_delta_batch2.py 9 例。699 passed（剔除并行 WIP 的 2 例 stale
registry/world_catalog 与其 3 个未完成测试文件——builtin 已注册 wait kind 而常量清单未更新，
属该会话待办，与本批无关）。五道门（范围内）全绿。

**测试方案落地批 B·构造矩阵（2026-10-09，批次 A 同日续）**：
① 子流程构造族（suite_call_matrix/child/grand 八维度）+ 引擎修复：sub_process_finished
原只挡 running，paused/suspended 子被当已结算——改终态集合判定（当前唤醒机制下原缺陷
不可达，防御性对齐 docstring）。
② 分流构造族（suite_branch_matrix 七情形+混合票）+ `sequence_audit.py` 留痕序列断言
帮手（route 逐边 result/variable 血缘/event 序列；形状实测钉死：edges 只含条件边、
默认边不进 edges、无条件边落空行）。
③ 会签×驳回×时限耦合世界（suite_countersign_knot 六走查）+ 引擎修复：转办/改派
克隆任务行后未触发 timer Job 丢失（被移交人无限时窗）——carry_deadline_jobs 档位
跟随等待实体重绑（run_at 不变，原 Job done+carried_to）；改派走查改钉新语义
（若产品要「改派重置时限」回退 f917669 即可）。
④ 运行形态参数化（tests/edge/test_shapes.py 四形态：内存/文件/跨副本触发/双 tick CAS）。
⑤ wait kind 入册（node.wait + suite_wait_duration + xfail 占位，行为接线后摘除）；
test_builtin_kinds_registered 显式补 KIND_WAIT。
发现挂账：route_audit snapshot.now 取 utc_now 而非 EngineConfig.now（FakeClock 下
审计时刻与任务时刻不一致，待修）；父 terminate 不级联子实例（孤儿运行，开放问题
已在 test_construct_subprocess 钉住）。

**测试方案落地批 C·随机结构（2026-10-09，方案三批完结）**：
`tests/suite/random_gen.py` 随机流程结构生成器（Zeebe RandomProcessGenerator 的
procedo 版）：有界随机（序列≤5 块/2 条件臂+默认边），两段式「先决策结构再发射」；
执行计划=(结构,n) 纯函数，驳回注入=换 reject+补 start 重报+全量重放（只落单人
多任务）；生成闸 assert_valid（非法=生成器 bug）。`test_random_structure.py`
（randomized marker 默认排除，PROCEDO_RANDOM_ITER 默认 30）：跨结构不变量
（无悬空/历史无重复/条件路由行必有择道/子实例一致/映射回传）+失败三段日志
（种子+定义 JSON+计划卡点，generate(seed) 即复现）。DoD 实验：临时改坏
join_gate → seed=20261014 抓到活跃令牌未收口并可复现，还原复绿；100 迭代全绿。
至此三批 12 提交全部落地：构造层穷尽（矩阵双向锁定）+组合层随机（结构+执行
双随机可复现）+过程层可审计（三留痕表序列断言）+多形态覆盖（四形态参数化）。

**对标第三批 A8 落地+A10/A11 设计稿（2026-10-09，spec v2.3 第十轮；A11/A10 主落点被并行
「等待节点」WIP 占用——validator*/behaviors.py，先出设计稿待其落地后动工）**：
① A8 consult 咨询实装（engine/task_consult.py，Mixin 模式同 task_cc）：「先收集意见、原办理人
最后拍板」两轮形态＝派生 task_type=consult 意见任务（独立工作项，不建 deadline/不进会签计数
——**意见不占票**，outcome=agree/reject 由 type 区分）；**主任务软挂起**＝同链（root 链，转办
保持）存在未完 consult → 主任务全动作被拦（守卫内联 _claim_task_action 咽喉，覆盖
complete/reject/transfer/assist/加签；**MRO 教训**：Mixin 桩模式要求提供方先于消费方桩，
TaskConsultMixin 在后其守卫被桩遮蔽——守卫改内联自含查询，不跨 Mixin 派发）；意见全交回自动
解禁+task_consult_finished 事件；主任务 deadline 时钟照走。动作表：已认领+consult、
consult 任务→complete_consult。行业修正落地：不抄 C7 delegation assignee 轮转。
② A10 设计稿 simulation-dryrun-design.md（拆令牌模拟/打桩真执行两层；service_task 必须 stub；
模拟实例一等公民=行业空白；报告复用 route_audit+stub 清单）。A11 设计稿
deploy-validation-design.md（四层分级：L3 同发布单元引用+handler 注册=ERROR 新增、L4 目录
实体存在性=默认 WARNING+strict 可选；subject_exists 能力参数沿用 org_configured 先例；
validator 端口做成部署期扩展点）。测试 test_delta_batch3.py 5 例。

**对标第三批 A11 落地（2026-10-09，spec v2.3 第十一轮；等待节点批已释放 validator 落点）**：
部署期引用校验 L3+L4（definitions/validator_deploy.py——与纯设计时 validator*.py 分居，
这两层要查库/查注册表/查目录，只由 deploy 事务内调用）：① L3 call_activity 引入 `binding`
字段（latest 缺省=运行期解析最新版、目标未发布仅 WARNING，先子后父合法；deployment=部署时
必须已发布 ERROR，Zeebe bindingType 同义；自引用合法跳过）；service_task handler 未注册=
WARNING（**实施修订**：先 deploy 后 register 是既有合法模式，strict 升 ERROR）。② L4 取人位
CEL 字面量经 subject_exists 钩子（duck-typing 探测 org 丰富面，不动 SPI 四方法）：False=
WARNING、strict ERROR、None=零噪音跳过。③ EngineConfig.strict_deploy_validation=False 缺省
——L3/L4 默认 WARNING 留痕（可见优于静默），True 升 ERROR 拦发布；string_literals（lark
STRING_LIT）宿于 validator_deploy.py（cel.py 行数红线）。字面量提取踩坑入档：builder 产的
节点是 FlowNode extra 袋（未传字段不在袋），一切取人位访问须 getattr（同 iter_expression_
positions 惯例）。A10 设计稿就绪待下一批（落点已释放）。测试 9 例；范围内 738 全绿。

**对标第三批 A10 落地（2026-10-09，spec v2.3 第十二轮——模拟试跑收口，第三批完结）**：
模拟实例（simulated）第二层实装：① start_process(simulated=)/RuntimeService.simulate()→
SimulationReport（终态+令牌时间线+stub 清单+卡点+路由轨迹）；实例行 simulated 列（Alembic
0002）。② 行为分支五点——**kind 知识住行为**：NodeBehavior.performs_external_work 类属性
声明外部副作用（kind 守卫测试曾拦下 simulation.py 的 kind 分支，改为行为契约）；user_task
进入即完成（approval_exit=simulated，不走 auto_pass 票数）、service_task 恒 stub（绝不执行
handler）、cc 不建传阅、call 递归传播、wait 冻结为卡点（不订阅不建 Job）。③ 隔离（行业
空白一等公民化）：CommandContext.suppress_events——事件不投 outbox（试跑不惊动订阅方；
route_decision 行不受影响=报告数据源）；不建任何 Job；history.instances() 默认排除模拟。
④ 报告 F2 现查模式（不预存）；执行错直抛试跑调用方（模拟失败=定义会挂）。真实路径零影响
（回归断言）。测试 6 例；范围内 744 全绿。**第三批（A8/A10/A11）就此完结**；剩第四批 A9
多实例子流程（大件）。

**对标第四批 A9 落地（2026-10-09，spec v2.3 第十三轮——多实例子流程，对标系列完结）**：
Zeebe inputCollection/outputCollection 契约（multi-instance-call-design.md）：① CallActivitySpec
.multi_instance（definitions/call_instance.py 拆分守行数）——subjects 取人表达式每人一子实例
（parent_index 列记迭代序，迁移 0003 幂等化：基线 create_all 新库已含列则跳过，batch 多列
追加的伪循环依赖实证后改 op.add_column+存在性守卫）；输入映射按子求值注入 `subject`
（catalog@mapping_input）。② completion 公式（child_total/completed/failed 三计数，
catalog@completion 新位点+iter_expression_positions 接入）只做提前收工——命中终止剩余
running 子（撤令牌待办对齐 terminate）；child_failed 表达「一子失败即阻断/忽略失败」；
不做失败机制（C7 教训）。③ collect=index 对齐聚合（失败位 null 占位、完成序无关）；
merge 仅单子（validator 拦 MI+merge=last-wins C7 痛点）。④ subprocess_mi.py 拆分；
builder extra 袋 dict 归一 _mi_config。测试 11 例；范围内 766 全绿。**对标四批全部完结**。

**收口批：时钟统一+终止级联（2026-10-09，spec v2.3 第十五轮；提交 541369c/de8bb03）**：
① 时钟统一——盘点发现 8 个表达式装配位点（路由/取人/会签出口/改派/子流程映射/MI completion/
消息 correlation 两处）不传 now（expression_context 缺省墙钟）+ worker Job 三处（create run_at/
领活租约/失败退避）直用 utc_now：FakeClock 下被测对象与测试时钟不同源（route_audit 挂账
「审计时刻与任务时刻不一致」同根）。修复＝evaluation_variables/resolve_subjects/exit_reached
增 now 参数、十四调用点显式穿针 config.now（含 Review 补漏的驳回侧 disapprove_exit；
缺省墙钟保留给无引擎装配面：dry-run/web 试算）；
test_clock_unification.py 八位点「假钟阈值」判例（实施前 8/8 红）。② 终止/取消＝砍树——
terminate/cancel/实例时限 cancel/terminate 三入口共用 terminate_cascade：整树撤未完令牌→
未结算子实例（含暂停/挂起中）子先父后落终态（顺序契约：先撤光令牌再 complete，子终态不误
唤醒中间层父）；父事件带 cascaded_instances、子事件带 cascade_from；MI 提前收工不走此语义
（完成侧提前下班，暂停子属管理员域）。翻转 test_construct_subprocess 的孤儿钉子；
test_terminate_cascade.py 六走查。**与 escalate 批（ab0b6de）同日并行会话共享工作区**：
本批提交信息误写「第十四轮」（escalate 批先入登记），spec 附录已归正为第十五轮；共享区
协作纪律＝提交前用 write-tree 临时 worktree 验证暂存集（主树常混并行 WIP）。

**候选认领制收口批（2026-10-09，A 批三缺口修复 + 候选槽表达式对齐 B 批；spec §5.5）**：
候选制此前是半成品——① 配了组织目录即不可用（取人解析兜底先抛错，认领分支不可达，
生产必踩）；② 候选组 role:/org: 引用认领时不展开（is_member 端口零引擎调用方）；
③ 「我可认领的待办」查询维度缺失（候选关联不经任何公开面暴露）。
**A 批三修**：resolve_participants 改三段判定（指派命中直派→候选槽求值→求值空才回兜底，
候选槽声明即不走 to_admins）；新建 `tasks/candidates.py`（candidate_hit 两式判定＝
人 key 对齐（user: 前缀互认）∪ 目录 is_member 组归属；require_candidate 认领守卫
（缺目录且候选含组引用时点明原因）；candidate_task_ids 查询维度；认领与查询共用防漂移）；
`list_tasks(candidate=)` + CLI `procedo task claimable <user> --org <yaml>`（CLI 无目录时
组候选恒不命中，--org 是唯一接入途径；不给则如实报错）；`assignee=""` 收紧为显式
未认领语义（原空串假值不筛）。**组引用保留不展开（spec §5.5 三处明文）**——决定性测试
test_group_reference_stays_live_after_join（DirectoryStore 建任务后 assign_role 入组→可认领；
「建任务时展开定格」方案在此必红）。**B 批（候选槽接入 CEL，另一会话实施、本批合提交）**：
candidate_users/candidate_groups 每项=公式（resolve_candidate_subjects 与取人位同一求值面；
裸名→设计期 CEL 错，零兼容）；ParticipantResolution 增 candidates 槽；位点拆出
validator_positions.py（iter_expression_positions 收录 candidates kind、lookup_kind 归一
subjects 防 catalog 误报；validator_conditions 守 300 行）；returns 白名单按 kind 分
（候选槽多接受 groups/mixed＝「混合集自动拆槽」）；validator_rules 的组前缀判据改经
string_literals（CEL 化后裸前缀失配）；测试字面量迁移（m3/m4/delta2/edge/spi 六处加引号）。
**测试**：tests/semantics/test_candidate_claim.py 14 例（配目录可用/组展开/前缀互认/
无目录提示/查询维度/入组活性）+ suite test_candidates.py + CLI 2 例；docs/API.md 与
integration.md 的 list_tasks/task claimable 行随 escalate 批先行入库。860 测试全绿。

**B 批收口（2026-10-10，e586fb2 补漏——设计稿 candidate-expression-design.md 全项落地）**：
① validator_conditions 删本地 `iter_expression_positions` 副本改导入 validator_positions
（唯一清单）——合提交时本地旧清单漏掉候选位**语法检查**（裸 role:legal 不报错），两份
位点清单必然漂移，去重即修复；② L4 补 candidate_groups 进取人位清单且**组引用跳过**
存在性检查（role:/org: 前缀与候选组字段字面量都是组语义，问「是不是人」必误报）——
设计稿 ④ 兑现；③ 新增 tests/semantics/test_candidate_expression.py 14 例（函数候选定格/
组引用保留/混合集同池/变量参与/空结果兜底 raise+to_admins/求值错=挂起+故障单（两段式
流程——首节点发起即失败整笔回滚不落实例，既有命令边界语义）/规模护栏/裸名语法错/
词汇位点归一（prev_task·node() 可用、task.* 不可用）/returns 白名单两翼/L4 组跳过）；
④ 配套：catalog docstring 补 candidates 位点、设计稿状态改「已实施」+三处实施修订、
设计器标签改「候选用户(公式)」、字段 description 下发写法占位提示。875 测试全绿，
五道门全过。

**Agent 域整体移除（2026-10-10，spec v2.3 第十六+十七轮，提交 322b47c+后续）**：
用户裁定「引擎对 agent 没有任何审核与治理的职能」——AI 与人行为同构，引擎不该也
无法区分主体类型。第十六轮先删 `agent:` 前缀写法（主体统一裸 id）；第十七轮连根移除：
① 目录 Agent 域全量（org_agent/org_agent_credential 两表、注册/状态机/凭证/owner、
manager_of 的 agent→owner 特例——manager_of 回纯人语义）；② 引擎归因链（complete/
reject/update_variables 的 as_agent 参数、两表 acted_as_agent 列、CLI --as-agent、
variables_updated 事件字段）；③ 迁移 0004 删表删列（downgrade 不提供）；④ 测试净删
17 例。**保留**：AI 仍是合法主体（裸 id 可作 assignee/候选人，领办与人同路）；user:
前缀互认保留。**归因口径**：只有 acted_by 字符串——「这步是不是 AI 办的」不再是引擎
可回答的问题，归宿主身份系统。engine-v1 01/02 的 Agent 身份与 agent_credential 设计
随批废止（权限模型 L1 收为 user_token/api_key 两类）。858 测试全绿。

**取人语义收口批（2026-10-10，spec v2.3 第十八轮；四问走查裁定的落地）**：
① 单人节点多人＝错误——未声明 `multi_instance` 而解析出多名 todo →
`ParticipantCountMismatchError`（kernel.py 错误族第四例；守卫住 `Kernel.resolve_participants`
咽喉，task_records.py；挂起+故障单、首节点整笔回滚；宽松并行退役，skipped 不计多人，
串行重解析不受影响）。② 人员位组引用＝设计期 ERROR——validator 规则
`participant.group_in_subjects`（validator_rules.py，iter_expression_positions 遍历
subjects/reassign 位 + string_literals 字面量提取）：`role:`/`org:` 字面量发布期拦，
候选槽合法、`user:`/裸 id 不拦；运行期不做前缀特判（裸 id 铁律）——兑现 §5.5
规范化条款既有承诺（此前代码未实现）。③ contrib 补 `users_in_org(string)→users`
（subjects_in("org:…") 部门直接成员；取人位按部门展开唯一写法；四词汇）。
④ `max_participants` 缺省 1000→None（内核不替宿主选数值；连带修出 task_rework
`>` 直比较的 None 实缺陷）。组引用路线经行业对拍定案：无引擎在 assignee 位隐式
展开（BPMN=候选池认领制、SaaS=创建时展开），取「设计期报错」+错误消息指向两条
正路（candidate_groups / users_with_role·users_in_org）。**测试**：
`tests/semantics/test_participant_strict.py` 13 例 + 宽松夹具 13 文件补显式
`multi_instance`（world_flows_mix 阶梯/路由世界、lifecycle、m3、m4、delta_batch1、
numeric、edge_stress、roles、catalog/spi 签名断言）。871 测试全绿。

**表决行统一口径批（2026-10-10，spec v2.3 第十九轮；转办通知排查走查扩成全库审计的落地）**：
「谁真正办过这一票」谓词全库缺失——六个名单类消费方清一色 `outcome != "cancelled"`，
转办/协办/咨询/自动通过行渗入名单（六例实测：单人节点挂起/会签应办数膨胀违背票随人走/
prev_task 读到协办收口行**改变路由**/auto_pass 策略**静默代投**/串行会签**无声死锁**/撤回误拦）。
① §5.1 表决行条款：表决行＝审批类任务+agree/reject；轮次消耗行（串行会签专用）＝审批类且
已终结（transfer/auto_pass 算消耗不重派）。两裁定（用户拍板「都收紧」）：auto_pass 不算表决
（一次代投不滚终身代投）；转办人不算已参与（票由被转办人代行，多问一次人优于替人投一票）。
② `procedo/tasks/vote.py` 单一谓词（vote_criteria/consumed_turn_criteria，SQL 下推）统接六位点：
驳回复活名单（reject_flow）、prev_task·node() 判断面（facts）、auto_pass_participated/previous
（resolver 两收集器）、串行会签下一棒（task_records.handled_assignees——轮次消耗口径）、
撤回进展判据①（task_rework）。③ validator 新规则 `user_task.exit.misplaced`（走查顺带发现
的不同族问题）：approve_exit/disapprove_exit 写节点顶层被 extra 袋静默收下、行为只读
multi_instance 内字段——出口公式零告警失效静默回退全票，设计期 ERROR 指路。
④ 安全面确认：会签票数三计数（TokenRow）不受污染；wf_route_decision 历史 snapshot 不迁移
（如实记录当时计算值）。**测试**：`tests/semantics/test_outcome_semantics.py` 16 例
（行种类×消费动作矩阵+对照组防收紧过头+无声死锁钉子）+ test_validator 2 例错位字段。
**891 测试全绿，五道门全过。**

**初学者问答审计+第二十轮修订批（2026-10-10，D1–D6 拍板落地；四笔提交 78dbdf9→ab97289+收口）**：
审计方法＝31 个基础语义问题只从代码作答（四路并行探查+五处人工复核），四分类：
17 安心/9 缺条款/5 未定义（D1–D5）/3 矛盾（C1/C3 已修 90e1954）；审计表在
docs_research/语义问答审计-2026-10.md（详版供排版）。修订四笔：
① D1 迟到到达吸收——any 竞速收尾扩为 graph.racing_basin（直接前驱恒计入、
途经其他多入边节点即止）；旧「直接前驱集合」对两跳长臂漏取消，完结节点被
迟到到达二次激活重跑。全量回归逼出两轮判定修正（结构可达误杀环回等待臂/
剪直接前驱丢旧收尾语义）；tests/semantics/test_late_arrival.py 3 例。
② D2 暂停拦截面——finish/move-to-end 拒 paused（终态只从运行态走）、
update_variables 拒 paused（冻结快照；修数据＝resume→改→再 pause）、管理手术
明文允许不改暂停态；cancel/terminate 不拦；test_pause_admin_surface.py 5×矩阵。
③ D4 出口不可达兜底——advance_after_task 尾部守卫（迁 TaskRecordsMixin）：
全部待办办结而两侧出口未达成→挂起+故障单（绝对门槛/混合票不再静默卡死）；
WARNING exit.bare_threshold（lark AST 判裸数字门槛，树形 relation(2子)=
[左包装,右操作数]）；D3 加签现时名单条款化+钉子。**顺带修竞态残留窗**：
对手在 claim-flush 后提交删行→ObjectDeletedError 命令边界归一
（ops._run_once）；根目录 designer.db* 残留（带 WAL）会让全量套件竞态测试
时红——同样代码移走即绿（环境干扰非代码问题）。
④ D6-b 收紧——validator_references 删空声明豁免（零声明图纸引用非保留
标识符即 ERROR）；盲区实证＝ai_review_demo 裸 assignee 藏豁免后；examples
七模板+13 测试文件补声明（纯增量）；m4 裸 id 夹具升级为设计期 InvalidDefinition；
wait correlation 的 payload.* 维持设计期 ERROR（审计期误判已回退）。D6-a
binding 不锁版本消歧（文案+§2.5）；D5 candidate 默认含已认领（API.md）；
ProcessVariable 补入 api 公开面（快照同步）。
spec：§2.3 竞速臂判定/§7 暂停拦截范围/§4.1 出口不可达/§5.1 加签现时名单/
§2.5 binding/C.4 空声明口径+附录第二十轮（含乙类 B1–B9 九条随批条款化）。
**905 测试全绿（+14 净增），五道门全过。**

**设计器插件计划+审计数据面批 A（2026-10-11，计划=docs/product/designer-plugin-plan.md）**：
设计器定位拍板＝**开发人员的查看与审计插件**（npm 可嵌入、宿主默认只读、编辑留开发模式；
产品分工=设计器审计面×任务页办理面；范围变更记边界 backlog）。四批主线 A 审计数据面→
B 审计呈现→C 插件化→D 支撑面；review 修订五处（模拟限发布版=顺序矛盾→拍板翻转、A3 大半
已存在、300 行、readonly 取数洞、A2 对齐 HistoryService 方法表+命名抄 spec §12）。
批 A 落地：① 内核草稿直通——RuntimeService.simulate 增 spec 入参（不查库不落定义表、
版本列草稿占位 (0,0)、隔离语义全沿用；start_process 公开面**不**开放 spec——真实实例
仍只能来自已发布定义），**证据先于发布**（用户拍板「只对已发布流程模拟没意义」）；
② web 新模块 contrib/web/audit_routes.py（preview_routes 先例，app.py 231 行守红线）
九端点：simulate（body 带 spec 缺省取已保存草稿/模拟前强制设计期校验 ERROR 拦 422/
?major=&revision= 发布版对照）/instances 列表（默认隔离模拟实例——写明防误报 bug）·
详情（实例+令牌+变量）·timeline（trace_instance）·route-decisions·variable-history·
tasks（paged_tasks）/versions 列表+按版本取发布 spec（spec §12 同义，C2 readonly 数据
前提）；③ publish 响应补 triggered_rules（破坏性明细——breaking 只是布尔）+identical_to
（幂等去重）；④ designer_drafts 增 published_versions（新→旧）。测试 +14（内核 5+web 9）。
**966 测试全绿，五道门全过。**

**设计器插件批 B/C/D 落地（2026-10-11 同日续，审计呈现+插件化+支撑面收官）**：
**批 B 审计呈现**：试运行双 Tab（路由预演保留+完整模拟——引擎真跑草稿，终态/时间线/
桩清单/卡点/路由轨迹，主场景=当前草稿含未保存编辑）；发布确认呈现判定全貌
（triggered_rules 明细+identical_to 幂等去重提示实测）；实例审计视图（顶栏「实例」→
列表按状态过滤+模拟隔离勾选 → 详情概要+令牌链+三面板时间线/路由决策/变量历史）；
发布编排移入对话框本地（useStore.setState 直改，不触 store 并行在途改动）。
**批 C 插件化**：C3=`tests/test_web_api_surface.py` 契约冻结快照（只冻 /api 面——
/designer-demo 宿主便利面不入契约）；C4=迁移 0005 草稿表独立 layout 列+读写拆合
（content 只存语义/旧行惰性迁移/发布合回既有行为）+**顺带修 import 副作用**（web 默认
应用改模块 `__getattr__` 惰性创建——app.py 底部裸 `app = create_app()` 在旧库缺新列时
炸 collect 的教训：模块级建引擎=import 时触库）；C2=`src/config.ts` 配置面
（apiBase/mode/definitionCode）+只读模式（编辑动作/调色板/属性面板隐藏、画布
不可拖连、快捷键守卫）；C1=vite lib 构建（**React CJS 包裹层 process.env.NODE_ENV
必须显式 define——lib 模式不隐式替换，浏览器裸 process ReferenceError**）+embed.tsx
挂载入口+引擎可选托管（dist-lib 存在即挂 /designer-lib+示例页 /designer-demo）。
**批 D 支撑面**：`GET /api/handlers`+`GET /api/directory/summary`（duck-typing 探测
静态目录，未配置降级；`PROCEDO_ORG=org.yaml` 装配）+前端 options 建议缓存
（用户建议带 CEL 引号+部门/角色翻译；candidate_groups 建议 role:/org: 合法组引用）
+SchemaForm 取人/动作字段 datalist。**D3 公式中文投影未做**（计划既定可选降级项）。
**971 测试全绿，五道门全过**；批 B/只读嵌入页浏览器实测（模拟/实例/发布判定/
readonly demo 四场景）。

**公开面死符号收口批（2026-10-12）**：盘点 testsuite 对 procedo.api 全部符号的消费
（AST 绑定感知扫描，区分经门面/深路径/文本提及），发现 5 个全仓零引用符号：
① `Clock`/`EventSink` 两死协议删除（时钟实际由 `EngineConfig.now` 裸 Callable 承载、
全仓 FakeClock 十二处一致注入；outbox 消费者接收裸 sink 回调）；② `NodeLifecycle`
枚举删除（生命周期阶段表达为 on_enter/try_complete 方法调用序列，枚举零引用）；
③ `InstanceState` 保留并**接线**——内核全部实例状态字符串字面量改枚举成员，并抽出
四个语义常量（`TERMINAL_INSTANCE_STATES`/`FROZEN_INSTANCE_STATES`/
`UNSETTLED_INSTANCE_STATES`/`FAILED_INSTANCE_STATES`，与既有 `_CHILD_SETTLED_STATES`
等本地集合归一），StrEnum 与字符串/Pydantic/SQL 全互通，零行为变化；
④ `spi.ports.OrgDirectory` 四方法协议删除（与 `participants.OrgDirectoryLike` 概念
重复且零消费——引擎消费面只有 OrgDirectoryLike，公开面同名歧义消除）。
公开面 66→62。新增守卫 `tests/test_api_dead_symbols.py`：公开面符号全仓零引用即
红灯，两类豁免须显式登记理由（内部构造返回模型 FunctionEntry/JobClaim/NotFoundError、
门面契约常量）——与死端口收口（Notifier/ResourceProvider/WorkCalendar/VariableStore）
同口径的第五批。spec §9/kernel-v2-plan/integration.md/包地图同步。


**开放面插件批（2026-10-12，REST /v2 + MCP 18 工具落地；设计=openface-plugin-design.md）**：
① `procedo/contrib/rest`（/v2 对外集成面，spec §12 全量+一处补缺）：七搜索面（游标=offset
base64；before 明示 422）+ 实例四态动作 + 七任务动作 + 变量三端点 + anticipate +
messages/jobs（activate 长轮询）+ **实例级 signal=回执核验式关联**（内核无实例域 signal，
按本实例 open 订阅 (name,key) correlate、回执 instance_id 必须相等，409 防串单）；
错误体 {"error":{code,message,details}}，状态映射 isinstance 链+类名兜底表（未导出错误家族
按名映射，不为错误扩公开面）；actor=X-Procedo-Actor 头（鉴权归宿主，既定裁定）；装配两形态
create_app()/register_rest_routes(app, engine)。② `procedo/contrib/mcp`（18 工具，spec §13）：
catalog 纯 dispatch（传输无关可直测）+ lowlevel Server 传输壳 + stdio 入口
（`python -m procedo.contrib.mcp.server`；依赖钉 mcp>=1.10.1,<2——2.x 换构造器注册 API，
本批取 1.x 稳定线）。③ 公开面扩一点：`procedo.api.API_VERSION="1"`（门面契约版本；
插件 REQUIRES_PROCEDO_API ≤ 当前值，兼容声明测试钉住）；import-linter 契约二 forbidden
扩为全量 contrib（api 不 import 任何插件）。④ 内核唯一改动：`JobService.list_jobs`
（只读查询，/v2/jobs/search 数据源）。快照三件（REST 路由表/MCP 工具名/公开面）+ 行为两件
（REST 全链 14 例/MCP dispatch 10 例）。**1020 测试全绿，五道门全过。**
挂账：tasks 三过滤维（flow_code/priority/due_before，待 list_tasks 扩参）、完整模拟 MCP 工具。
（DirectoryStore 与事件消费帮手的公开面扩面已随 2026-10-13 收尾批 5 落地销账。）

**内核收尾批（2026-10-13，《内核完善与删减评估》七批落地；四拍板：钩子错误语义＝部署期拦+运行期挂故障单/On_fail 挂账/事件三空头处置/MCP 加 resume）**：
① 死符号清理（8 符号：is_vote_row/ACTION_GROUPS/memory_url/register_breaking_rule/_BINARY_OPERATORS/_start_child/instance_tokens/normal_flows——register_breaking_rule 未上公开面＝合规宿主不可达，按死端口先例删）。
② 声明式钩子接线——评估实证 ``FlowNode.hooks`` 被 pydantic 收下但引擎零读取（静默失效，设计器 FORM_EXCLUDE 还引导用户到 JSON Tab 手写）：新模块 ``engine/declared_hooks.py`` 统一咽喉（模拟跳过；未注册与 handler 异常＝EngineExecutionError 挂起+故障单）；三时机接线（on_enter 先于行为写变量供消费、on_exit 后于行为先于令牌落定、on_cancel 先于行为）；**on_take 一并归一**——此前裸 resolve 直调：未注册＝UnknownHandler 冒泡零留痕、模拟试跑真执行宿主 handler（A10 隔离漏）；L3 新规则 node.hooks/flow.on_take.handler_unknown（WARNING、strict 升 ERROR，先部署后注册仍合法）；spec §2.6 接线语义成文；tests/semantics/test_declared_hooks.py 10 例。
③ 深链递归归一——实证直通链 200 节点 start_process 抛裸 RecursionError（约 7 帧/节点）：ops._run_once 增 RecursionError 分支归一 EngineExecutionError（挂起+故障单；start 阶段回滚同「首节点失败」语义＝孤儿故障单留痕），迭代化根治仍挂重排刀。**环境怪癖入档：celpy.CELPy.__init__ 会把进程递归上限抬到 2500**——全量套件里 celpy 先加载则 300 节点压不爆，测试显式收紧上限确定性触发（test_deep_chain_guard.py）。
④ 事件枚举收编——评估实证 12+ 事件以裸字符串实发不在 DomainEvent（订阅方按官方枚举编程静默漏收咨询/撤回/加签/超时预警/管理员手术通知）：14 成员入册（26→40，含补发 incident_resolved），17 发射点换枚举（StrEnum 值不变零红）；resolve_incident 补发 incident_resolved（拍板③）；task_delegated/task_resolved 从 spec §10 划掉（与 task_transferred、assist/consult 事件语义重复）；record_event 签名面 DomainEvent|str——**实施修正：运行期不做值域拒绝**，ctx.emit 端口承载宿主自定义事件名（tests/pilot 的 payment_executed 实证），枚举只承诺引擎自发事件全集；守卫 tests/test_event_surface.py（AST 扫 procedo/ 的 record_event/emit 字符串实参必须∈枚举值集+值唯一）。
⑤ 公开面扩点 63→67（minor）：DirectoryStore/DirectoryError/OutboxConsumer/IdempotentSink——DB 版目录（directory/ 八文件）与事件消费帮手此前生产零消费、宿主走门面无路；冒烟钉 DirectoryStore(engine.session_factory)→engine.config.org 装配→候选认领跑通；REQUIRES_PROCEDO_API 补齐 contrib/web、contrib 词汇包、numeric 三处＋tests/test_plugin_compat.py 五断言；销 openface §4 挂账。
⑥ REST ``POST /v2/messages/search``（spec §12 搜索族最后族级缺口；buffer∪subscription 两源合并时间倒序，message_query.list_messages，_first_open_subscription 下沉换 message_service 300 行余量）＋ MCP **resume_instance 第 19 工具**（拍板④：pause 无 resume 不对称，AI 暂停后需人兜底）；快照/文案/spec §13/openface 六处同步。
⑦ 文档收口：spec §2.1「七种」→「八种」+kind 清单补 wait、§7 标题去过时「当前最大缺口」、§11 任务组补 consult/complete_consult/withdraw、§14 表补 wf_route_decision/wf_designer_draft、TimeoutPolicy 定为「零兼容哲学唯一明文例外」成文（extra=allow 下删字段会更糟）；engine-v1 八处过时表述加注（/api/v1→/v2、ParticipantFunctions 内置、agent_owner、8 工具）；benchmark 三篇结项注；**《engine-v1 空头承诺处置建议》草稿落 docs_research/**（business_object/审计哈希链/任务页/docker/webhook/CLI apply 六项各附量级估计与建议，待拍板记边界 backlog）。
新增挂账：on_fail 接线（含 NodeBehavior.on_fail 全仓零调用、TokenState.FAILED 零写入——需错误携带节点上下文，错误归因专题）。1039 测试全绿，五道门全过。

**事件面修复批（2026-10-13，事件 review 全项落地；四提交 1b57159/e3bad0b/214ee0d/本批，用户四拍板：全四批+received 三路+取消族全套+默认永久保留）**：
① **全序与时钟（review A1/A2）**——事件 id 从随机 UUID 改可排序串 `{usec:016x}{nonce:06x}{counter:010x}`（时间前缀+引擎 nonce+进程内计数，ProcessEngine.next_event_id），`ORDER BY (occurred_at, id)` 即事件全序；实证修前同命令微秒平局随机定序（start 节点「先退后进」，两种读取口径结果还互相不一致）；occurred_at 统一取 config.now（命令时刻，修前列默认墙钟——时钟分叉第三处落地）；history.events 补 id 次键；零迁移（id 语义仍唯一不透明）。tests/test_event_ordering.py 四判例（含冻结钟全序）。
② **信号目录补全（A3–A7）**——message_received 三路统一先发（立即关联/消息启动/入缓冲/correlate 入口，载荷带 message_id；修前仅缓冲分支发）；cancel_token 统一咽喉：cause 参数+逐任务 task_cancelled+节点级 node_cancelled{by=原因}（撤回/终态级联/竞速/驳回/MI 收工/故障跳过/管理员七路——修前撤回下游取消对订阅方完全失明）；auto_pass 四处归档统一发 task_auto_passed{reason}（strategy/exit_reached/node_rejected/admin_finish，新 tasks/auto_pass.py 咽喉）+create_task(emit_event=False) 抑制幻影 task_created（待办通知不再误报——修前策略命中者建了即归档还照发）；补 task_unclaimed/task_assist_finished；删 node_failed 死成员（全仓零发射，spec §10 首行清单同步）。枚举 40→43。tests/semantics/test_event_cancel_signals.py 15 例。
③ **载荷契约（B1–B4）+守卫（C5）**——task 族统一 activity_code/task_type（同名同形）；task_completed/rejected 带 comment（驳回理由进事件）；incident_raised 带 incident_id（与 resolved 可配对）；node_entered/exited 四发射点带 token_id；process_started 带 major/revision；sub_process_started 带 child_definition_code/parent_node；timeout_warned 带 task_id/activity_code；emit_message_event 形参 Any→DomainEvent（mypy 兜动态位点）+终态候选静态钉子。契约 tests/test_event_payload_contract.py 8 例钉死。死循环守卫自 kernel 迁 token_records（kernel 299 守红线）。
④ **口径（C1/C2/C3/C4/C6）**——purge_delivered 缺省 None=不清理（事件表默认即审计历史，显式传 retention_days 才删；修前默认 90 天静默删审计）；history_level=activity 白名单加 incident_ 前缀（故障告警不再被吞）；API.md/integration.md 记 remove_instance 删未投递事件（至少一次的明示例外）与消费并发口径（无 SKIP LOCKED，多副本去重业务侧兜底）；DomainEvent 上公开面（67→68，按枚举编程的订阅方入口）。spec §10 事件面修复批段成文。1008 测试全绿（默认套件实测），五道门全过。

**事件面复核批（2026-10-13 18:00 定时任务，review 复核+续修；九提交 fd5d8da→7381e84）**：
复核时点并行批已落地（e3bad0b/214ee0d/aa024a1），14 项发现 3 项半已被并行修掉，剩 11 项分六提交修完，
用户令「继续修复」后再三提交清挂账——**1085 测试全绿，五道门全过，三批红绿验证**：
① 载荷收尾（fd5d8da）：cancel_token 咽喉带 actor（task_cancelled/node_cancelled 与已办 acted_by 归因发起人，
修前一律 system——撤回/终止连带的下游取消归因丢失，六路调用方穿透）；克隆 task_created actor=发起人
（修前误记被指派人）+主路径补 actor=None 键集对齐；assist/consult/countersigner/escalated 补 activity_code；
withdrawn 两分支键集统一。**教训：Mixin 桩签名（_clone_task×4）必须随实现同步改**。
② finish_instance 三件套（06f78d5）：终态守卫（防假 process_finished_by_admin）+强制完成令牌补 node_exited。
③ incident resume/retry 补推进（dc59d5c）：advance_unfinished_tokens 三处共用（pause 恢复 P0-2 同症不同路）；
**挂起测试载具＝永假条件分支上的 service 节点（注册即炸 handler）——复发节点在主路径上会把 resume 命令一并炸回滚**。
④ MI 收工整树级联+by 标签统一（27abe04）：cascade_terminate 复用（孙实例不再孤儿）；by 统一语义标签
（级联缺省 instance_terminated/cancelled，MI 传 multi_instance_completion）。**RuntimeNodeContext 无 engine/events，
级联要传 kernel.engine+kernel.command_ctx**。
⑤ 声明式 on_exit 三处补齐（50a0b09）：user_task _finish_now/wait finish_wait/reject_flow；驳回侧只补声明式
（行为 on_exit 已被 node_rejected 归档等价实现，加行为钩子会双归档）。
⑥ remove_instance（a66fa83）：outbox 只删已送达行（未投递保留待消费）+运行时数据按全树 id 删；
旧测试钉的恰是被判缺陷的整删行为，随语义更新。
⑦ 错误归因（bf4b90b）：EngineExecutionError.activity_code——节点作用域四帧经 attribute_node_error 标注
（只补不覆盖），incident_raised 带节点定位；错误族迁 engine/errors.py（kernel __all__ 再导出兼容，
kernel 317→288 守红线）。on_fail 接线仍挂账（错误归因专题余项）。
⑧ 两级事件语义成文（4f2edeb）：状态层（终态契约三件套）vs 动作层（*_by_admin）——终态唯一化会破坏
「终态 ∈ 三件套」订阅契约，不做；process_finished_by_admin 补 end_status；domain.py 管理员事件段注释成文。
⑨ 缺位信号（7381e84）：sub_process_completed（父侧子完成信号，先落事件再判唤醒——挂起期唤醒落空也留痕；
MI 逐子与级联终止经 complete_instance 同点覆盖）；process_suspended（与 process_paused 对称）；
process_resumed 补到 incident resume/retry/skip 三路（incident_resolved 保留为故障单层——两级语义）；
_skip_failed_nodes 拆 incident_skip.py 守红线；枚举 45。spec §10 复核批段成文+remove_instance 口径改口。

**on_fail 接线终章（2026-10-13 晚，89888d6）**：错误归因批（bf4b90b）解决了挂账前置——本批把最后
一个零调用钩子接上。engine/fail_hooks.py：故障单事务内按 activity_code 定位失败现场，行为
on_fail(ctx, error)+声明式 hooks.on_fail（错误经 RuntimeNodeContext.failure 新字段，签名统一
(ctx, params)）。**语义口径（成文 lifecycle 契约图修订+spec §2.6）**：钩子观察回滚后持久态；
ctx.token 可为 None——「节点在失败命令内激活后整笔回滚」是最常见失败形态（实证：service on_enter
即炸的令牌查不到，首版按持久令牌严格匹配直接漏发，红绿测试逼出）；TokenState.FAILED 维持零写入
（FAILED 态涉汇聚/复活语义属重设计）；钩子异常不吞故障单；模拟实例不执行（A10）——顺带修掉
「模拟实例失败产孤儿故障单」旧洞（_record_incident 补模拟守卫）。1088 全绿，五道门全过。
**至此事件 review 全链路（review→复核→续修→终章，13+1 提交）彻底闭环，账面零挂账。**

**全仓 review 修复批（2026-10-13/14，四份报告 docs_research/*review-2026-10.md；14 提交 36d3984→本批，1130 全绿五道门全过）**：
上次全内核 review（2026-10-10）之后新落的代码（REST/MCP 开放面、designer+web 审计面、事件修复批自身）经四批深 review
（6 P0+15 P1+~40 P2，全部实验实证+主会话亲读复核），P0/P1 全修复：
① **内核**：resolve(resume/retry) 终态/暂停守卫+terminate/cancel 级联联动关 open 故障单（终态实例复活根除，
`instance_{end_status}` 联动标签，resolve 自身 cancel/fail 传 close_incidents=False 防双发）｜withdraw 重复撤回守卫
（按「本人在办」不按节点——并行会签撤票不拦）｜wait route/reject on_exit 归因入帧（activity_code=None 三面失效根除，
红绿验证）｜correlate_message 增 instance_id 实例定向——signal 防串单（修前全局 FCFS 会把消息消费给先到的他人实例，
副作用落错单；publish 路径零变化）｜事件复合索引 ix_event_order（迁移 0006）/route_decision 可排序 id（修前路由轨迹
顺序随机）/实例已办列表 id 次键。② **REST**：instances/events 分页 +1 探测（next_cursor 恒 None 二页不可达根除）｜
InputContractError 422｜NaN 死循环（DoS）/transfer 孤儿任务/数值字段裸 500/统一错误体/终态 409 五件输入校验组。③ **MCP**：
isError=True 统一错误 JSON｜McpToolError/UnknownToolError/McpConflictError 三分类｜**写工具 actor 必填**（兑现 openface
承诺）｜三查询工具分页（返回 items/total）｜state 白名单/参数预检组｜dispatch WeakKeyDictionary 缓存。④ **designer**：
缺省 mode 改 readonly（原 edit 与拍板相反）/store.mutate 写咽喉守卫+adapter 逐节点硬编码删除（readonly 架空根除）/
新建入口隐藏/saveNow 防重/Ctrl+Z 让位输入框/bootstrap 吞错呈现。⑤ **web+内核**：simulate 非 dict spec 422（修前静默
测旧草稿）/子资源统一 404/limit 界/404 映射/assert 竞态回退/迁移提示；cel.py FormulaError 消息截断 300 字符（修前
celpy 环境转储数 KB 泄漏变量值）。⑥ **文档**：API.md 补 simulate/consult/list_messages/list_jobs+manager_of 纯人
语义+19 工具；spec §10 补 9 成员点名/§14 列名修正/附录第二十一轮；openface §2.4 串单口径修正+actor 剥离警示；
integration.md actor_context 等列修正；18→19 计数漂移五处。
**遗留（有意后置）**：designer 样式作用域收口（npm 嵌入形态级，需容器前缀化+视觉走查）/npm 包声明面（peerDependencies
决策）/readonly 数据源取已发布版（C2 漂移，需产品拍板）/REST response_model 声明/竞速取消 actor 穿透（随重排刀）。

**测试套件完善批（2026-10-14，五批 9 提交 0302652→fdfd987，1160 全绿五道门全过；含三个引擎 fix）**：
「结构随机但执行照剧本」的补另一半——五批落地：
① **不变量账本扩容**（invariants.py）：票数账平（approve+disapprove==表决行−撤票，
vote.py 口径剔咨询行）/已办行↔事件对账（outcome→终态事件映射，consult 每链一次例外）/
子实例树闭合（parent 存在+无环+父终态⟹子终态）/终态契约（终态⟹事件族存在）；
组合面 assert_instance_ledger（中途安全）/assert_full_ledger。
② **随机动作风暴**（storm.py+test_random_storm.py，randomized 默认排除）：
knot/expense 复杂世界上随机组合 14 类动作，三层 oracle＝available_actions 服务端
动作表挑合法动作+非法探针必被拒+每步账本；drain 确定性收敛（断言任意风暴都能被办完）；
改坏计数 DoD 实验第一步即红。
③ **生成器词汇扩容**（random_gen 拆 random_blocks/random_emit，5→8 种块）：
countersign（ceil 票数截断）/mi_call（subjects 多子+collect 对齐）/wait（时长|消息）/
branch 臂可 cc+汇聚 all|plain（any 竞速计划截断）/子定义嵌套分流；Step 扩 advance/
publish/child 域；100 迭代 DoD+词汇覆盖实证。
④ **故障注入×恢复矩阵**（world_flows_fault+test_fault_matrix，23 例默认套件）：
四结构敏感位×resolve 五动作；实证子内/MI 内故障失败命令整体回滚无孤儿、故障单挂父。
⑤ **时间线长程走查**（test_timeline_journey）：knot 长剧本事件全序钉死
（预警<人工转办<到时改派<暂停<恢复<完结，冻结窗零事件）+wait 竞速两形态路由。
**随机件逼出三个引擎缺陷（各自 fix 提交+回归钉子）**：3bda453+e22f36b 扇出两段式
路由（即时臂盲窗致 all 汇聚双激活幽灵令牌；补丁=any 竞速收尾推迟到完结段+推进门
下沉 advance_gate.py 守 300 行）｜fdfd987 withdraw 一票一撤（重建待办转走后
「本人在办」代理失效，二次撤票双发事件账目漂移；事件守卫拒绝）。
随机件纪律：PROCEDO_RANDOM_ITER 默认 30，DoD 实验 100 迭代双 suite 全绿。

**流程演练台批（2026-10-14，CLI walkthrough——用户「模拟真实流程、看得到每一步」想法的落地）**：
与 simulate（自动跑通、人不在环）互补的「彩排」形态——发起**真实实例**（缺省内存库跑完即弃，
`--db` 可持久），剧本/交互逐动作推进，每步打印一张「步单」。四件套：
① `cli/walkthrough_core.py` RunObserver 差分观察器（四个留痕面按已见集合 diff：事件 id/路由决策 id/
待办 id/变量血缘前缀计数——追加型数据面即步单素材）+ 剧本装载校验 + find_task（node+by 定位，
人匹配 user: 前缀互认）+ perform_step（十动作分派，ProcedoError 归一 ScriptError 带步骤上下文）。
② `cli/walkthrough_view.py` 步单渲染（叙事视角：动作→新增/离场→路由（条件公式=求值结果→选中边）→
变量 before→after（写方·操作人）→事件（载荷摘录三键）；转办离场是换人语义照常报、出结果类动作的被办
任务不重复报；终点空路由行/事件 None 值/长动作行三处降噪）。
③ 剧本模式多场景顺序跑（`examples/04_expense_walkthrough.json`：大额含驳回回退+改额+转办+会签，
小额默认边直通）+ 交互模式（`序号 动作` 语法，参数逐项提示，s/t/v/q 查状态/时间线/变量/收束）；
④ `examples/04_expense_claim.json` 费用报销模板（申请人 submit=initiator 起步→经理驳回可回退→
金额>5000 加财务复核+总监会签严格过半→传阅发起人；严格过半公式避 bare_threshold lint）。
收束输出=实例状态+流转轨迹表+留痕合计（未走完黄字示剩余待办）。demo/demo-full 迁 cli/demo.py
（命令名不变，app.py 299→169 守红线余量）。**1169 测试全绿，五道门全过**。步单格式=本批核心
设计物，后续 web 演练台/任务页办理体验直接复用。
**自审修复批（同日，13 例）**：① 交互模式引擎拒绝只提示续走不再炸会话（脚本模式中止语义不变）；
② 变量 JSON 三次输错=取消本步动作（原静默按空变量继续办完＝带病落库，最危险一例）；
③ find_task 会签多待办不给 by 即拒（原静默任取一条=list_tasks 无排序不可复现）；候选池任务
（assignee 空串）的 by 对错交引擎认领守卫判（CLI 不复制候选判定）；④ claim/unclaim 可见性——
认领只改 assignee 不换行 id，差分看不见，补「办理人」行现查；⑤ reject 透传 target/variables、
users 收逗号串形态、剧本场景级字段类型校验、header escape、两字标签对齐（顺带修 {label:<3}
填充对两字标签多出一空格的断言错位）。挂账不改：events/variable_history limit=2000 截断
（单会话不可达量级）、variable_history 无平局次键（引擎面可排序 id 与事件 A1 同型，随重排刀）、
withdraw 不在词表（作用于已办历史行，需历史行入口另立）。**1173 测试全绿，五道门全过**。


**designer 三功能定位+模拟补全计划（2026-10-16，用户拍板）**：定位收敛为「流程的信任面」——
① 可视化检视（AI 会审，人看一眼仍不可替代）② 调整编辑（不是主战场，维持现状不加深）
③ 模拟测试（特别重要）。受众=流程的技术相关方（长期方向业务拍板人）；发布把关是工作流约定
不是技术强制（REST/MCP 同样开放 deploy）。行业六轴调研落 docs_research/（本地）：Camunda
双入口同 schema（设计器用例=CI 用例，官方原文亲验）/时间快进全行业弱/统计仿真执行引擎厂商全空。
计划=docs/product/designer-simulation-plan.md（已拍板）：控制面五件套（决策全量十词表/桩/等待/
时间/变量，对齐 CPT 指令维度）+三玩法（自动冒烟/交互排练/场景回归）+一份脚本（与演练剧本同构）；
五批：0 文档 / 1 任务行化+全量决策+桩 / 2 虚拟时钟 / 3 web 排练（rehearsal 并入 simulated=驱动
形态，免迁移）/ 4 场景回归+CI。批 0 定位同步随本批落地（plugin-plan/README/manual/llms）。

**模拟补全批 1a（2026-10-16，designer-simulation-plan 批 1 提交一）**：模拟执行域**任务行化基座**——
simulated 实例建真实任务行，机器人（simulator）经真实任务动作面全通过办理（claim/complete/
complete_assist/complete_consult 按任务类型选动词），会签/协办/候选语义与真实运行完全同源；
驱动扫实例全树（子流程递归），ProcedoError=诚实停点进报告 notes 不上抛（完成命令回滚令牌停原地）。
四处配套：user_task 删两处模拟分支（approval_exit=simulated 值退役，全仓无消费方）；deadline
建 Job 加模拟守卫（零 Job 不变量，批 2 虚拟时钟自算）；事件抑制下沉 kernel.record_event 咽喉
按 instance.simulated 判定（驱动器后续命令各建新 ctx，局部 suppress 标志覆盖不到——探查实证三雷
之一）；任务面隔离六处收口（list_tasks join 实例过滤+include_simulated=False 缺省、候选维度
candidate_task_ids join 过滤、instance_id 定向查询不隔离=审计/驱动器口，REST/MCP/CLI 透传继承；
claim 对模拟实例放行候选守卫=业务防抢注不约束试跑）。报告增 notes 字段（驱动器停点说明）；
模拟-驱动顺序=先驱动后出报告。测试：test_simulation 语义更新+新增 5 例（隔离矩阵/候选隔离/
并签机器人/deadline 零 Job/中途取人失败落 notes）。五道门全绿。

**模拟补全批 1b（2026-10-16，designer-simulation-plan 批 1 提交二）**：控制面三件＋共享件内核化。
① **决策全量词表**（拍板①）：simulate 增 controls 参数——decisions[{node,by,action,comment,
variables,target,to,users}] 与演练剧本同构，按序扮演办理人；**给了决策清单即禁用机器人**，
未覆盖的待办停「待决策点」进报告 pending；驳回复活圈定/转办票随人走/会签计数在模拟里原生成立
（真实任务动作面）。② **桩返回值**（拍板②修正口径）：stubs{节点:变量对象}＝替身 handler 经
同一写入口注入（ctx.variables 直引实例行），下游条件真求值；桩注册表按引擎+实例挂
（simulation_controls.py——服务节点可能在决策推进链才到访，须跨命令可用；已消费记 stubs_applied）。
③ **等待假设**：waits{节点:matched|elapsed(+payload)}——直调 finish_wait；matched 载荷走
resolve_payload_write+output_mappings 同语义（消息路径同款含契约边界）；等待节点判别走行为
advances_on_message 标志（kind 分支守卫拦下 kind=="wait" 写法——kind 知识住行为）。
④ **共享件内核化**：tasks/action_steps.py（find_pending_task+dispatch_task_action 十词表分派）
上公开面（api +3 符号：KNOWN_TASK_ACTIONS/find_pending_task/dispatch_task_action）；CLI
walkthrough_core 改薄壳委托（ScriptError 包装，词表单源）——模拟驱动器与演练台同一份分派。
⑤ **报告扩展**：decisions（全树已办行推导：node/assignee/acted_by/outcome/comment）、pending
（停住的待办）、stubs_applied、notes。⑥ **web+designer**：simulate body 扩 controls（非对象 422）；
DryRunDialog 模拟 Tab 加控制区（等待假设下拉+决策/桩 JSON），报告呈现办理记录/待决策/注记。
simulate 两路统一走 _start（instance_id 预生成——桩注册先于启动链）。测试 +10
（tests/semantics/test_simulation_controls.py 九例+web 一例）。**1197 测试全绿，五道门全过**。

**模拟补全批 2（2026-10-16，designer-simulation-plan 批 2；拍板③全兑现）**：虚拟时钟——
**实现口径修正**：放弃「模拟器自算定时器」，改「模拟域定时 Job 照建但置 virtual 态（真实调度器
只认 scheduled，天然不可见），推钟按 run_at 用真实策略面兑现（JobScheduler.run_virtual：CAS
virtual→running＋savepoint 策略＋冻结/咨询推迟拉回 virtual）」——超时五动作/等待到时/实例时限
零第二实现。四处 Job 创建点落 virtual（任务 deadline/实例时限/等待到时/_carry 剩余档——串行换棒
与转办的 carry 不漏真实域）；wait 模拟分支改为「不订阅但建 virtual 到时 Job」。controls 增 clock
（advance_minutes/advance_to_next_event 序列，parse 校验）；驱动优先级＝到期 virtual Job→决策
（下一决策暂无对应待办且时钟未耗尽时先推钟）→机器人（decisions 键含空表即禁用）→等待假设→
**终态即收束**（剩余时钟不消费——红绿逼出：假设优先用例实证终态后时钟仍被消费）；报告增
advanced_minutes，兑现证据进 notes（事件面对模拟静默）。**踩坑**：run_at 与虚拟基线是同命令两次
config.now()，真实墙钟差毫秒——2880 分钟整推时 Job 判不到到期，5 秒容差兜底（推钟粒度分钟）。
designer 模拟 Tab 时钟控制条（+1小时/+1天/下一事件+JSON）。测试 +10
（test_simulation_clock.py：等待到时/下一事件/无定时注记/reassign 全语义含 system:timeout 归因/
自动通过/notify 仍待办/实例时限 cancel/假设优先/carry 保持 virtual/解析校验）。
**1207 测试全绿，五道门全过**。

**模拟补全批 3+批 4（2026-10-16，designer-simulation-plan 收官两批）**：
**批 3 交互排练**——`engine/rehearsal.py`（start_rehearsal/perform_rehearsal_step/
rehearsal_state）：simulated 基座上的人点驱动，步单四面板＝待办（含服务端 available_actions）
+已办+路由+变量血缘与等待点；步种类走**分派表**（kind 分支守卫拦下 `kind=="wait"` 写法）；
`RuntimeService.start_simulation`（只启动不驱动——simulate/排练/场景共用启动路径，
拆 simulation_start.py 守 runtime_service 行数）；web rehearsal_routes 三端点；designer
RehearsalDialog（候选池自动认领/跨实例任务树校验/等待节点两键兑现/只读模式可用）。
**批 4 场景回归**——`engine/scenario.py`+`scenario_checks.py`：一份脚本三消费者
（设计器/CLI/测试，Camunda 双入口同 schema 范式落地）；步骤三类（任务/等待/推钟）与
演练剧本同构；断言六型业务效果口径；覆盖照明非门禁；`wf_designer_scenario`（迁移 0007）
+ scenario_store（CRUD+last_ok 预览）；web 六端点 + CLI `procedo scenario run`
（退出码 0 全绿/1 断言失败/2 脚本错误）；designer ScenarioDialog（红绿列表+脚本编辑+
断言表+覆盖）。examples/04_expense_scenario.json 报销全链路七断言实测全绿。
**公开面 +12 符号**（排练三件/场景三件+Report+Store+Controls+parse/drive）——死符号守卫
两处登记（SimulationReport/ScenarioStore 属返回模型）；投影纪律换绑全经 api。
**1224 测试全绿，五道门全过**。

**模拟补全批 5（2026-10-16，designer-simulation-plan 可选项主体）**：覆盖照明已随批 4 报告下发
（节点/边 covered+missing 双呈现）；本批补**两版对比跑**——`POST /api/scenarios/{id}/compare`
（同一脚本草稿 vs 最新/指定已发布版并排红绿；单侧跑不起来返回 ScenarioFailure 占位不中断）
+ designer「对比线上版」按钮（两版结论不一致明确告警）。web 场景面拆 `scenario_routes.py`
（与排练面分居守 300 行红线，app.py 296 行）。未做：画布路径动画（体验打磨，按定位不加深）、
跨场景覆盖聚合（统计面按需另立）。测试 +2（对比双测）。**1226 测试全绿，五道门全过**。

**模拟补全 DoD 实证批（2026-10-16，计划 §5 收口）**：新增 `examples/05_timeout_reassign.json`
（经理两级超时：1440 notify + 2880 reassign→总监；会签严格过半；传阅发起人）+
`examples/05_timeout_scenario.json`（推钟 2880 → 真实 notify/reassign 依次兑现 → 总监接棒 →
会签通过；四条断言含 `outcome=transfer, by=system:timeout` 归因钉子）。CLI 实测全绿、覆盖 6/6；
回归测试 test_scenario_timeout_reassign_end_to_end 固化（拍板③「超时全兑现」的端到端证据——
行业调研里「全行业验证不了」的分支，procedo 现在可验）。**1227 测试全绿，五道门全过**。

**模拟补全 review 修复批（2026-10-17，三路并行 review 落地；1234 全绿五道门全过）**：
三路代码 review（内核驱动/隔离触点/传输前端）发现 **1 P0 + 7 P1 + 十余 P2**，全部修复：
**P0** compare 端点 `asdict(ScenarioFailure)` 崩溃（非 dataclass → 改 @dataclass + `.of()` 工厂，
否则「一侧失败不中断」承诺自身即 500）。**P1**：① `complete_consult` 的第三参是 `opinion`
不是 comment——动作词表位置传参必被拒（单列分支 + 测试）；② **排练端点可驱动真实实例**
（越权面）：`_require_simulated` 树校验；③ 驱动循环只捕机器人分支错误——决策/等待/虚拟时钟
兑现三处补齐（策略异常在 `run_virtual` 归一 ProcedoError 并结案 Job，绝不穿出丢报告）；
④ 场景 `ok` 只看断言——步失败仍报绿：加 `stopped` 标志；⑤ `controls.waits` 解析后从未使用
（预置等待假设失效）：步间 `resolve_wait` 兑现；⑥ 场景按 node 定位只查根实例（子流程待办
不可达）：`_locate_in_tree` 全树。**P2 组**：wait 到时 Job 清理补 virtual（残留空烧）、
桩注册沿 parent 上溯（子实例桩曾全部失效）+ 模拟结束清理、断言 `op` 分支求值（不可比不抛）、
`in` 形状校验、clock 步复用 parse_controls 校验、paged_tasks/task_history 补模拟隔离
（`sim_isolation.exclude_simulated` 单源）、场景 store 显式 id 未命中报错+定义归属校验、
CLI OSError 归一+补设计期校验门槛、报告 `visited/stubbed/stalled_at/route_decisions` 全树聚合
（子流程节点曾在时间线凭空消失）、`history_service` 拆 `history_token.py`（MRO：新 Mixin 须置于
TraceMixin 之前——后者有同名 NotImplemented 桩）。**designer**：场景面板切换清 compare 残留、
readonly 隐藏场景写面（保留运行）、变量 JSON 改对后解除禁用、删除失败 toast。
测试 +7 回归钉子（review 每条一个）。

**模拟补全 UI 自检批（2026-10-18，浏览器实跑四面板；1234 绿维持）**：后端起 `PROCEDO_DB=/tmp/ui_check.db`
（空库灌 examples）+ vite dev（**注意：vite 只监听 IPv6 ::1，须用 localhost 而非 127.0.0.1**）。
自检七项全过、控制台 **0 错误**（唯一 warning 是 React Flow 授权提示，非本批引入）：
① 列表页 5 示例 + 单例节点正确置灰（合并了并行会话的 singleton 批）；
② 画布 + 四入口（试运行/🎭排练/🧪场景/⚖实例）齐；
③ 路由预演 6 节点可达 + 画布高亮；
④ 完整模拟：决策清单驱动「驳回→改额」、办理记录 2 步、终态 completed；控制面 UI（决策/虚拟时钟三快捷键/桩）齐全；
⑤ 排练：待办 1 条→点同意→换部门经理（available_actions 下发 7 个动作）→走完终态 completed，步单四面板实时；
⑥ 场景：新建保存（列表显示「2 步·2 断言·未运行」）→运行→✓ 红绿点 + 断言表 + 覆盖 6/8（未覆盖节点点名）→
   发布 v1.1 后「对比线上版」草稿 vs v1.1 双绿；无已发布版时正确降级（P0 修复实证）；
⑦ 实例审计：默认隔离模拟实例（只列 1 条真实）、令牌链 #1–#6、路由决策面板呈现
   「amount > 5000 → false 选中 route->notify」。
**自检判定**：无新增缺陷（一处误判后核实为设计行为——发布成功页需点「完成」关闭）。
清理：停 dev/uvicorn、删 /tmp/ui_check.db。

**内核 review 修复批（2026-10-21，依据 docs_research/内核review-2026-10-21.md；1 P0+15 P1+约 40 P2，12 提交 78b5129→本轮）**：
四维度 review（bug/代码/API/集成）六切面并行深读+主会话逐条复核后的修复——
① P0：故障单 skip 只砍故障节点令牌（incident.activity_code 落列迁移 0008；修前对
全部未完令牌生效，并行分支人工审批被静默放行）；② 校验放行对：空串条件设计期
拦截、wait 映射上下文补 initiator/instance、subject 仅 MI 子流程可用、节点结构错
归一 DefinitionError（三传输面同步 422）；③ 内核组：撤票回退带时限 carry、
anticipate 认 wait、撤回 person_key 互认、work_kinds 行为化 counts_as_progress、
users_with_role 实现 within；④ 消息/事件组：IdempotentSink 先投递后记已见（至少
一次不退化为丢消息）、remove_instance 保留 message_id 防重集、终态实例消息拦截、
并发 deploy 归一 DefinitionConflictError、resume 定时器 ceil；⑤ 模拟/场景组：虚拟
时钟推迟不空转（咨询待办可达）、ScenarioReport.stopped+CLI 按 ok 退出（修前停步
假绿）、parse_scenario 拒绝 simulate 专属控制键、run_scenario 清桩、排序钉死；
⑥ 孤儿表 wf_designer_scenario 删 ORM+迁移 0009；⑦ API 面扩到 96 符号：错误族
（EngineExecutionError/LockConflictError=可重试信号/InputContractError 等）与
返回模型（VersionVerdict/Page/TraceEntry 等）上面、API_VERSION 1→1.1（minor 位
首次落地；排练符号未发布不升 major 注记）、OrgDirectoryLike 拆 Core/Rich、
L4 探测回落 user_exists、task_created 载荷增厚、list_tasks 排序+limit、
pool_pre_ping；⑧ 传输面：demo 页 XSS 转义、CORS 缺省不挂（PROCEDO_CORS_ORIGINS
显式开）、MCP 错误通道保险层+resolve_incident 必填 actor+create_engine 走
assembly、REST state 白名单、jobs/activate async、%00/文件权限/会话态杂项。
挂账 backlog：串行会签加签排队语义、list_instances 双 API 合并、CLI 面扩容、
start_on_message 声明解析缓存、history created_at 时钟统一（冻结钟平局次键）、
_binary_op_count 护栏口径、trace 200 条截断参数化。

**取人专项+subagent 对打批（2026-10-24，三提交 4195e77/a8b2e1f/a0843ac；1295 测试全绿五道门全过）**：
无真实系统检验缺口的第一次实操——确定性取人探针（24 用例全过：四层组织/一人多角色/
一角色多人/委托四态/空角色/候选池/变量驱动，脚本 out/persona/probe_run.py）+ 真实部署
（uvicorn+SQLite+PROCEDO_ORG）上 subagent 角色对打（zhang_san/fin1/fin2 完整角色+被掐
agent 部分操作，三笔报销全链走完账本干净）。产出 FINDINGS（out/persona/FINDINGS.md）：
**P1 已修**——manager_of('org:部门') 三面矛盾（词汇/运行时支持 vs 设计期拦死），
string_literals 增 outside_calls（AST 函数参数位豁免）、展开型词汇防呆保留；
**REST 三面同构欠账已修**——consult 族四动作（spec §11 全集对齐）+tasks/history/search
（state=completed 恒空死档：终态行即删入历史表）+GET instances/{id}；state 词表收窄
ready|null（422 指路）；**宿主警示升格**——任意 actor 可办任何人的任务（三次实证，
归因诚实但不拦截），integration.md 写成部署前置条件。**语义观察未动**（记 FINDINGS）：
会签单人驳回≠否决（缺省 disapprove=全票）/委托替换覆盖 initiator 直派（发起人待办凭空
消失无提示）/父部门取人不递归/候选池无限期躺平/收口剩余票 auto_pass 代投。正面验证：
排障性通过（不知委托的申请人纯靠 REST 审计面正确推理委托替换）。产物 out/persona/
（org.yaml/expense_org.json/probe_run.py/persona.db/logs/*/FINDINGS.md）。

**浸泡+混沌演练批（2026-10-24，三级台阶·第一级落地；产物 out/soak/，报告 SOAK_REPORT.md）**：
四项混沌全过零内核缺陷。① 浸泡对打——storm 驱动+tick/outbox worker+REST 三真实进程对
同一 SQLite 文件库，真实墙钟下 922 实例（storm 全动作含暂停/终止/非法探针）账本 922/922
全自洽，worker 真实兑现 deadline Job、outbox 9152→0 收敛，曲线 RSS 稳定无 WAL 失控；
storm._advance 对墙钟鸭子兼容零改造（测试推钟/部署 tick 职责分离成立）。② 崩溃演练——
kill -9×4 轮（5-10s 随机时点）重启后全库核对全过；核对口径=树闭合+逐实例三件
（assert_no_dangling 的"悬空"=非终态面向清场场景不适用浸泡）；修掉 history.instances()
默认 limit=100 的核对盲区（翻页拉全）。③ NTP 回拨三形态（可拨时钟钉语义）：不提前触发/
停机窗口延迟到点不丢失/done 不复活——run_at<=moment 单边比较语义成立。④ PG 真断连：
docker kill→fail loud→start 后同进程同 URL pool_pre_ping 自动恢复，账本自洽。
形态要点：--rm 容器不可 stop 后 start/随机端口 start 后重排（固定端口形态）/org 目录与
引擎同库共存。知识点：DB 版目录进独立进程走 PROCEDO_SETUP（PROCEDO_ORG 只认 YAML，
误传 .db 报 UnicodeDecodeError 响亮但离因远，提示改进登记观察）。72 小时长跑 harness
就绪（--duration 0 + worker 循环），第三级（不讲理客户端+十万行压库）待启动。

**第三级混沌批（2026-10-24 同日续，MCP 对打+不讲理客户端+十万行压库；1 提交）**：
① MCP 对打——subagent 只拿 19 工具描述经 mcp_call.py（真实 stdio JSON-RPC）55 次调用
从需求写到办结（spec→deploy v1.1→两笔报销走完→失败路径），掉坑 7 条记 SOAK_REPORT
（P0：MCP 无 terminate=三面不同构实锤/variables 声明≠input 契约未点破；P1：字面量取人
人数运行时才暴露/命名 code vs name 不统一；P2：CEL 引号双层转义/角色多人缺部署期警告）。
**装配缺口**：PROCEDO_SETUP 无 org 钩子，DB 版目录进不了独立进程（YAML 绕过，待拍板）。
② 不讲理客户端 26 例恶意矩阵——首轮抓到 3 例真 500（数组当 instance_id 绑 SQL/variables
传数组/filter 传字符串），已修：_common.dict_of/str_or_none 形状守卫全路由接入，
26 例零 500，回归三例（1 提交）。③ 十万行压库——102,234 事件行下全部查询毫秒级
（深翻页 offset=99000 也 3.8ms），查询面可堪用。产物 out/soak/{mcp_call,nasty_client,
bulk_fill}.py + logs/mcp_agent.md + SOAK_REPORT 第三级补记。待拍板三项：MCP 补 terminate/
PROCEDO_SETUP 补 org 钩子/纯字面量取人部署期人数预演。

**宿主日志接入批（2026-11-21，内核日志面收口——「开发者自由引入自己的日志体系」落地；1 提交）**：
裁定=内核不设日志端口（死端口先例四批在前，日志端口无理由成为第五个），Python 生态标准答案是
stdlib logging 层级命名空间本身就是扩展点。① 统一命名纪律——全仓 logger 一律
`logging.getLogger(__name__)`（层级名＝模块全路径；修前 ops/fail_hooks 硬编码 "procedo"、
scheduler 硬编码 "procedo.jobs"、validator_deploy 用 __name__ 三处不一致）；包根 NullHandler
（`procedo/__init__`，logging HOWTO 库礼仪——宿主未配置时静默不警告；内核永不 basicConfig，
「要不要出声」的决定权留给宿主）。② Job 失败面接声——内部 timer（jobs/scheduler
._mark_failure）与 worker 汇报（engine/job_service.fail_job）两路径对称补 WARNING
（退避重试＋进入 dead-letter）；事件照发不变——「事件给程序、日志给运维的人」与
「日志只写排障信息不带业务载荷」两条边界明文化进 integration.md。③ **守卫测试在全量
套件下抓到真缺陷**：migrations/env.py 的 `fileConfig` 缺省 disable_existing_loggers=True
——同进程先 import procedo 再跑 Alembic 升级（CLI 编程式升级路径）会把整个 procedo
logger 命名空间静默禁用、引擎日志无声消失（全量顺序 test_alembic 先跑→日志测试收空；
单跑不触发，二分按退出码定位）；改显式 `disable_existing_loggers=False`＋静态回归钉子。
④ 守卫 `tests/test_logging_surface.py` 五例：NullHandler 存在 / env.py 钉子 / AST 扫描
getLogger 只准 `__name__` 字面量 / 宿主 handler 挂 "procedo" 收得到部署告警且
record.name＝模块全路径 / worker dead-letter 发声。⑤ integration.md 新节「接入你的
日志体系」：接管两方式（挂 procedo 命名空间 handler / 冒泡到 root）、按子系统调级、
等级纪律表（DEBUG 命令追踪 / WARNING 可恢复（锁重试·部署告警·Job 失败） /
ERROR 带堆栈（钩子失败·故障单记录失败））、structlog（ProcessorFormatter）与
loguru（InterceptHandler）互通配方及不直发的原因。**1303 测试全绿，五道门全过。**

**全仓 review 修复批（2026-11-23/24，13 提交 bca8be9→8e03bff 含升版 0.2.0；1318 全绿五道门全过，
CI 四 job 全绿；本条为 2026-12-26 补记）**：
① 四 P1——内存库并发命令互相提交/回滚半成品→`persistence/db.py` `_ConnectionGuard`
连接级串行化（RLock；**两个池深坑**：池 checkout 事件里抛错＝作废共享连接、`:memory:` 下次
拿到全新空库，守卫只阻塞不抛；GC/分离归还路径跳过 checkin 事件，锁释放须绑 checkin+reset
双事件）；run_virtual 失败留痕自锁→回滚后另起短命令补留痕；并发 deploy 冲突→409＋
`tests/test_rest_error_mapping.py` 24 错误类状态契约（导出集与期望表集合相等，新增错误类
不登记即红）；PG 冒烟夹具补 amount 变量声明。② P2/P3——GitHub Actions 三 job（gates.yml：
五道门+randomized 双 Python 3.11/3.12｜postgres service 跑 needs_postgres｜pip-audit）；依赖
升级清零已知漏洞；REST 错误兜底统一体+身份字段/布尔过滤形状守卫；needs_http 真服务器
冒烟；EngineConfig 构造期校验（history_level/时钟契约）+池参数透传+默认库警告；
on_event→lifespan；注释坐标清零。③ CI 首跑抓到 3.11 缺陷——celpy 每次构造 Environment
无条件 `sys.setrecursionlimit(2500)`，求值窗口改 max(当前,6000)+finally 恢复。
④ 升版 0.2.0（pyproject/锁文件/designer 同步）+应用元数据版本单源包根。

**jeecg miniflow 对拍批（2026-12-26，1 提交 b0c0768；1325 全绿五道门全过；本条为同日补记）**：
对拍 jeecg-lowcode-miniflow 的 build_flows.py（规格驱动批量建简流的脚本）——对方是「客户端
翻译+防雷层」（对方 API 的静默故障雷区：拼错键被白名单丢弃/显示名≠存储值/日期格式/部署
三阶段脱节），procedo 是引擎本体、这类失败结构性不存在。坐实唯一真缺口＝防御不对称：
表达式层（值写错）有全套静态检查，结构层（字段名写错）零检查——FlowNode extra="allow"
是有意保留（模板往返无损），节点字段拼错静默进扩展袋。修法＝validator 规则
`node.field.unknown` WARNING（不入 strict）：键∉本 kind spec 声明字段即点名，指路「改名或放
properties」；误报三道防线（registry-less builder 基类袋放行/未注册 kind 不叠加/examples
模板干净键守卫）。手册 03 同步。不值得借：通知节点（事件即通知面）/定时触发（调度域）/
postdeploy 补丁。

**gflow 对拍批（2026-12-26，对拍 rulego/gflow-engine 三轮+修复落地；7 提交 a44993b→b2d1221；
1390 全绿五道门全过）**：
报告 docs_research/gflow对拍分析-2026-12-26.md（本地留档）。方法三轮＝逐语义对比（结论
「无严重缺陷」）→拿对方防护清单反查（立刻挖出两缺陷）→给自己的结论挑错（更正五处）；
教训＝逐项对比只能发现「偏离自身设计」的错，对标 review 直接从防护清单反查开始。
**两个缺陷**：① 保留词可经四个运行时入口写进变量（发起参数/同意/驳回/等待节点回调载荷
全量合并），「同名变量优先」装配规则（setdefault）让其覆盖引擎注入事实——办理人夹带会签
计数可一人过两票会签；修法＝写入口共用闸 `definitions/contract.py::assert_no_reserved_keys /
check_variable_write`（五入口共用，清单单源 expr.catalog.reserved_identifiers，只查本次写入
键；外部改值原靠白名单间接拦八个→显式拒收）+映射目标名用保留词设计期 ERROR
`mapping.reserved_name`。② 撤回闸门对「下游已对外动作」失明（只认人工进展）：下游付款已
执行仍可撤回→二次付款；等待节点被回调唤醒后撤回→重新等待而原回调重发判重复，实例无
待办卡死；修法＝判据倒成白名单 `NodeBehavior.replay_safe`（start/end/branch/cc_task 声明，
新节点类型缺省拦；counts_as_progress 退役）；抄送定案放行（传阅件是只追加的通知，重做再
发一次、旧件保留，与驳回重报同模型；拦则等于有传阅就撤不了）。**三项借鉴**：多级上级取人词汇 manager_chain/manager_at（防环、层数非法＝技术故障）；
到期扫描排序次键 (run_at,id)+`tick(limit=)`+CLI `--limit`；发起人席位移交上级
`originator_to_manager`（与 auto_pass_originator 互斥、取不到上级＝技术故障，住
participants/seat_handoff.py）。
未做：执行标识（等自动重试）、动作前置拦截（先有消费方）、tick 返回失败计数（改公开返回
类型）。特性矩阵登记五项（套件层黑盒 tests/suite/test_boundary_guards.py）。两处行为变化：
等待节点全量合并的载荷顶层键撞保留词→拒收；自定义节点未声明 replay_safe→上游不可撤回。
范围变更已记《本期建设边界》backlog（2026-12-26 增补）。

**AI 集成技能批（2026-12-28，skills/procedo-integration/SKILL.md 落地；动机=用户重估
「插件化没意思」、梦想场景=AI 生成应用时把 procedo 引入当 BPM 引擎用）**：
先做冷启动对打（opencode 1.19.6 + deepseek-flash 经 lfans 网关，只给公开材料
README/manual/API/integration/examples，任务=报销审批 Web 应用）**一次通过**：约 8 分钟
交付、6/6 测试绿、e2e 证据含引擎路由审计、鉴权雷自行在应用层 403 拦掉、CEL 引号从示例
自学全对——「公开面 96 符号+手册+示例」的自查性是主要通过原因。真缺口仅三件且全是
「靠试」型：validate_definition 第二参 registry 必传 / 校验须带 expression_functions 否则
WARNING（靠告警文案指路自行解开）/ get_task 查无返回 None。SKILL.md 据此落地：装配配方
（deploy 幂等可每次启动执行）/定义 JSON 骨架/CEL 三铁律/available_actions 不自写状态机/
错误处理表/安全前置（actor==assignee 校验归应用）/jobs.start() 定时前提/验收闭环+收尾
清单/反模式——每条配方先 API 探针实证再落笔（新钉事实：同内容重复 deploy 幂等去重
identical_to、重启同库重开安全、deploy 非法定义 InvalidDefinition 硬拦带逐条清单、
裸名取人=发布期 ERROR 且消息列出保留词、JobService start/stop/tick 面、start_process
idempotency_key+reuse 三策略）；DoD=技能内装配代码与定义 JSON 原样抽出真跑大额报销
全链（校验 0 条→经理→会签两票→completed→route_audit 命中）。llms.txt 挂技能为
coding agent 首选入口+修两处过时表述（REST/MCP「推进中」→已可用、示例数 3→7）；
README 导航行加技能链接。产物存档 out/coldstart-2026-12-28/（本地）。
记录不修：examples/01_simple_approval.json 审批人 'u_manager'/'u_finance' 不在
examples/org.yaml——模板间人物不对齐（对打 AI 自造 org 绕开；随下批示例卫生批对齐）；
全量 pytest 终行统计被吞（exit 0、junitxml 1390 全绿权威，疑似某测试换走 stdout 未还——
单文件正常，随下个卫生批定位）。

**多智能体对打批（2026-12-28，AI 设计师冷启动+人物角色对打+脚本化异常矩阵；仓库代码
零改动，1 提交仅 AGENTS.md；产物 out/agents_battle/，FINDINGS.md 本地留档）**：
22 轮子智能体只经 REST/MCP 操作真实部署（uvicorn+SQLite+19 人 YAML 目录）。设计师智能体
从业务制度原文冷启动三轮部署 procurement_approval 1.1→2.1（major 判定、19 条破坏性规则）
+legal_review 子流程+timer_drill/serial_autopass/msg_start_flow；审批智能体走完 11 笔主单
（v1 两笔+v2 四档九笔：两圈驳回重报、候选池认领接力、协办/咨询/转办/撤回/撤票/加签/
预判、暂停恢复、取消终止级联、ERP 故障单五处置、法务子流程多实例、产品多实例、总监
会签委托席位与否决退回、CEO 终审、等待节点 publish/signal 命中）。脚本化部分：并发
竞态/幂等/撤回闸门/咨询拦截 35 项、部署负例 24 项、消息 23 项、Job worker 面 23 项、
不讲理客户端 26 例回归零 500、kill -9 重启在途存活、PROCEDO_SETUP 挂 handler 修根因
后 retry 恢复、真墙钟超时三档（催办→改派→自动通过）。终库 104 实例全终态；仓库账本
不变量逐实例 103/104（唯一不过＝assert_vote_ledger 对串行策略自动通过的计数口径不全，
属测试 oracle 缺口）。**三个真缺陷已复现、待拍板修法**：① 出口不可达兜底在投票命令
内抛错→触发票整笔回滚（任务回 ready、票数/已办/事件零留痕），故障单文案用回滚前
数字与持久态矛盾（engine/task_records.py advance_after_task）；② 发布通道
assert_valid(definition, node_registry) 不传 expression_functions/org_configured→
未注册函数、参数个数不符的定义 REST 与 MCP 两面 deploy 均 200，运行期才 500 并留孤儿
故障单（engine/repository_service.py deploy；同类 validate() 是传全的）；③ 加签
_add_countersigner 用表达式重解析的原始名单算 item_count→有委托（创建时去重）的会签
一加签 item_count 虚高（3→5，实际 4 人），全票/缺省出口永远差一票，四人全同意后
出口不可达挂起（engine/task_countersign_add.py；探针 probe_add_vote 对照/加签两例）。
设计待拍板：门槛达成时未投的加签人被系统代投通过（outcome=auto_pass、
reason=exit_reached——「特意加签请专业意见」的意图落空）。其余 11 条该修项与设计师
三轮冷启动摩擦 30 条见 FINDINGS.md / logs/builder.md（start 与 PATCH 变量闸门不对称、
available_actions 不反映咨询软挂起、REST 无故障单处置端点/MCP 无 terminate、孤儿
故障单仅 resume/retry 可关、skip 连带取消在办人工复核、超时自动通过记 agree 与策略
自动通过记 auto_pass 口径不一、Job 面只暴露 job_kind=worker 且纯 REST 部署下 jobs
三端点恒空、jobs/search 不带 result_payload、retry 不清 retry_count、claim/unclaim
只读 body.user、消息启动载荷缺键 500、预期内业务故障统一 500、deploy 响应无 WARNING
且无只校验端点）。终局五道门全绿（ruff check/format、mypy、lint-imports；pytest
junit 1390 通过、0 失败）。

**多智能体对打修复批（2026-12-28，对打 FINDINGS 三个真缺陷+一条设计定案；
3 提交 ae78b7a/02e5c48/b951782；HEAD 1404 全绿五道门全过）**：
① 出口不可达兜底与触发票同事务——修前守卫在投票命令内抛错致整笔回滚（投票人
500、任务回 ready、票与理由零留痕，故障单文案却用回滚前数字）；守卫拆
`engine/exit_guard.py`（task_records.py 守行数红线），有命令上下文时同事务挂起+
开故障单，无上下文/模拟实例保持抛错；处置口径成文（resolve skip 或 cancel/fail；
resume 对卡死节点不适用——恢复路径无上下文，守卫抛错命令回滚）。
② deploy 与 validate() 同入参——修前 `assert_valid(definition, node_registry)` 不传
表达式函数注册表与目录配置，未注册函数、参数个数不符的定义经 REST 与 MCP 的
deploy 均 200，运行期才挂起并留孤儿故障单；新增
`RepositoryValidationMixin.assert_deployable`（入参单源），「谓词误用取人位发布期
拦」自此在 deploy 面兑现；运行期闸门「须返回人或人列表」改由声明返回 users、
实际返回布尔的宿主函数继续覆盖；assert_valid 保留给不依赖引擎配置的结构级检查
（测试夹具体检、随机生成闸）。
③ 加签分母与可办名单同口径——修前 `_add_countersigner` 按表达式原始名单算
item_count，有委托的会签（创建时替换+去重）一加签分母虚高（3→5，实际 4 人），
全票/缺省出口永远差一票、全员同意后照样出口不可达；现时求出的基名单补创建同款
的委托替换（D3「加签时刻现时求值」保留，存下名单仍为原始人名、复活时再替换）；
`_delegation_replace` 转公开 `delegation_replace`。
④ 加签人与门槛设计定案（spec §5.1/手册 06/exit.bare_threshold 告警文案）：出口
公式说了算——全票/相对出口下加签人是必要票；绝对门槛下门槛达成时尚未投票的
加签人被自动通过归档（加签≠必审），要必审用相对式出口、只要意见用 consult。
spec 附录补第二十二轮。**并行会话共享索引事故（入档）**：b951782 与并行「动作
表」批的 bc26da2 在同一工作区几乎同时提交——对方 `git commit` 把本会话已
`git add` 的加签修复一并带走，本会话基于旧 HEAD 构造的提交又盖掉对方修复，对方
以 886caf7 补回；HEAD 内容正确（两边修复俱在），但 bc26da2/b951782/886caf7 三个
提交的说明与内容不对应（均未推送，是否整理待用户定）。纪律修订：并行会话在场
时**不往共享索引 add**——改用临时索引（GIT_INDEX_FILE）+ commit-tree + 带旧值
校验的 update-ref 提交；五道门在「只含本次暂存集」的临时工作树里跑。

**冷启动对打二跑批（2026-12-28，最新仓库+SKILL.md 复测；基于 64ce575）**：
opencode+deepseek-flash 只给公开材料（SKILL.md 被读 10 次、todo_center 参考实现
读 5 次）约 4 分钟建成报销审批 Web 应用——上轮三跤（validate_definition 少传
registry / ValidateIssue 无 .code / get_task None）0 复现、真实 WARNING 0 条、
收尾清单执行（git 提交+EVIDENCE.md）；唯一新缺口已修：
`validate_definition` 入参形状守卫——收 dict 等非 ProcessDefinition 时抛
`InvalidDefinitionData` 指路（「JSON 规格先 load_definition(spec, registry)；
已有 ProcessDefinition 别先 model_dump()」），不再漏规则层裸 AttributeError；
回归 tests/semantics/test_validator_input_shape.py 三例。两轮产物存档
out/coldstart-2026-12-28/（round1+round2）。

**目录划分+README 重写+复审批（2026-12-28 同日；接脚手架批）**：
按最新产品定位（AI 生成应用时引入 procedo 当 BPM；插件生态旧叙事退役、designer
源码分发）整理仓库并重写门面。① 目录：docs/product/agent-gateway-v1（被 engine-v1
收敛版取代的旧 PRD）归档至 archived/ 附取代说明；新增 docs/product/README.md（产品
文档地图：范围权威/设计稿/归档三层）与 examples/README.md（四类资产分类：模板/剧本/
参考应用/API demo/pilot）；模板文件零移动（tests 引用面 10×01/8×org 等，动=破坏测试网）。
② README 重写：头部换「AI 生成应用时代的 BPM 引擎」叙事，新增「给 AI coding agent」
主推节（SKILL/todo_center/自证闭环+冷启动实证，证据形态标注内部实测）、仓库目录地图；
清「插件生态」旧措辞（投影与插件层→投影与接入层、词汇插件→词汇扩展，含 API.md×4、
manual/README、designer/README 标题改「源码嵌入」）；llms.txt 整体重写为「AI 入口
优先」结构。③ review 三层（自己路径完整性脚本 62 引用全验 + 快速开始命令逐字实跑 +
独立复审代理全量实测）抓出并修复：**P0 真缺陷 `procedo graph` 直出 Mermaid 被 rich
当标记解析（cc_task 形状 [/"…"/] 即崩 MarkupError）→console.print(markup=False)+回归
测试**；P0 SKILL 候选池心智模型写反（assignees 配组引用→实为发布期错误，唯一合法位
candidate_groups）；P1×5=1416→1417/重复段/README JSON 片段缺 finance 节点（照抄即
发布失败）/pip 幻影分发（PyPI 无 procedo）/pilot 模板 6→5；P2=README PROCEDO_DB 行
改准（CLI 不读它用 --db，防静默写错库）+FAQ 补「CLI 旧 schema 先 alembic upgrade」+
下游四文件措辞对齐。复审代理实测确认：97 符号/45 事件/MCP19 工具名逐一/八 kind/
SKILL 错误表 8 异常可导入/四文档互链全通，结论「修完 P0P1 可发布」。
④ 冷启动对打二跑（终局 DoD，/tmp/procedo-coldstart2 + out/coldstart2-2026-12-28/）：
带 SKILL+todo_center 后约 5 分钟完成（首次 8 分钟）、Traceback 3→1、**git 提交收尾
这次完成**（首次断在这一步）、业务表逐字照抄蓝图（claim_no/instance_id UNIQUE）、
动作表守卫加码（动作不在 available_actions 集合即拒）、SKILL×14/todo_center×16 阅读。
1420 全绿五道门全过。

**REST 运维面收尾批（2026-12-28 晚，多智能体对打遗留清单分档后落地）**：
按最新定位（AI 当集成者、Python 进程内为主；REST 留给非 Python 宿主旁挂、MCP
冻结）把对打剩余 10 条该修项分三档，只修值得修的（用户令「该修的修掉」）：
① REST 补 `POST /v2/incidents/{id}/resolve`（五动作，词表路由层 422 收敛；此前只有
MCP 能处置故障单）与 `POST /v2/definitions/validate`（只校验不发布）；deploy 响应
新增 `warnings`（ERROR 照旧 422）——REST 发布通道此前看不到任何设计期/部署期告警。
校验口径单源 `RepositoryValidationMixin.pre_deploy_issues`（设计时 + 部署期 L3/L4，
与 deploy 事务内两道校验同入参同严格度）。
② `claim/unclaim` 认领人改读 `X-Procedo-Actor`（`body.user`/`body.actor` 兼容、
全缺 422 指路）——全站唯一两处不读身份头收口。
③ 测试账本 oracle 补策略自动通过：`assert_vote_ledger` 旧文案漏了创建时
`approve_count=len(skipped)`（归档行 outcome=auto_pass、事件 reason=strategy），
改「表决行 + 策略自动通过 − 撤票」；对打串行会签实例判例转绿
（tests/suite/test_ledger_strategy_auto_pass.py）。
④ **MCP 裁定：冻结 19 工具不再扩、不与 REST 合并**（2026-12-28 修复批修订：补 cancel/terminate → 21，与 REST 三面同构优先；其余仍冻结）——两者共享同一服务层
（procedo.api），协议（stdio JSON-RPC vs HTTP/ASGI）与进程模型不同，合并会让
依赖互相传染；工具描述补 skip 手术范围/孤儿故障单关闭路径/消息缺键口径/
deploy 先 validate_spec 四条边界。
⑤ 文档收口：手册 07/08、API.md、integration.md、SKILL.md、spec §12/§13 同步；
发起口与修改口闸门不对称成文（start 只过 input 契约）。**明确不做**（新方向下
不划算）：MCP terminate、Job 面四件、业务故障改 4xx、两种自动通过记法统一
（只修测试 oracle）。tests +11（REST 运维面 10 + 账本 1，均先红后绿）；
1431 全绿，五道门全过。

**全仓 review 批 0（2026-12-28 晚，五个 P0）**：六面并行 review + 主会话读码与
探针复核（报告 docs_research/全仓review-2026-12-28.md 本地留档；共 5 P0/29 P1/
30 P2），按严重度分批修，批 0 五条各自先红测试/探针后修、独立提交：
① `644b42e` 撤回只接受审批表决行——咨询/协办意见不可变票（修前咨询人撤回
意见行即可在主节点拿到 approval 待办、原审批人被 auto_pass；探针实证）；
② `3edf050` 命令内嵌套引擎调用复用外层事务（ContextVar 当前命令上下文）——
内存库 StaticPool 单连接下不再提前提交/回滚外层，模拟失败与宿主 handler 内
读公开 API 不再留半提交实例；故障单等「回滚后独立事务」路径语义不变；
③ `077e463` `/designer-demo` 的 JS 字面量转义 `<`/`>`/`&`——`</script>` 反射
XSS 收口（配定义目录时同源有文件写面）；
④ `1d79d66` 设计器发布门禁——`saveNow` 返回成败、发布前必须保存成功且来源必须
是 db（修前保存失败仍发旧草稿；本地来源保存只导出却发库中同 code 定义）；
⑤ `e0234d4` PG 夹具护栏——`PROCEDO_TEST_PG_URL` 库名不含 test 须显式
`PROCEDO_TEST_PG_RESET_SCHEMA=1`，否则拒绝运行（修前无条件 DROP SCHEMA public
CASCADE）。tests 1431→1440（+9，先红后绿）；五道门全过。P1/P2 按 review 报告
分批待修（内核语义边界 → 基础设施 → REST/MCP 契约 → 测试与 CI → 文档 → 卫生）。

**全仓 review 批 1（2026-12-28 深夜，内核语义边界六条）**：均先红测试后修、六个
独立提交（tests 1440→1447）：
① `1bd7cda` 协办收口按主任务链（root_task_id）——并签同令牌下他人发起的协办
不再被误归档 assist_cancel；
② `20edbe5` 模拟机器人每轮只办一个待办——会签出口 auto_pass 其余后，陈旧快照
id 不再被当停点（假卡死）；
③ `d767711` 部署期 L4 豁免展开型词汇参数——`users_with_role('eng_lead')` /
`users_in_org('d_eng')` 的角色/部门名不再当人查，strict 下推荐写法可发布；
④ `e85a6f6` 加签分母补发起人席位移交——与创建同管线（席位移交 → 委托替换），
`hand_off_originator_seat` 改收 start_user 显式参数；
⑤ `5f188b8` 撤回/驳回取消下游 `call_activity` 令牌时级联未完结子实例（整树
cancelled，子先父后；新增 `engine/token_children.py`，仅 withdraw/reject 两条
取消路径生效）；
⑥ `fd4a709` 多实例子流程空 subjects 在 completion 求值前短路——不再静默挂死。
spec 附录第二十五轮、边界 backlog 已登记。

**全仓 review 批 2（2026-12-28 深夜，基础设施四条；B11/B14 结构性挂账）**：
① `8bd04da` 目录读复用命令会话（新增 `persistence/session_scope` +
`directory/read_scope`）——手册推荐的「内存引擎 + DirectoryStore(engine.session_factory)」
装配不再启动即 LockConflictError；顺带兑现模拟实例不发 `variables_updated`；
② `60d6162` 只给 major 时取该分支最新 revision（修前 `start_process(major=1)`
跑 v1.0 而非 v1.2）；revision 单独指定改 422 语义错误；
③ `614692f` 已办按人查询改最近优先（补 id 次键）+ REST history 取
offset+limit+1 后切片——修前按人返回最旧 200 条且第二页不可达。
**挂账**：B11 连接守卫嵌套双释放（需显式租约重设计）与 B14 模拟虚拟时钟注入
`config.now`（需时钟上下文/驱动器结构改动）单列一批。tests 1447→1453，五道门全过。

**全仓 review 批 3（2026-12-28 深夜，REST/MCP 契约面八条）**：
① `6f55910` REST 契约面收尾——messages/search 按 offset 切片（修前第二页恒
第一页）；全部搜索 filter 与 publish/tasks 入参形状守卫（坏输入 422，`name=["m"]`
不再存成 `"['m']"`、`users="u2"` 不再静默空操作）；`reject` 支持 variables、
`complete` 非 dict variables 改 422；claim/unclaim 优先级与全站一致
（`body.actor` > 头 > `body.user`）；新增 `InstanceStateError`(409)——孤儿故障单
skip / 非 suspended resume 不再落 500；deploy target_major 形状守卫 + `_baseline`
改抛 DefinitionError；jobs/activate 同步写命令移 `run_in_threadpool`；
② `80463ce` MCP 同口径——`validate_spec` 改 `pre_deploy_issues`、deploy 附
`warnings`、`reject_task` 补 variables、resolve 动作词表、list 死档收窄；
③ `a6add9f` todo_center/SKILL——候选池查询补 `assignee=""`（他人已认领不再进
「我的待办」、本人不重复），金额非数值 422。tests 1453→1463，五道门全过。

**全仓 review 批 4（2026-12-28 深夜，测试与 CI）**：
① `23bf4f6` 测试有效性收紧——declared_hooks 断言路由真选中 big（原只断言
completed）；CEL 错误截断改单元级（原断言藏在 `if status==422` 里）；branch_reject
否决回退精确断言（原 `or []` 会把空待办卡死判绿）；simulation_clock 断言主任务+
咨询任务都在等；
② `e97147d` 迁移漂移真检测——alembic autogenerate `compare_metadata` 对 head
断言空差（原测试是当前 metadata 对当前 metadata 的自证循环）；旧库指引改
`stamp 0001_baseline` 后 `upgrade head`（直接 `stamp head` 会跳过 0002–0008 补列）；
③ `052a10d` CI 补 `needs_http` 真服务器 job 与 designer（`npm ci` + `npm run build`）
job——此前两档测试永不进 CI；
④ `148ae54` 版本多源守卫（designer package/lock 跟随 `procedo.__version__`；
版本元组比较单源 `tests/version_tuple.py`；README 1463）；
⑤ `f8e9e57`+`4d3e3a5` todo_center 惰性 app（import 不再建引擎）+ tmp_path 夹具 +
契约 5（`body.actor` 不可冒充登录身份）；
⑥ `c3b0525` 删除失效 gateway 迁移脚本 + 注释坐标清理（PG 时钟/audit 头/
designer 计划排练面注记）。tests 1463→1466，五道门全过。

**全仓 review 批 5（2026-12-28 深夜，文档收口）**：
① 操作指引：tick 示例改 `--db`（CLI 不读 `PROCEDO_DB`）；默认调度改为 REST
进程（设计器 web 缺省关且不连运行时库）；`PROCEDO_DB` 适用面 README/手册 11/12
三处统一；目录协议补第四方法 `is_member`（内核候选判定直接消费，只实现三方法
会 AttributeError）；手册 06 的 deadlines 改 dict 写法（`TaskDeadline` 不在
门面）；手册 07 的 simulate 隔离口径更新（落 simulated 行/virtual Job/controls
可兑现）；SKILL 设计器挂载 import 由包显式再导出收口；SKILL 变量声明补
`input.properties`；API.md 的 `fail_job` 参数名与 MCP 真实工具名修正；
② spec 自身漂移：事件 id 可排序串/`task_type` 补 consult/YAML→JSON/词汇六个/
`TaskNotAvailableError`/工作日历→自然分钟/`message_received` 三路先发/
`resolve_incident(incident_id, action, actor)`/C.5 冲突族改名；附录第二十九轮；
③ 产品文档：engine-v1 00/03 补 Agent 废止注记；designer-simulation-plan 补排练面
移除注记；product/README 状态与 scaffolding-plan 本地路径去承诺；README 的 MCP
定位（运行时面）与测试数。文档链接全量校验零断链。

**全仓 review 批 6（2026-12-28 深夜，守卫与账本）**：
① 投影守卫改 AST 并收紧——`from procedo import <子模块>` 不再整体放行（新增自检：
`from procedo import engine` 必红；docstring 示例不误伤；contrib 层内自引用与包根
取 `__version__` 保留）；
② kind 分支守卫扩单引号/字面量在左/`in (...)` 形态——引擎核心零 kind 分支铁律的
扫描面补齐；
③ wait 命中与候选认领两条确定性走查接入 `assert_instance_ledger`（账本覆盖向
新特性延伸）。tests 1466→1467，五道门全过。**批 6 明确未做（留专门批）**：B11
连接守卫租约重设计、B14 虚拟时钟注入 `config.now`、random_gen 词汇扩参
（candidate/consult/assist/加签/委托）、根目录 DB 残留的 conftest 隔离。

**修复后复查批（2026-12-28 深夜，全仓 review 批 0–6 落地后的复查；依据 `docs_research/全仓review-2026-12-28.md` 第十节）**：
四路复查（主会话探针 + 内核/传输/文档/测试）坐实 9 个缺陷、其中 3 个是修复批自己带出来的，
七提交 `e59b6e1`→`33f153d` 落地：
① **命令内再进引擎统一**（规则写进手册 10 与 integration）：R4 三个自开会话只读接口
（variables_of/waiting/list_messages）改走命令管线；R3 目录写加入当前命令事务
（`directory/read_scope.write_session` + `persistence/savepoint.py`——实证 pysqlite 传统
事务模式下「外层只读过」时 RELEASE SAVEPOINT 会提交整个事务，故存档点前按需补 BEGIN）；
R1 嵌套写命令＝独立原子单元（存档点执行，失败只回滚自己、事件缓冲截掉回滚区间、触及实例
在外层提交后以独立事务记故障单并挂起；**SQLite 特例**：外层尚未写过时的只读嵌套不开存档点——
否则读快照被钉住，WAL 下并发写者一提交，外层随后的写即 SQLITE_BUSY_SNAPSHOT，实证并发
同幂等键竞态 4 线程全挂）；R2 变量归因在嵌套边界分段结算（命令尾结算拆
`engine/command_tail.py`，ops.py 232 行）。
② **加签分母回归（K4-R）**：新建 `participants/roster.py`（求值→策略分流→席位移交，
创建与加签共用；resolver 298→220），分母按席位计数（自动通过席+委托替换去重后的待办席+
名单外已加签人数）——修前漏策略分流，与 auto_pass_participated/previous 组合时一票即全员出口。
③ **传输面守卫补全**：`tests/test_rest_input_guard_matrix.py`（92 字段/坏形状用例 + AST 完整性
守卫——路由新字段未进矩阵即红）修齐 signal/complete/jobs/transfer/definitions 五族裸 500 与
str() 静默强转（数字只收整数/数值、文本字段对象即 422）；MCP 同口径（`contrib/mcp/_args.py`
+ `tests/test_mcp_input_guard_matrix.py` + `call_tool_result` 非业务异常兜底 InternalError）；
`InstanceStateError` 上公开面（97→98）；instances/paged_tasks 降序次键改 id.desc() 同向。
④ **守卫与小项**：投影守卫认相对 import 与 importlib/`__import__`（自检两族用例）；
kind 分支守卫扩 `x.kind in <集合>`/match-case 且清单接注册表单源；CEL 截断阈值 1000→400；
`tests/conftest.py` 根目录 db 残留 fail-fast（`PROCEDO_TEST_ALLOW_ROOT_DB=1` 放行）。
⑤ 文档：手册 06/11/12 调度默认改事实（设计器 web 缺省关、REST 独立进程缺省开）、
integration 认领人优先级、SKILL 候选池写法、AGENTS 篇数、spec 附录第三十一轮。
**tests 1467→1660 全绿，五道门全过**；PG 冒烟 21 例、needs_http、randomized、
设计器构建、依赖审计同绿。

**修复后复查第二批（2026-12-28 深夜，用户「把问题都修掉」全量清账；十二提交
`e583ec5`→`52ee905`+收口）**：上一轮复查清单里的挂账与长尾全部落地：
① **MCP 三面同构（19→21）**：补 `cancel_instance`/`terminate_instance`（用户拍板
「当然要保持一致」——一致性优先于工具数冻结；实例组工具拆 tools_instances.py），
工具快照/矩阵/文档/AGENTS 冻结注记同步修订。
② **list_tasks 三过滤维**（spec §12 后置项兑现）：flow_code/priority/due_before
内核扩参 + REST/MCP/CLI 三面透传 + 守卫矩阵；顺带补 `UserTaskSpec.priority`
（0–100，此前只有字段与默认 50、无写入口——过滤器本会形同虚设）。
③ **PROCEDO_SETUP 第四钩子 org(db_file)**：DB 版目录 + 默认词汇进独立进程
（修前只有 YAML 一条路）；优先级 显式参数 > PROCEDO_ORG > setup.org。
④ **历史时刻与排序**：已办行/血缘行 created_at 改走 config.now；历史行 id 改引擎
可排序串（同事件 id 形）——冻结钟下 ORDER BY created_at,id 仍保插入序（全量套件
七个走查抓到 uuid 随机次键）；variable_history 补 id 次键。
⑤ **竞速收尾归因**：cancel_racing_arms 取命令上下文 write_actor（办理人／
system:timeout），无发起人才记 system。
⑥ **B11 内存库连接守卫重做**：RLock+checkin/reset 双事件 → 显式计数租约
（checkout 压栈、reset 弹栈——实测每次归还恰触发一次 reset、checkin 只在连接代理
引用计数归零时触发；记录 GC 时租约 __del__ 兜底）。
⑦ **B14 虚拟时钟接入 config.now**：ContextVar 感知的 now 包装（只在本上下文
生效，跨线程不串），simulate 与 scenario 两入口全程；推钟后新建定时器/审计时刻
按虚拟「现在」计。
⑧ **random_gen 词汇 8→13 类块**（候选/咨询/协办/加签/委托；120 迭代全绿，
200 种子覆盖计数确认真实生成）。
⑨ **设计器三点 + REST 响应模型**：readonly 审计面取最新发布版（无发布版回退草稿+徽标）、
样式全量作用域化到 .procedo-designer（守卫测试）、依赖改 peerDependencies；REST 补
response_model（contrib/rest/_responses.py，自由形状保持 dict 注明）。
⑩ **长尾**：trace_instance/events/task_history limit 参数化（缺省全量，修前 200
硬顶）；runtime.list_instances 并入 history.instances（薄别名）；start_on_message
声明按定义行缓存；_binary_op_count 口径修正（比较/三元计入、一元号不计，拆
expr/cel_guard.py）；演练台 withdraw 进词表 + --history-limit 可调。
⑪ **环境**：根目录 8 个 db 残留移到 /tmp 备份（不删）；conftest 启动守卫生效，
普通 uv run pytest 直接可跑。
**tests 1660→1702 全绿，五道门全过**；needs_http/needs_postgres/设计器构建/依赖审计/
短浸泡同绿。randomized 复验中偶发失败（10 个哈希种子 ×120 迭代挂 2 轮，单跑不复现），
当时未定性——根因与修复见下一条。

**终态收尾与撤回重建批（2026-12-28 深夜，随机套件稳定性排查逼出；2 提交 +
注释卫生 1 提交）**：
收口复验时随机动作风暴偶发失败（10 个哈希种子 ×120 迭代挂 2 轮、单跑不复现），
逐种子复现后最小化成 4 个确定性探针——是「实例落终态、取消 call_activity 令牌时
只处理了令牌本身」一个家族，非偶发噪音：
① **结束节点收尾**：进入即完成，但修前只有汇聚到 end 的竞速臂会被取消——两个分支
各通向不同结束节点时，先到的一支完成实例，另一支的令牌与就绪待办留在已完成的
实例上（手册成文契约「其余在途臂收尾取消」未兑现）→ EndBehavior 进入时先竞速收尾
（标签与事件序不变）、再统一取消实例内其余在途令牌（`Kernel.cancel_inflight_tokens`，
by=instance_completed，归因＝触发完成的办理人）。
② **终态后停路由**：修前节点同时连向 end 与人工节点时，end 先被激活、实例完成，
另一条出边照样激活出僵尸令牌 → route 逐边前与连线钩子后各判一次实例终态。
③ **子实例跟随结算**：修前只有撤回/驳回两条取消路径级联子实例——竞速落败臂、
管理员取消/挪动 call 节点、强制完成父实例都留下 running 子实例与就绪的子待办
（父终态⟹子终态不变量失守；原注释「各自已有专门语义」与实际不符）→
token_children 改按路径正表（另含竞速收尾/故障跳过/管理员取消挪动/实例完成收尾），
finish_instance 经 cascade_terminate 连带结算；多实例提前收工（暂停子不动）与
终止级联（整树）不改，避免双发终态事件。
④ **撤回并入**：同节点两票先后撤回各建一张令牌，顺序节点被劈成两路（随机风暴那次
的起点：滞留的一路触发「出口不可达」挂起→跳过→下游二次激活→实例完成残留活令牌）
→ 节点上已有撤回重建的在办令牌时并入（新增一席、名单同步；engine/withdraw_support.py，
下游闸门一并迁入守行数红线）。
⑤ **加签分母**：撤回重建的令牌以手动名单创建（名单＝撤回人），加签却按定义取人
重算分母——定义里的人不在令牌上，票永远凑不齐 → 手动名单建的令牌按自身名单计席位。
⑥ **撤回拒绝措辞**：暂停/挂起的实例上撤回，修前一律报「实例已结束，不可撤回」（风暴
日志里紧接着恢复就撤回成功，措辞与事实矛盾）→ 按状态如实提示「已暂停或挂起」。
回归 10 例（tests/semantics/test_terminal_closeout.py 7 + test_withdraw_rebuild.py 3，
全部先红后绿）；**tests 1702→1712 全绿，五道门全过**；随机套件 10 种子 ×120 迭代
全绿（修复前挂的种子 2/8 含在内）。排查教训：randomized 套件种子确定性
（BASE_SEED+offset），失败只在特定哈希种子下出现时，用 PYTHONHASHSEED 逐个跑即可
复现——「单跑绿」不等于偶发噪音。**顺带注释卫生**：当天多批修复把轮次号/日期戳/
spec 条款指针/复查项号带回了约 65 处内核注释，按既定口径「内核注释自含语义、零
文档坐标」清零（47 文件，逐文件 AST 比对确认只动注释与文档字符串；tests/ 不动）。

**产品改名批（2026-12-29，flowork→procedo；全量零兼容硬切；机械+叙事两提交）**：
公网撞名（GitHub flowork-os「AI 操作系统」组织语义贴邻）后改名 **procedo**（拉丁语
「我推进」，process/procession 的词根祖先——引擎核心动作「推进令牌」的本名）。
占用核查（GitHub/PyPI/npm 三栖）：GitHub 仅 0★ 死户、PyPI/npm 全空（GitHub 组织名
procedo 为 2021 年休眠壳不阻塞）；顺带发现「AI-agent 身份治理圈正成批抢注各方向
好词」（signet/chancery/wayleave/hodos 四例，与《组织授权层》愿景同战场）。全量
换绑：包目录 git mv（git 识别 rename）、2017 条 import、FloworkError→ProcedoError、
CLI 命令名、13 个 PROCEDO_* 环境变量、X-Procedo-Actor 头、默认库 procedo.db、
CloudEvents source procedo://（历史行按事实保留旧值不回填）、MCP server 名、日志根
命名空间、REQUIRES_PROCEDO_API、designer 全家（procedo-designer 包名/ProcedoDesigner/
mountProcedoDesigner/.procedo-designer CSS 前缀/lib 产物名，与 web/app.py 资产路径
同 commit 耦合）、skills/procedo-integration、PG 测试凭据。**不变**：wf_*/org_* 表名
与全部迁移（存量库零迁移）、docs/product/archived/** 历史档案冻结。版本 0.2.0→0.3.0
（pyproject/包根/designer 四处同步）。改名切换说明入 docs/integration.md；
GitHub 仓库改名与 PyPI 首发（procedo 0.3.0）随批执行。

**门面双语化+README 审阅批（2026-12-29，GitHub 描述与 README 对齐产品定位；用户要求中英文齐备）**：
审阅结论——GitHub 描述停在插件生态旧叙事（「插件化扩展…分支条件函数」：条件早已 CEL 单轨、且无英文）；
全仓零英文门面（README/llms.txt/PyPI 页全中文）；README 一天之内漂移三处（公开面 97→98 符号、MCP 自称
21 个工具但清单只列 19 个、测试数 1467 对 1712）；两处快速开始照抄即败——REST 节漏「先部署定义」
（修前起服务即 curl 报 DefinitionNotPublishedError，补 `deploy --db` 后 200）、嵌入式片段依赖仓库内
examples 路径（pip 用户无此目录）。落地：① README 拆为英文 `README.md`（默认——PyPI/GitHub 面向全球）
+ `README.zh-CN.md`，顶部互链、30 个标题逐一同构；两版同修上述漏步/清单/数字，嵌入式快速开始改内联
定义（脱离仓库实测到 completed）、「挂进宿主 FastAPI」片段补自包含（39 条 /v2 路由实测挂上）、定义
示例补全 8 条连线（照抄可部署）；新增「为什么是 procedo」（JSON+CEL 非 BPMN XML／指路型错误／
available_actions／决定留痕／发布前自证）与「边界：它不做什么」（不做鉴权／非 BPMN／无终端 UI／
无 webhook 推送／扩展点只讲 Python）；「状态与路线」改写为「项目状态」（0.3.0 预 1.0＋「还没有」清单）；
去内部编号（R1–R4）与竞品名；架构图按显示宽度对齐（原中文框内行 61–62 列溢出 58 列边框）。
② `tests/test_readme_facts.py` 守卫 14 例：MCP 工具数与清单／领域事件数／公开面符号数／内置节点表
对照代码，README·llms.txt 相对链接与页内锚点，jsonc 示例可部署，两版标题同构；红验证＝同一套检查
打旧 README 抓出 97≠98 与漏两工具。③ PyPI 元数据（下次发版生效）：description 去「token-based／
pluggable」改定位句、10 个分类（对官方 trove 清单核验）／13 个关键词／五个项目链接——**TOML 坑**：
`[project.urls]` 表头一开，后面的 `dependencies` 会被归到它名下，子表必须放在 `[project]` 全部键之后。
④ llms.txt 加英文导语与「Language / 语言」节；integration.md 三处「插件位」→「官方接入面」。
**对外动作未执行、待用户确认**：GitHub 描述／主题标签增补／推送／发 0.3.1 刷新
PyPI 页。**用户裁定（同日）**：一行描述须明确「这是一个 Skill，帮开发者生成流程」——引擎是底座
不是主角；首版「引擎优先」候选被退回，描述候选改 Skill 优先双语 319 字符，README 首屏（标题句＋
「它是什么」首句）、llms.txt 导语、pyproject description 同步对齐（第二提交）。1726 测试全绿，
五道门全过。

**Skill「从需求到流程」节落地批（2026-12-29，用户看过 Skill 优先后令「你来帮我写吧」——补 Skill 缺的
「一句话需求 → 定义」配方）**：动机＝文案先说 Skill，Skill 原有章节却全是「把引擎接进来」的配方。
`skills/procedo-integration/SKILL.md` 新增「从需求到流程：一句话 → 定义 JSON」三步：①需求里的说法
→落到哪个字段的对照表＋「没说但必须问清的三件事」（分流否则走哪／驳回到哪／会签几票算过）；
②照骨架拼装——一句采购需求落位成零配置可发布的定义（提交／经理两级超时／金额分流兜底边／两人
会签任一人驳回退回／传阅）；③每条路一份场景脚本（`procedo scenario run --deploy`）＋覆盖照明指路
未测节点＋`simulate(spec=草稿)` 先于发布；「生成流程最常见的错法」六行；frontmatter description 与
开篇导语改 Skill 优先，验收闭环第 3 步由「模拟试跑（可选）」改为「场景回归全绿才算过」。
**全部先实跑再落笔，三个实测发现入文**：分流出边全带条件没兜底边——发布只给
`branch.first_match.all_conditional` 警告，金额落缝隙的单经理点同意即 RouteError、实例挂起＋故障单；
会签不写 `disapprove_exit`——分裂票「出口不可达」挂起，发布期零提示；「任一人驳回」写 `> 0`／`>= 1`
触发 `exit.bare_threshold`（裸数字门槛 lint），`!= 0` 不触发且可读（Skill 旧例的 `* 2 > 0` 只是躲过
lint）。配套 `tests/test_skill_recipes.py` 守卫 12 例——Skill 开篇「每条配方经实跑验证」此前只靠人工
探针，现钉：Skill 内全部 json 块合法／示例零告警可发布／Skill 内场景脚本全绿／其余四路全绿／五路
合起来覆盖全部节点与连线／文档写的命令行用法退出码 0／三条错法后果如实。顺带补「任务动作」节一条
实测告诫——**引擎观察，未修**：实例挂起或暂停后待办的 `available_actions` 仍非空、引擎一律拒办
（动作表不反映实例级冻结，应用须另看实例状态；测试按现状钉住，将来引擎修了会红并提示改 Skill）。
五条场景路径命令行实跑全绿（小额 6/7 覆盖、大额 7/7、驳回重报 7/7、会签驳回、超时改派）；
1738 测试全绿，五道门全过。**冷启动检验（同日，子代理只准读 SKILL.md、只准用其写到的命令行）**：
一句新需求（出差申请：直属经理审批、超 1 万两人会签过半、任一级驳回归员工、2 天提醒、传阅）
→ 定义＋五份场景脚本，`validate` 零警告零错误、六次实跑零报错、五路全绿且合起来节点与连线全覆盖，
两个最易犯的错（无兜底边／会签分裂票）都照 Skill 提前避开。其指出七处「靠猜或靠 --help」
全部补进 Skill（第二提交）：断言六型的具体写法此前只给了四型（`route`／`visited` 补全为表）；
`procedo validate` 命令行此前未提（只写了 Python API）；`scenario run` 的 `--db`（缺省当前目录
`procedo.db`）与 `-v` 未写；「脚本走完实例仍在 running 也算通过」未明说；`notify` 类超时无断言可证、
证据是输出的「⚠ 虚拟时钟兑现 … strategy=notify」一行。**顺带实测**：CLI `validate` 有警告时退出码
也是 1（不只错误）；**观察未修**：`validate` 对从未发布的模板也显示「v1.1」（取的是定义文件里的
版本字段缺省值，易被误读成已发布版本）。守卫相应 +2 例（validate 退出码、非终态收尾）并给 CLI
用例补 `-v` 断言。1740 测试全绿，五道门全过。

**README「典型场景」节（2026-12-29，用户点题：AI coding 出来的应用在企业落地或正式上线仍要留痕
与审批，本仓库让应用快速接入专业级 BPM 引擎）**：两版 README 在「它是什么」与「为什么是 procedo」
之间新增五个场景——首位即用户点题（手写的 status 字段经不起审计；把 Skill 交给 agent，留下的是
专业级引擎：会签／驳回重报／多级超时／全程留痕），其余四个＝审批逻辑散落代码的存量应用、合规审计
要证据、制度变化流程跟着变、非 Python（Node／低代码）应用经 REST 旁挂。**措辞如实**：REST 面的审计
数据只写已办与事件（选路留痕仅 Python 面与设计器，REST 无该端点，已核对路由表）；证据「通过接口
取出来」不承诺导出功能。场景承诺实测：金额门槛 5000→10000 发新版（v1.2、非破坏）后，旧版发起的
在跑单照旧走财务、新版发起的才走知会，选路留痕 `route->notify`。**GitHub 描述定稿（同日，用户
选定精简版）**：「为你的应用装上流程引擎——一个 Skill：把审批需求告诉 AI 编码助手，它生成流程、
接进应用、验证跑通。 · Put a workflow engine in your app — an agent skill that generates, wires in
and verifies your approval flows.」（166 字符；引擎句按用户质疑删去——开头已含「流程引擎」）。
README 两版首屏标题句、llms.txt 导语、pyproject description 同步成同一开头（第七提交）；随后
`gh repo edit` 更新描述并增补主题 embeddable／audit-trail／human-in-the-loop／workflow-automation／
coding-agent（`bpmn` 保留为搜索词），七提交推送。PyPI 页要等发 0.3.1 才吃到英文 README 与新
元数据（未发）。README／Skill 守卫通过。

**两条挂账观察修复批（2026-12-29，用户「都做掉吧」＝修观察+发 0.3.1；行为变化已记《本期建设边界》
backlog 附录）**：① **动作表反映实例冻结**——实例暂停/挂起后待办 `available_actions` 照列 complete
等七个动作而入口守卫（`_assert_operable`）拒绝一切动作，照表渲染按钮的应用会让用户点到必报错的
按钮；修法＝`allowed_actions` 增 `instance_state` 参（冻结态→空集，与守卫同判据、同用
`FROZEN_INSTANCE_STATES` 常量），查询面接线：`get_task` 单查实例态、`list_tasks` 批量一次查询防
N+1（`_instance_state_of`/`_instance_states_of` 两助手住 TaskOpsMixin——`task_service.py` 首版接线
顶破 300 行红线 305，抽助手后 294）；查询面（Python/REST/MCP 三面同构）生效，办理类命令不动
（冻结实例上先被守卫拒、到不了出 TaskInfo 的位置）。红→绿：`tests/semantics/test_action_table_freeze.py`
四例（运行对照/暂停空集/恢复回归/挂起空集）；Skill「任务动作」告诫改写（空集语义）、Skill 守卫
相应断言翻转、手册 06/07 两处、`TaskInfo` 字段注释同步。**执行教训**：新测试文件里模块级
`logging.disable(CRITICAL)` 会全局禁日志毒化全量套件里后面的日志测试（test_logging_surface 收空，
单跑不触发）——已删，测试不必静音引擎。② **`validate` 成功行去版本**——对从未发布的模板也显示
「v1.1」（定义文件版本字段缺省值）易误读成已发布版本；改为「✓ xxx 校验通过」（validate 不碰库，
版本判定归 deploy）。**0.3.1 发版随批**：版本四处同步（pyproject/包根/designer 包与锁、uv.lock 随动）、GitHub
release `v0.3.1`（双语文案）触发 publish 工作流（2m51s 成功）。**发布后验证（实测）**：PyPI 页
0.3.1、summary 换英文定位句、10 分类/13 关键词/5 项目链接齐、页面渲染英文 README；干净 venv
`pip install procedo==0.3.1`（显式 `--index-url https://pypi.org/simple/`——本机 pip.conf 指镜像源、
Simple 索引传播滞后数分钟，JSON API 先行）跑通 deploy→办理→completed 且冻结语义在发布包内生效
（暂停后动作表 `[]`）。**环境知识点**：PyPI JSON API 先于 /simple/ 索引更新，自动化等发布
应盯后者。

**PyPI README 链接修复批（2026-12-29 同日，用户「改了吧」＝连页面一起修；发 0.3.2 落地）**：
0.3.1 发布后确认 PyPI 渲染项目描述不改写相对链接——README 里的 docs/…、skills/… 在 PyPI 页
全是死链（0.3.0 起就有）。修法＝`scripts/pypi_readme.py`（相对链接→GitHub blob 绝对地址；
锚点/外链不动；围栏代码块豁免；幂等）＋ publish 工作流在 `uv build` 前原位执行——**发布物
专用**：CI 工作树改完即弃，仓库 README 保持相对链接（GitHub 渲染需要相对路径）。守卫
`tests/test_pypi_readme.py` 七例（改写规则/锚点保留/幂等/代码块豁免/真实 README 改写后零残留/
工作流接线不被移除）；真实 README 演练＝22 行改写、围栏外零残留。0.3.2 版本五处同步后走
同一发布链（release 触发 publish → PyPI 页验证，结果随批验证后如实）。

**0.3.2 发布结果补记（同日稍晚）**：publish 运行按 tag 过滤盯（`headBranch=="v0.3.2"`，修前会
抓到旧运行）；PyPI 页实测＝0.3.2、围栏外相对链接残留 0、GitHub 绝对链接 25 条、页内锚点保留。
**环境知识点修正**：PyPI 的 JSON API 与 /simple/ 索引各自独立缓存、先后不定（0.3.1 时 JSON 先行、
0.3.2 时 simple 先行）——自动化等发布应轮询 /simple/（安装走它）再验 JSON。

**同步调用 + 流程响应契约批（2026-12-30，飞书 aPaaS 对拍第一项；用户裁定「这个要做」；设计=
docs/product/kernel-v2/sync-invocation-design.md；范围变更已记《本期建设边界》backlog 附录）**：
对拍飞书 aPaaS「流程」手册后的落地——「AI 生成应用」最自然的调用方式是「调一下拿结果」，此前发起
只返回实例 ID。① **定义层**：顶层 `invocation`（auto 缺省/sync/async——sync 是承诺：含 user_task/
wait 设计期 ERROR、子流程可同步性部署期核验；async 拒绝同步请求；auto 存量零影响）+ `response`
（`mappings` 字段→CEL 结束时刻按实例上下文求值、`data_schema` 可选、默认 code/message 字面量）；
结束节点 `outcome`（success/failure 业务结果）/`response_code`/`response_message`。② **结果信封**
`FlowResult{outcome, code, message, data}` 落 `wf_process_instance.result`（迁移 0010）：EndBehavior
先求值再 complete_instance，后者对未写入的 completed（管理员强制完成）按流程级默认补算——
**completed 恒有 result**，cancelled/terminated 为 NULL；`process_completed` 载荷带 result。③ **同步
不等待不开线程**：启动命令同步跑到静止，`start_process_result` 同一事务读回 `InstanceResult
{instance_id, state, result}`（`start_process` 公开签名不变、内部成薄壳）；async 声明的同步请求在
建实例之前抛 `InvocationNotSupportedError`（422）。④ **业务失败与引擎 failed 分开**：outcome=
failure 只进信封、实例恒 completed（业务被拒不触发告警）。⑤ **校验**：新位点 `response` 进全位点单轨
（`response.formula.invalid`/`variable.unknown`/`task_unavailable`；node()/prev_task 位点放开）；
`invocation.sync.blocking_node` ERROR、`invocation.sync.subprocess` WARNING；部署期
`check_sync_subprocesses`（住 validator_response.py，validator_deploy 调用）——子流程 async/含阻塞
节点 ERROR 拦发布、未发布 WARNING；坏 data_schema ERROR。⑥ **版本判定 R5/R6**：改只接异步、删响应
输出字段/收紧响应 schema＝破坏（major）；semantic_diff 列出 invocation/response 变化。⑦ **三面**：
REST `body.sync=true`（跑完 200 / 仍在跑 202，缺省形状不变）+ `GET /v2/instances/{id}/result`；
MCP `start_instance` 增 `sync`、`query_instance` 增 `result`（工具数冻结 21 不变）；CLI `instance start
--sync`（仍在跑退出码 2）/`instance result`。⑧ **设计器**：流程设置新增「调用方式」「响应契约」两节
（折叠节/JSON 映射框抽 SectionKit 共用）；结束节点新增「响应」分组且 **end 不再单例**（调色板
「结束(成功)」「结束(失败)」两预设，一个终点不留由 structure.end.missing 兜底）。⑨ 公开面 +4
（FlowResponse/FlowResult/InstanceResult/InvocationNotSupportedError，API_VERSION 1.1→1.2）；README
符号数 98→102；守卫同步（REST 路由快照 +1、错误映射表 +1、目录位点快照、MCP/REST 入参守卫矩阵各 +1、
Alembic 元数据对比）。**发现未动**：`CallActivitySpec.is_synchronous` 引擎零消费（设计器可勾、运行期
恒等待子实例结算）——与本批正交，记 backlog。测试：semantics/test_flow_result.py 10 例 +
test_rest_sync_invoke.py 4 例 + test_sync_invoke_projections.py 5 例。**1772 全绿（randomized 3 例
另跑全绿），五道门全过。**

**变量赋值节点 + 流程内出错处理批（2026-12-30，飞书 aPaaS 对拍第二、三项；用户裁定「这两个也给干掉吧」；
设计=docs/product/kernel-v2/assign-and-error-handling-design.md；范围变更已记《本期建设边界》backlog
增补三）**：① **`assign` 第九种内置节点**：进入即按 `mappings`（变量名 → CEL 值表达式）求值写入实例
变量、随即完成（`tasks/assign.py`；replay_safe、模拟真实执行不 stub）；求值结果经 `_native` 归一为原生
JSON 类型（**celpy 的 IntType/MapType 是原生类型子类——进了变量字典，`IntType(1) == None` 直接
TypeError，变量血缘结算比对新键旧值时踩中**）；写入口＝节点输出边界；写方 `node_assign` 进血缘
（`command_tail.variable_write_source` 分段结算，与嵌套命令边界同一套）。② **`on_error`**（仅
service_task/call_activity——其它节点的失败是图纸缺陷，`on_error.kind_unsupported` ERROR）：fail 缺省
不变 / continue＝出错段回滚后照常完结走普通出边 / route＝走出错连线（`SequenceFlow.trigger="error"`，
按声明顺序 `error.code`/`error.message` 分流、无条件兜底、**无一命中＝未接住**）。进入段（声明式
on_enter + 行为 on_enter）在存档点内执行（`engine/error_handling.py`）；回滚后**命令级缓冲复原**四处
（kernel.events 截断 / instances_touched 复原 / variable_before 复原 / deferred_incidents 截断——存档点
只管行不管 Python 态；三处逐条红绿验证：关掉即出现事件泄漏、孤儿故障单、反向血缘行）；处置出口挂
内核 `error_exits`（令牌 id → ErrorExit），`_maybe_complete` 跳过完成判定、`_finish_and_route` **不走
on_exit**（节点没做成）并按模式换路由覆写；`error_mappings` 处置时刻写入（写方 `node_error_mapping`）；
落 `node_error_handled` 事件（枚举 45→46）+ 路由决策行 `mode=on_error`（快照带 error）；`NodeError(code,
message)` 上公开面。call_activity 只覆盖子流程启动命令内失败。③ **普通路由不见出错连线**：
`ProcessDefinition.normal_outgoing`（基类/分支/等待三处 get_outgoing、anticipate、dry-run、incident_skip
改用它）；图遍历仍当普通边。④ **词汇/校验**：`error` 第 11 个保留标识符（仅出错连线条件位与
error_mappings 位）；新位点 assign/error_condition/error_mapping 进全位点单轨；规则组五
`validator_error_handling.py`（六 ERROR + 两 WARNING）。⑤ **模拟故障注入**：桩 `{"$error": {code,
message}}`（`simulation_fault.py`；call_activity＝子流程启动失败不建子实例）与真实 handler 抛错同路；
`SimulationReport.errors_handled`；注入到未声明 on_error 的节点 → `SimulationFaultError`（422，
`simulation_start` 包装）；设计器完整模拟 Tab 不加桩框（沿用「决策/桩/时钟归场景脚本」裁定）——场景脚本
`controls.stubs` + 选路断言验兜底。⑥ **设计器**：赋值节点（calculator 图标）、连线「出错连线」开关
（红色虚线、词汇位点切 error_condition、默认边互斥）、服务任务/子流程「出错处理」分组、模拟报告
「被接住的出错」；浏览器实测四项通过。⑦ 公开面 +2（NodeError/SimulationFaultError，API_VERSION
1.2→1.3，104 符号）；README 事实同步（46 事件 / 九种节点 / 104 符号）。**顺带修两个既有缺陷**：
映射右侧 CEL 字面量 `true/false/null` 被「裸标识符缺键」捷径求成 None（流程响应 + 子流程输入/输出
映射三处，`mapping_values.missing_bare` 收口）；Skill 同步调用示例 `credit_check` 缺变量声明照抄发不了
（补声明 + 守卫「Skill 每份完整流程示例零告警可发布」）。**随批发现未动**（记 backlog）：**CEL 整型与
浮点混算不通**——这是 CEL 语言规范本身（整数与小数不自动转换，须显式 `double(amount)`），cel-python 照此
实现：`amount * 0.5`/`amount + 0.5`/`amount > 1.5` 运行期「no matching overload」＝技术故障；cel-python
自己另有一处静默错误——`amount / 2.0` 不报错却按整数除法算。设计期不查类型所以发布能过、跑到才炸，
对 AI 生成流程是高频坑（方向三选一待拍板：表达式层数值提升 / 设计期 WARNING / 仅文档+Skill 提示）。**操作事故入档**：批量改文件脚本里手滑 `write_text(t, t)`
（内容当编码）——`open('w')` 先截断再报未知编码，kernel.py 被清空；已提交文件 `git checkout` 恢复后
重套改动，零损失；教训＝改文件走 Edit 工具，脚本只做单行替换且断言先行。测试：semantics/
test_assign_node.py 9 例 + test_error_handling.py 14 例 + suite test_assign.py / test_error_branch.py +
test_skill_recipes.py 2 例。**1829 全绿（randomized 3 例另跑全绿），五道门全过。**

**CEL 数值提升批（2026-12-30，用户「开干」——上一条「随批发现未动」的落地）**：整数与小数可以直接混算。
问题＝CEL 规范把 int 与 double 当两种类型、不自动转换（`amount * 0.5` / `amount > 1.5` 运行期「no matching
overload」＝技术故障；设计期不做类型推断，发布能过、跑到才炸），cel-python 另有两处静默算错（`amount / 2.0`
按整数除法得 10、`amount % 0.5` 得 0）。做法＝cel-python 把每个运算符实现成可覆盖的具名函数（`base_functions`），
新模块 `expr/numeric_ops.py` 给出「先提升、再调原生」的版本，并入唯一求值入口 `expr.cel._evaluate` 的函数表
（宿主同名函数优先）——不动库内部，Python 调用/设计器试算/模拟试跑同一入口。覆盖：算术五个 + 比较四个 +
相等两个（`21 == 21.0` 为真）+ `in`（数值 ∈ 全数值列表；列表含非数值元素不接管）。**两条「宁可报错」定案**：
小数除以零一律报错（cel-python 对 `0.5 / 0.0` 给 inf——提升后同一个公式不能因为变量今天是整数还是小数，
一个报错、一个算出无穷大）；小数取余报错。整数之间零变化（`amount / 2` 仍是整数除法）。测试
`tests/expr/test_numeric_promotion.py` 103 例：混算矩阵 + **与原生 cel-python 逐条对照**（几十条不涉混算的公式，
结果或报错必须一致——对照测试当场抓到我把 `21.0 in [21]` 归错组）+ 该报错的仍报错 + 端到端（赋值节点 +
条件路由）+ cel-python 升级守卫（目标运算符全在覆盖表内，改名即红灯）；红绿验证（入口摘掉即红）。公开面
零变化（内部模块）；spec §4.3 + 附录第三十六轮；手册 05 新增小节；Skill 加第 4 条铁律、示例改
`amount * 0.8`（`tests/test_skill_recipes.py` 实跑钉住）、保留标识符清单补漏 `error`。**默认套件 1906 全绿
（randomized 3 例另跑全绿），五道门全过。**

**多实例子流程按数据展开批（2026-12-30，飞书 aPaaS 对拍第四项收官；用户「继续」）**：`call_activity.multi_instance`
加 `items`（CEL 表达式列表，每个须返回数组、按书写顺序拼接，与 `subjects` 二选一）——「清单长度不固定、
每条都要走同一套步骤（可含审批/等待）、每条单独追踪」不再需要在服务节点里写 for 循环。输入映射按子求值时
注入 `item`（当前这一条）与 `index`（序号，从 0 起、与 collect 下标一致），子流程审批人可写 `asset.keeper`；
展开/汇聚/聚合（parent_index 记序、null 占位、completion 三计数）原样复用；数据不去重；空数组＝节点立即
完成；条数上限复用 `max_participants`（拒绝不截断）；求值错/非数组＝技术故障（首节点整笔回滚，隔步挂起+
故障单）。**词汇**：`item`/`index` 入 catalog（保留标识符 11→13，位点仅 mapping_input）；按人注入 `subject`、
按数据注入 `item`/`index`，交叉引用设计期 ERROR（`expression.subject_without_mi` / `expression.item_without_items`）；
items 表达式走新位点 `mi_items`（规则组 `call_mi.items.*`，引用按子注入词即错）；规则 `call_mi.subjects_empty`
退役 → `call_mi.source_missing` / `call_mi.source_conflict`。**顺带三件**：① 变量声明类型补 `object`
（「当前这一条」多为 JSON 对象；searchable 仍仅 string/number/boolean，设计器下拉/样例/默认值同步）；② **修
既有缺陷**——展开原「建一个、激活一个」，子流程不含人工节点时首个完成的子会立刻唤醒父节点做汇聚判定、兄弟行
还没建，父节点被判「全员结算」、聚合只剩第一条（按人/按数据都有；改「先建全部行、再逐个激活」，展开逻辑独立
`engine/subprocess_fanout.py`，两模式各一条回归、红绿验证）；③ Mermaid 导出遇多实例子流程节点 AttributeError
（标注只认会签 `mode`）。另：子流程映射结果统一归一原生 JSON 类型（`_mapping_values`，与赋值/出错处置/响应
映射同口径）。测试：`tests/semantics/test_mi_items.py` 21 例（离职交接端到端/乱序确认/空数组/不去重/多表达式
拼接/失败位 null/非数组与求值错两形态/上限/模拟/词汇与位点交叉校验/自动完成回归）+ `tests/suite/test_mi_items.py`
（覆盖矩阵 `subprocess.mi_items`）+ Skill 新增「清单每条都要走一遍」节（父+子两示例零告警可发布、实跑钉住）+
Mermaid 回归。公开面零变化；文档：spec §2.5/§4.2/C.4 + 附录第三十七轮、设计稿 multi-instance-call-design.md、
手册 03/05/07/08、SKILL、README 双语。**默认套件 1935 全绿（randomized 3 例另跑全绿），五道门全过。**

**0.4.0 发布结果补记（同日）**：四笔功能提交（400adee/62265d6/da51568/003bb87）+ 版本提交 1b0e409 推 main、
tag v0.4.0 → GitHub Release 0.4.0 触发 publish 工作流（test job + OIDC 发布双绿；gates CI 同 commit 亦绿）。
PyPI 页实测＝0.4.0：围栏外相对链接残留 0、GitHub 绝对链接 25 条、`<picture>` 块已剥（头像盘在位）；
**本次 JSON API 先行、/simple/ 后行**（与 0.3.2 恰好相反——再次印证两端点缓存独立，自动化等发布应轮询
/simple/）；干净 venv 实装 `procedo==0.4.0` 冒烟通过（数值混算 21*0.5=10.5、赋值节点 100*0.8=80.0）。

**节点行为契约与撤回语义重构批（2026-12-30，方案=docs/product/kernel-v2/behavior-withdraw-redesign.md v3，
spec 附录第三十八轮；用户逐题拍板 D1–D8 后实施）**：
① 废「下游进展闸门」与串行禁撤，`replay_safe` 标 deprecated 不再拦截撤回——撤回是流程非直线路径
（下游已完结节点重走重跑、变量不回滚、外部副作用可能重复；宿主负责谁有权撤，官方推荐 outbox 消费者幂等补偿，
也允许 `on_withdraw` 直连外部系统但 best-effort）。② 严格定义撤回＝本人收回本人 `approval + agree`（一票一撤），
不支持撤回 reject 和系统节点单独撤回；**追加** `outcome="withdrawn"` 历史行不改原 agree，`vote_criteria()` 加
「无同 task_id withdrawn 行」排除已撤票（prev_task/复活名单等自动生效），一票一撤守卫改查历史表而非扫 outbox。
③ `NodeBehavior` 增 `on_withdraw(ctx, reason)`（源 `source_withdrawn`、受影响下游 `upstream_withdrawn`，
默认空实现、不得改路由）与 `plan_withdraw_rebuild(ctx, *, actor) -> WithdrawRebuildPlan`（冻结数据类，
`mode="default"/"serial_suffix"`，引擎只读 mode 不按 kind 分支）；`performs_external_work=True` 未覆写
`on_withdraw` 注册时按行为类去重 WARNING。④ 钩子隔离器 `engine/withdraw_hooks.py`：每次调用独立 `savepoint`，
失败回滚保存点并同步截断 `ctx.events`/`ctx.deferred_incidents`、恢复写归因与 variable_before、`session.expire_all()`，
**不回滚撤回本体**——照常取消下游并重建源节点，另落 `node_withdrawal_failed` 事件；模拟实例跳过 `on_withdraw`。
新增领域事件 `node_withdrawn`（effect=source/cancelled/completed 只述当前事实）与 `node_withdrawal_failed`（46→48）。
⑤ 串行会签后缀重建：`wf_token.serial_roster` JSON 列（Alembic `0011_token_serial_roster`；`on_enter` 存 todo，
转办 `replace_serial_seat`、加签 `append_serial_seats` 同步维护，存量 NULL 按已办历史惰性回填），撤回取消源令牌后
新建令牌按 `roster[index:]` 从撤回人起后缀依次重办；`tasks/serial_roster.py` 承载。⑥ 等待节点防重按轮次作废：
受影响令牌（含旧 matched）订阅行置 `superseded` 留痕不删，`publish_message` 与 `correlate_message` 的 message_id
防重均排除 `superseded`（正常 matched 仍防重、消息启动定格不受影响）。⑦ 手册 06/10/12、API.md、spec §5.1/§4.3/
附录第三十八轮、README 双语与 `skills/procedo-integration/SKILL.md` 全部同步，Skill 与手册显著警示「撤回＝非直线路径、
下游重跑、幂等与补偿」。回归新增 `tests/semantics/test_withdraw_contract_v3.py` 并改写原拦截/重跑守卫测试。
补充收口：随机风暴额外抓出发起人重报票撤回（`WithdrawRebuildPlan` 增 `reject_flag` 由 `StartBehavior` 声明、保留 `source_activity_code`、安全取任务 `first_rebuilt_task` 抛领域拒绝兜底）与并入重复建行问题；默认套件全绿、`-m randomized` 连续 5 轮及 `PROCEDO_RANDOM_ITER=80` 加深风暴全绿，五道门全过。
P3 review 收口（同日）：`new_token_id` 恒非 None（原地减票即原令牌 id，旧键 `new_token` 原地减票为 None，文档+测试钉死）；删 `task_rework.py` 源令牌死分支（295 行）并换用 `TERMINAL_INSTANCE_STATES`；补 T14/T17/P3-1 契约测试（新文件 `test_withdraw_events_and_guards.py`、`tests/edge/test_withdraw_race.py`），测试 docstring T 编号与 §14 对照表对齐；1955 测试全绿。

**并行会签完结后撤回继承计数基数（2026-12-30，spec v2.3 第三十九轮；用户走查「3 人会签 2 人通过后撤一票」发现）**：
单席重建令牌 `item_count=1` 使绝对门槛出口（`task.approve_count >= 2`）永远不可达、办结即挂起；
且两人先后撤回并入同一令牌 `item_count=2` 反而能过——坏不坏取决于撤回人数。用户拍板方案 A：
`WithdrawRebuildPlan` 增 `inherit_counts`（并行会签行为声明，引擎只读 plan 数据零 kind 分支），
原令牌经同意侧完结（`approval_exit="agree"`）时重建令牌继承原轮 `item_count`/`disapprove_count`/
`approve_count-1`，只重开撤回人一席，其余人的票不重办；`wf_token.count_base_token_id`
（Alembic `0012_token_count_base`）记基数来源，并入继承令牌时**分母不增、同意数递减**
（`join_rebuilt_token` 按 `history.token_id == count_base_token_id` 判定），非同源并入仍席位+1。
未完结令牌同令牌减票、否决侧完结单席重建两口径不变。边界：继承后分母为原应办数，显式「全票否决」
类按全量分母的否决公式在只剩撤回人重投时可能不可达——由出口不可达兜底挂起+故障单，不静默卡死。
行数红线：`IncidentRow` 自 orm.py 迁入 orm_v2（尾部再导出，导入面与 Alembic 共享元数据不变）。
回归 `tests/semantics/test_withdraw_inherit_counts.py` 7 例；全量+五道门全绿。
账本配套：`task_withdrawn` 事件增 `count_base_token_id`（仅继承时非空），`tests/suite/invariants.py`
票数账本按事件链还原「基数令牌总票数−被撤票−同源并入递减」递归口径（随机风暴 seed=20261023 最初因此报
「票数账不平」，属不变量未覆盖新语义而非计数错误）；下游 `node_withdrawn` 两循环下沉
`withdraw_support.emit_downstream_withdraw_events` 守 task_rework 行数。`-m randomized` 复跑全绿。
风暴追加两修（同日，seed=20261037 账本实证）：① `join_rebuilt_token` 的递减必须前移到「本人已有在办待办即返回」
早退**之前**——撤票与是否补建新待办无关，早退跳递减会把已撤的冻结票留在继承基数里（幻影票，出口按不存在的票达成）；
② 继承令牌上的加签不再按「定义名单∪手动名单」重算分母（会把继承来的 2 冲成 1、全票出口提前达成），改
`base_seats=token.item_count`（原轮应办数），只累加全新席位（F-P1-02 进一步将基名单收口为 `seat_holder_criteria()`
且沿 `count_base_token_id` 链去重，剔除咨询人/已转出/已撤票行，重复加签在写库前拒绝）。

**behavior.py 行为契约全量评审整改批 S0–S5（2026-12-30，隔离 worktree 分支 `refactor/behavior-contract`）**：
用户拍板「撤回重建选 B 策略注册表、行为无状态＋显式载体」。① S0：`NodeBehavior.__doc__` 归位（原标志覆盖 docstring 修复）、四标志补 `: bool`、契约三条款入 docstring、`WithdrawReason` StrEnum。② S1：`NodeContext` 基类契约补齐（`session`/`instance`/`kernel` 非 Optional property、`variables` 无 setter 只读引用、`routing_extra`/`failure` 与五受控原语），`spec_cls` 在 `NodeBehavior.__init__` 与 `NodeRegistry.register` 双重配对，内置行为删尽 `assert isinstance` 与 `# type: ignore`。③ S2：`routing.route_outgoing`/`outgoing_functions` 收敛全路由装配。④ S3/S4：完成序列唯一收口 `kernel_flow.complete_token_and_route`（新文件 `engine/kernel_flow.py`，`kernel.py` 薄委托守 ≤300 行），`ErrorExitBehavior`/`ErrorExit.routing_override`/`WaitBehavior.resolution`/`behavior_override` 退役，自动通过纳入死循环防线。⑤ S5：`WithdrawRebuildPlan` 纯数据化 `{strategy, participants}`（`mode`/`reject_flag`/`inherit_counts` 删），新文件 `engine/withdraw_strategies.py`（Protocol+四内置策略+`WithdrawRebuildRegistry`+工厂）挂 `EngineConfig.withdraw_strategies`，`task_rework` 零策略分支，支持第三方第 5 策略零引擎改动扩展。公开面 `API_VERSION` 1.3→**1.4**、符号 **104→108**（+`RebuildStrategy`/`WithdrawReason`/`WithdrawRebuildPlan`/`WithdrawRebuildStrategy`）。测试 **1998 passed**（基线 1985+净增 13），五道门 + randomized 30/80 迭代全绿。
**合回 `main` 状态（2026-12-31）**：S0–S5 已合回 `main`（前置撤回 v3 提交 `70977d8`，正式合并 14 冲突路径按 `behavior-contract-review-report.md` F-P2-08 节原则解冲突，保留 F-P1-01 `assert_source_round_current` 守卫与 F-P1-02 加签修复；合并快照实测 2032 passed，公开面 1.4 / 108 符号）。

**全仓 review 修复批（2026-12-31，七路并行深读未推送的 28 提交后修复）**：
1 P1 + 6 P2 全修：① scaffold check/apply 的 reference 全树扫描按锁内既有 `reference/` 项门控——
修前未引入 todo_center 的项目把上游参考实现判成 host 归属 `upstream_added`，`template.version`
被永久卡死（review 端到端实证）；② `resolve_payload_write`（wait output_mappings / 消息
correlate 共用）补 `native_mapping_value` 归一——修前 celpy BoolType 落实例变量被布尔 input
契约误拒、`[true, false]` 同命令内读值即 `[1, 0]`；③ feishu 签名比较字节化（非 ASCII 头
TypeError 裸 500 → 401 原因码）+ **AES 加密信封解密**（官方事件订阅方案：sha256(encrypt_key)
为 key、前 16 字节 IV、PKCS7；修前真租户回调静默不可处理、URL 配置完不成；依赖 dev 组显式
`cryptography`）；④ assets 三级回退捕获 `http.client.HTTPException`（截断响应降级下一层而非
中止整链）；⑤ S0–S5 合并解坏的三处文档（撤回设计稿 §5.2 整节与流程图、API.md 两处熔行、
manual 10 一处熔行）+ API.md `paged_tasks` 互认注记；⑥ feishu 死代码（`_check_sig`/`_step`）
与 H5 列表页 `esc()`。所有修复带红绿验证回归测试（新测试在修前代码上实测红）。

**飞书卡片集成线移除批（2026-12-31，用户拍板「先打磨内核、删飞书相关」）**：
`examples/feishu_card/`（适配器+H5）与 `hostkit.cards`（card_receipt/CardReceipt，删除后零消费）整批删除；
conformance 收口 C13 `card.callback_safety` 判例 + BadHost `card_no_authz` 开关 + `CardConfig`/`app.card`
配置段 + 模板 C13 豁免（判例 14→13、开关 9→8，C14 编号保留不重排防宿主 waiver 漂移）；
SKILL/手册 13/两个 README/设计稿批 4（历史记录加移除横幅）/CHANGELOG（未发布段）/sdist 清单测试同步。
内核不受影响——从飞书 aPaaS 对拍借鉴的同步调用/出错处理/赋值节点/循环 items 是内核语义照常保留。
**内核加固顺带批（同日）**：`NodeBehavior.__init__` 的 spec_cls 配对校验由 assert 改显式
`TypeError`（`python -O` 剥 assert 后直接实例化路径不再静默失配；注册表类级校验本就显式）。
review 挂账 ③（serial_suffix 策略 reject_flag 硬编码）原表述（plan 组合 reject_flag）不成立——
S5 纯数据化后 `WithdrawRebuildPlan` 只剩 `{strategy, participants}`，暴露面已不存在，**不加运行时校验**
（2026-12-31 用户拍板 A：内置串行行为对 `original_token.reject_flag=True` 的驳回重跑轮同样声明
SERIAL_SUFFIX，加校验会误伤；且硬编码 `reject_flag=False` + `source_activity_code=None` 与
`manual_roster`/`live_rebuilt_token` 的手动名单判据承重耦合，仅补策略 docstring 与设计稿 §4.3 注释收口）；
⑤（feishu h5_api 深 import TaskHistoryRow）随飞书删除批自动消失。①②（unclaim 裸等值/换棒集合拼写敏感）
用户已拍板**进 backlog、暂不修改运行代码**（2026-12-31）：统一 `person_key` 归一列入独立批次
（含 `unclaim` 认领人核对、`user_task` 换棒 `handled_assignees` 过滤及 `serial_roster_of`
回填/席位去重，衔接 spec §5.4 与 F-P2-06）；先补齐 API 层提示（`unclaim` docstring、`docs/API.md`、
手册 06）与 spec §5.4 挂账交叉引用，消除 API 文档层的隐性信息差。

**专项挂账（2026-12-31，用户拍板「记下来，作为一个专项后续去做」）**：深直通链推进递归迭代化——
`engine/kernel_flow.py` 推进环（`maybe_complete → finish_and_route → complete_token_and_route → route →
maybe_complete`，约 7 帧/节点）使纯自动直通链约 200 节点即爆栈；现兜底（`ops.py` 捕获 `RecursionError` →
`EngineExecutionError` 挂起+故障单）与设计期 `graph.flow.large` 告警**保持不动**。决定：排到 engine 拆包
（2026-12-31 拍板项 7，尚未实施）落地之后**单独一批**，做法按显式工作栈迭代化、语义不变；不做加大栈线程与
「单后继尾循环」半迭代。专项记录：`docs_research/内核深链递归迭代化-专项-2026-12-31.md`（含必须保住的顺序
语义清单与验收口径）。

**内核瘦身 / 能力外移拍板记录（2026-12-31，9 项已定、零代码改动）**：依赖 extras 化｜组织目录外移
`examples/org_directory/`（公开面删 `DirectoryStore`/`DirectoryError`、加 `active_session_for`/`savepoint`，相对当前 108
净不变、`API_VERSION` 升 major；端口 `EngineConfig.org` 留内核，节点找人不受影响）｜
`contrib/rest`（含 `_responses`/`_common`）+ `contrib/web` + `contrib/mcp/server.py` 外移（wheel 保留 `mcp/catalog.py` 等
零 SDK 契约核 + `_http_errors`/`hostkit`/`conformance`/`scaffold`/词汇插件）｜设计器草稿改示例侧文件（删 `wf_designer_draft`
表与 `engine/designer_drafts.py` 六方法、迁移 0005 调整）｜四示例平铺 `examples/` 沿用 todo_center 机制｜模拟/场景留内核｜
engine 按层拆 8 子包（pipeline/flow/services/records/commands/subprocess/withdraw/simulation）｜ORM 拆
`persistence/tables/` 删 `orm_v2.py`｜深链递归迭代化另批（见上）。记录：`docs_research/内核瘦身外移-拍板记录-2026-12-31.md`
（含连带引用点、已否决方案、12 条实施前待确认细节）；**实施顺序已拍板 A＝外移先行、拆包压后六批**
（①内核减法：目录+草稿外移 → ②传输面外移+examples → ③extras+文档 → ④ORM 收口 → ⑤engine 拆包 → ⑥深链迭代化），尚未开工。
**剩余 10 项已按推荐定案**（文档 §八）：测试归属（`tests/directory/*` 随示例、3 个内核语义测试改 import 示例）｜
传输面测试按「是否依赖搬走模块」分流（REST 10 / web 8 / MCP 2 随示例，4 个混合文件按用例拆）｜
`contrib/web/vocabulary.py` 零 fastapi 依赖 → 迁 wheel `contrib/vocabulary.py`、`assembly.py` 留 wheel ｜
sdist 配置不改（`dist`/`build` 目录名会被 exclude）｜`/designer-lib`、`/designer-demo` 随 web 示例｜
jsonschema 留核心（运行期 input 契约校验）｜`persistence/variable_index.py` 留原位｜
批 5 不新增 import-linter `layers`（双向依赖排不出层序，单独立项）｜行数守卫已 `rglob` 无需改｜
`task_rework.py` 归 `engine/withdraw/`。

**批 1 内核减法落地（2026-12-31，拍板 A 六批之批 1）**：
① 组织目录外移：`procedo/directory/` 整体迁至 `examples/org_directory/`（独立 `Base`、仅 6 张
目录表；示例内部全相对 import、内核只经 `procedo.api` 并用 `tests/test_public_only.py` 守卫；
自带简化装配 `open_directory` 与 README；`tests/directory/` 5 文件迁入 `examples/org_directory/tests/`，
其余内核/suite 用例改 import 示例并保 `@covers` 覆盖审计）。② 公开面 `API_VERSION` 1.4→**2.0**：
删 `DirectoryStore`/`DirectoryError`、增 `active_session_for`/`savepoint`（108→108），8 处
`REQUIRES_PROCEDO_API` 同步 `"2.0"`，import-linter 与 REST 错误映射表去 `procedo.directory`。
③ 草稿外移：删 `wf_designer_draft` 表（`DesignerDraftRow` 从 `orm_v2`/`orm` 摘除）、
`engine/designer_drafts.py` 与 Alembic `0005_draft_layout`（0006 down_revision→`0004_drop_agent`）；
`RepositoryReadMixin` 留 `latest_row`/`published_versions`/`list_summaries`（去草稿化）。
web 面文件草稿在 `procedo/contrib/web/drafts.py`（批 2 随 web 搬 examples）：根目录优先级
`drafts_dir` > `<definitions_dir>/.drafts` > 文件库同级 `.drafts` > 内存库独立临时目录；文件存
`{code,name,seq,spec,layout,updated_at}`，文件在即待发布、覆盖保留 seq、发布成功删文件（再存 seq=1）、
失败保留草稿；`app.state.drafts` 供 `definition_routes` 与 `audit_routes` 共用，路由表与前端零改动。

**批 2 传输面外移落地（2026-12-31，拍板 A 六批之批 2）**：
① `procedo/contrib/rest` 整包 → `examples/rest/`、`procedo/contrib/web`（含文件草稿 `drafts.py`）
整包 → `examples/web/`、`procedo/contrib/mcp/server.py` → `examples/mcp/server.py`；包内互相 import
全改相对路径，只依赖 `procedo.api` 与 wheel 内插件公共件（`contrib.assembly` / `contrib._http_errors` /
`contrib.mcp.catalog` / `contrib.vocabulary`）；四示例主文件首行版本戳 `# procedo-reference: <name>@0.4.0`。
② 词汇插件 `contrib/web/vocabulary.py` → wheel `procedo/contrib/vocabulary.py`（`assembly.py` 留 wheel
并改指新路径）；wheel `contrib/mcp/__init__.py` 不再导出 `build_server`/`create_engine`（21 工具契约核保留，
`API_VERSION` 保持 `"2.0"` 不变）。`/designer-lib`、`/designer-demo` 随 `examples/web` 搬，自动探测仓库
`designer/dist-lib`，拷到宿主无该目录时不挂载。pyproject sdist/wheel 与依赖声明本批不动（extras 留批 3）。
③ 测试按 §八⑧ 分流：REST 10 文件 + web 6 文件整搬各示例 `tests/`（默认 `testpaths=["tests"]` 不收，
须显式 `uv run pytest examples/org_directory/tests examples/rest/tests examples/web/tests examples/mcp/tests`）；
`test_web_vocabulary` 拆 3 入主套件 `tests/test_vocabulary.py` + 8 入 web 示例；`test_web_plugin_exposure`
拆 6 web 示例 + 1 rest 示例 + 4 入主套件 `tests/test_assembly.py`；MCP 错误面 5 入主套件
`tests/test_mcp_catalog_errors.py` + 3 入 mcp 示例，入参矩阵 3 留主套件 + 1 server 通道用例入 mcp 示例。
`test_plugin_compat.py` 移除 rest/web wheel 插件位；`test_real_server_smoke` 改 uvicorn 目标 `examples.rest.app:create_app`。
④ `scaffold new --with` 新增 `org-directory` / `rest` / `web` / `mcp`（支持重复或逗号分隔），拷入宿主
`reference/<dir>/`（排除 `tests/`），`lock["references"]` 记版本与 sha256，与 `todo-center` 旧 `lock["reference"]` 兼容并存。

**批 3 依赖 extras 与文档收口落地（2026-12-31，拍板 A 六批之批 3）**：
① `pyproject.toml` 核心依赖 12→7（去 fastapi/uvicorn/mcp/apscheduler/alembic；jsonschema 依拍板 ⑫ 留核心）。
新增 `[jobs]`（apscheduler）与 `[migrations]`（alembic）extra；`[conformance]` 补 fastapi；不设 `[rest]`/`[mcp]` extra。
dev 依赖组补齐上述五项，保证本仓库测试与示例开发零额外操作；`uv.lock` 已同步刷新。
② `jobs/scheduler.py` `start()` 惰性 import APScheduler 失败时抛带 `procedo[jobs]` 安装指引的 `ImportError`（仍为
ImportError 类型）。`import procedo.api` + `ProcessEngine()` + 部署 + `jobs.tick()` 在无五个移出包环境下实测可用，
由 `tests/test_core_dependencies.py` 以 `sys.meta_path` 阻断子进程钉住。
③ 文档全部改指 `examples.rest` / `examples.web` / `examples.mcp.server` 并写明传输依赖自装与源码/sdist 取码方式：
根 README 中英、`docs/API.md`、`docs/integration.md`、`docs/manual/11-deploy.md`、`13-surrounding-assets.md`
（含速览表五行与 `--with` 四项示例）、`designer-plugin-plan.md`、`kernel-v2/spec.md`（§15 模块布局与 §12/§13 落地注记）、
`surrounding-delivery-design.md`（§1.2 改判）、`scaffold/templates/python-fastapi/README.md`（补 uvicorn 安装）。
外部《本期建设边界》（仓库外路径，仅本地留档）backlog 附录已追加。

**批 4 ORM 拆表收口落地（2026-12-31，拍板 A 六批之批 4）**：
15 个 Row 按域分片进 `persistence/tables/`（definitions / instances / tokens / tasks〔含 CcItem、IdentityLink〕/
events / jobs / messages / variables / routing / incidents），`tables/base.py` 只放 `Base` 与 `_now` 不反向 import 表模块；
`persistence/orm.py` 为唯一再出口（`__all__` 含 Base + 15 Row，`RouteDecisionRow` 一并收口）；`orm_v2.py` 删除，
`migrations/env.py`、`0001_baseline.py`、engine 7 文件与 2 测试全部改走 `procedo.persistence.orm`（136 处原 `orm` 导入零改动）。
`variable_index.py` 按 ⑬ 留原位。守卫：`tests/test_orm_tables_layout.py`（15 表 metadata 集合、Row 来源子模块、orm_v2 不存在、base 不引 tables）。

**批 5 engine 按层拆 8 子包落地（2026-12-31，拍板 A 六批之批 5）**：
`procedo/engine/` 72 个非 `__init__` 模块 git mv 入 8 子包：pipeline(10)/flow(14)/services(19)/records(3，改名 tasks/tokens/children)/
commands(7，无 task_rework)/subprocess(3)/withdraw(4，含 ⑯ task_rework)/simulation(12，含 scenario 与 sim_isolation)。
`engine/__init__.py` 保持纯 docstring；`tasks/`、`jobs/` 顶层目录不动；不留旧深路径 shim（包外 211 个 py 文件引用与 monkeypatch 字符串统一改新路径，
5 处 `from procedo.engine import X` 改指对应子包）。⑭ 不新增 import-linter layers 契约；两条 forbidden 契约 KEPT；
依赖图快照核对（正向模块映射）边集合零增减。修正 `test_lifecycle.py` kind 分支守卫 `engine_dir.glob` → `rglob` 避免拆子包漏扫。
守卫新增 `tests/test_engine_subpackages_layout.py`（顶层只有 `__init__.py` + 8 子包）。注意 `__name__` logger 名随路径变化（手册 integration 表已同步）。

**Review 修复与版本号预置 0.5.0（2026-12-31，用户拍板 B）**：第 ①–⑤ 批全量 Review 发现 PyPI `0.4.0`（2026-12-30 发布）与 GitHub tag `v0.4.0`
已被旧版占用，包版本预置升 `0.5.0`（pyproject + `procedo/__init__.py` + 5 处版本戳同步），避免 `assets fetch`/`git clone v0.4.0` 拉到无新示例的旧包。
REST 示例 `examples/rest/app.py` 按 B 处理：`jobs.start()` 抛含 `procedo[jobs]` 的 `ImportError` 时降级为 logger.warning + 不启轮询、HTTP 照常起（其它异常照抛）；
内核 `scheduler.py` 严格 ImportError 不变。补测 `examples/rest/tests/test_rest_jobs_degrade.py`（2 例）。SKILL `procedo-integration` 补安装 extras 块、
4 新示例表行、`--with` 六选项、jobs 依赖说明与 conformance extra 含 fastapi；`docs/integration.md` 删 `wf_designer_draft` 旧行、改 6 张 org 表外移说明与 `open_directory` 口径。

**二轮 review 修复批（2026-12-31 午后，五路并行深读当日全部新码后收口；七提交）**：
① P1 `start_on_message.input_mappings` 归一（`_value_of` 包 `native_mapping_value`——归一网络
十个位点的最后一处残网，实证修前布尔契约误拒 publish/无契约静默落 [1,0]，红绿验证）。
② P1 `static/pui/form.js` 的 `cfg.widget` 白名单（双副本同步；E 归属基座里唯一未转义插值，
form-layout 存储端点可达——配套模板 `_check_form_layout` 词表 422 校验与子进程判例）。
③ P3 assets 回退链补 `EOFError`（截断 gzip 从 gzip 层抛裸 EOFError，非 TarError/OSError 子类）。
④ fix(conformance) CLI 两处 docstring 数字对齐（13 判例/8 开关——移除批声称同步却漏网的
`--help` 文案）+ cryptography 死依赖删除（唯一消费者已随飞书批删除；uv.lock 用官方源重锁——
顺带修复并行批带进的镜像 URL 全量重写）。
⑤ 二轮 review 对并行批（内核瘦身五批+UI 基座）判定：搬移干净零泄漏（公开面 2.0 声明式
major、零测试净删、lint 契约仍有约束力、extras 子进程阻断实证）；两条 P2 落地=examples
四套件（307 例）接进 CI + integration.md 补 0005-stamped 库（PyPI 0.4.0 部署形态）恢复指引。
flag 未动：todo_center instance-detail 未鉴权（同 evidence 先例）、designer_token_map 弱守卫、
manual `--with` 清单未跟 a3e3447 泛化。**1781+307 全绿，五道门全过。**

**0.5.0 正式发布结果补记（2026-12-31 15:09）**：release commit `9a32d0a` 已打 tag `v0.5.0` 并推送 `origin/main`，
GitHub Release `v0.5.0`（标题 `0.5.0`）触发 `publish.yml`（run `52920653030`）`test`+`publish`（OIDC）全绿。
发布前收口同时落地：两份 README/手册 13/examples README/llms.txt/SKILL 版本与 `--with` 选项清单（清掉上条 manual 未动项）、
CHANGELOG `## 0.5.0` 发布条目、sdist 四参考工程断言；`docs/integration.md` 0.4.0 迁移段用 `git archive v0.4.0` 真实建库实测，
修掉 `03783c0` 引入的两处错误（SQLite 路径直接喂 `sa.create_engine` 缺 `sqlite:///` 前缀；对链外版本 `0005_draft_layout`
`alembic stamp` 须加 `--purge` 而非普通 `stamp`），并实测常规 0.4.0 库 `upgrade head`→`0012` 后 6 张 `org_*` 表结构与
`examples.org_directory.orm` 完全一致、7 表 3 索引差异清单写明防误删。**PyPI 已上线**：JSON 端点先于 `/simple/` 可见（缓存独立），
页内围栏外相对链接 0、无 `<picture>`；干净 venv 从官方 PyPI 实装 `procedo==0.5.0`（仅 7 核心依赖、无 fastapi/apscheduler 等）→
在线 `procedo assets fetch` 自动识别 `0.5.0` 拉 `procedo-0.5.0.tar.gz` → 在线 `scaffold new --from` 带齐 6 类 `--with` 锁文件版本全 `0.5.0`
→ 引擎 deploy/发起/办结跑通 `completed`。**CI 踩坑与镜像陷阱**：早期未推提交 `5da177c` 在 `.github/workflows/gates.yml` 第 37 行
name 里带未加引号的 `: `，GitHub 解析阶段报 Invalid workflow file（本地 pytest 测不到，首次 push 才暴露）；已修复并推 `2337de1`
（补 `tests/test_workflows_yaml.py` 参数化 yaml.safe_load 守卫），`2337de1` 上 `gates.yml` 6 个 job（3.11/3.12 含示例套件、http、designer、
postgres、audit）全绿（run `52920851891`）；`v0.5.0` tag 指 `9a32d0a`（`2337de1` 仅 CI 与测试文件，wheel/sdist 代码内容一致）。
另注意：本机沙箱环境变量 `UV_DEFAULT_INDEX` 指向阿里云镜像（尚未同步新版包且会把 `uv.lock` 全部 URL 改写成镜像地址），
本地验证 PyPI 新发布版或跑 `uv run` 前须 `env -u UV_DEFAULT_INDEX` 并显式指定 `--default-index https://pypi.org/simple`，提交前核对 `uv.lock` 未被改写。
瘦身六批计划前⑤批至此以 `0.5.0` 收口；第⑥批「深直通链推进递归迭代化」作为独立专项待启动（前置 engine 拆包已就位）。

**同步 / 异步收口三批落地（2027-01-01，未发版，目标 `0.6.0`）**：方案 `docs_research/同步异步实施方案-2026-12-31.md`
（三轮复核后定稿，拍板记录同目录）。批 0 `1f8d46f` 纯减法：删定义顶层 `invocation`（定义层 / 三道校验 / 422 拒绝 / 改版规则 R5 / 设计器分组）、
公开面删 `InvocationNotSupportedError`（108→107，major → `API_VERSION="3.0"`）、删 `start_process_result(sync=)` 空参数，
`validator_response.py` 的 `BLOCKING_KINDS` / `blocking_nodes` 随之成死码一并删。批 1 `349bd86` 难块测试先行：
`call_activity` 按可复用子流程两属性建模（`wait_for_completion=true` / `independent=false` 默认＝现行行为），
`validator_subprocess.py` 五条规则（旧键 / 不等+绑树 / 不等却配输出 / MI 阈值+不等 / MI 阈值+独立）且旧键检测必须查
`model_extra`（`getattr` 对未写键的节点会误报、对 `false` 会漏报）；独立子实例判定走子实例表 `independent` 列（迁移 `0013`），
级联出口逐个加 `independent.is_(False)`（`cascade_terminate` / `cancel_child_instances` / `_terminate_running_children`），
草稿直通试跑绕过校验所以最后一处是防御；`sub_process_finished` 的不等短路放在 MI 委派之前；`Job` 租约过期即拒、不续租。
批 2 `41838fa` 加法：`service_task.retry` 当场重试——每次尝试包存档点 + 复原命令级缓冲，复原清单从 `on_error` 处置抽成
`engine/pipeline/command_mark.CommandMark` 单源；退避走真实时间不推进引擎时钟、单次上限 60 秒；`procedo.contrib.callers`
给 `sql_execute` / `http_request` 两个实现例子（不是契约、不留痕、不新增事件；httpx 走 `[callers]` extra，缺了报安装提示），
实施中抓到并修掉一个真缺陷：httpx 会把头名小写，流程参数头与宿主 Client 头合并前不统一小写就会把同名头发两次。
**实施偏离一处**：拍板「`0013` 用裸 `add_column`」，实测新库 `duplicate column`（基线 `0001` 是 `create_all` 当前元数据、新库建表已含该列）
→ 保留 `_has_column` 幂等守卫，其余口径不变（不加 `server_default`、不回填；有行表在 SQLite/PG 会拒绝无默认值 NOT NULL 加列，
按「开发早期、无老数据」前提接受）。**1858 + 306 全绿，randomized 3 / edge 57，五道门 + designer tsc 全过。**

**同步 / 异步收口 review 修复批（2027-01-01，三批落地后全量评审）**：① **P1** 当场重试耗尽后 handler 抛的 `NodeError` /
其它 `EngineExecutionError` 子类被 `_wrap` 包成裸 `EngineExecutionError`——`error_code_of` 取 `__cause__` 类名，码退化成
`"NodeError"`、出错连线按码分流掉进兜底分支且实例照常 completed（不配 `retry` 正常）；修法＝引擎错误族同一个对象裸 `raise`
回去、只往 `args[0]` 尾部补「已当场重试 N 次」。没有改成「`NodeError` 不重试」：SKILL / 手册把 `NodeError` 定义成「handler
想带错误码」，网关 503 这类抖动也可以带码。② `sql_execute` 列值归一（`_jsonable`）：PG 驱动的 Decimal / datetime / UUID /
bytes 写进 JSON 列 flush 时报 `not JSON serializable`，SQLite 测不出——假驱动单测 + 真 PG 冒烟（`tests/pg/test_contrib_callers_pg.py`，
含控制组断言驱动确实返回这些类型）。③ `http_request` 失败口径改为与文档一致的「非 2xx」（修前只拦 ≥400，3xx 被当成功）。
④ `REQUIRES_PROCEDO_API` 口径定稿「主版本必须与门面相同、次版本不得更高」：批 0 升 3.0 时八处 `"2.0"` 声明静默过关，
因为守卫只比 `<=`；八处升 `"3.0"`，三处守卫改走 `tests/version_tuple.py::api_version_satisfies` 单源。
顺带：`llms.txt` 还写着 108 符号 / 2.0（批 0 漏网）；SKILL 的 `sql_execute` 示例不再叠 `retry`（独立事务的 SQL 提交后回滚不了，
配重试会让非幂等 UPDATE 重复执行）并补 SQLite 文件库写锁提醒（实测 `database is locked`，钉了测试）；
「三种错配」改四种（漏 `mi_completion_without_wait`）；manual 03 的 `max_retries` 口径对齐（额外再试 N 次、总尝试 N+1）。
**1875 + 307 全绿，randomized 3 / edge 57 / needs_http 6 / needs_postgres 22（本机 Docker 已开，评审时未跑的 PG 套件补跑通过）。**

**todo_center 可挂载化批（2027-01-01，周边落地顺序拍板 A 第一批）**：讨论先 designer 还是先 todo_center 及两者 server 耦合时，
实测直接 `register_designer_routes(app, ...)` 会覆盖宿主 `ProcedoError` 异常映射与 `app.state.engine`，确认应走
「数据同源、UI 解耦、进程内组合根组装」；用户拍板先 todo_center。本批把 E 纯 JSON 路由收敛为模板
`app/procedo_host.py` 唯一权威源（`build_router(..., api_prefix="/api")` 返回 `APIRouter`，不写 `app.state`、
不装全局异常表、不占 `/`，`install_error_handlers` 由宿主显式调用；注意装饰器路径参数不能用 f-string 裸写
`{task_id}`，须 `base + "/todos/{task_id}/{action}"`），`examples/todo_center/procedo_host.py` 逐字节同步。
富页面从内嵌 Python `HTML` 字符串外置到 `static/todo-center/{index.html,app.js,todo-center.css}`（标 H，模板为源、
示例字节副本守卫；`index.html` 用 `__BOOT_JSON__` 注入含 `/api/todos` 的 `routes` 使 C14 同源判例照常过）。
模板 `main.py`（H）补 `/api/instance-detail` 并把表单 `input` 补上业务 `reason`（修掉原模板 form-model 只下发 `amount`
但 claims 强制 reason 非空导致页面发不起单的断层；reason 仍写宿主 `business.py` 不塞流程变量，默认 `form_layout`
仍为 None 守既有测试）。示例 H 保留首行版本戳、ORG/FLOW/layout 常量，支持外部 `engine` 与 `current_user` 注入。
默认模板 `/` 即有完整待办页，`--with todo-center` 保留兼容只多拷 `reference/todo_center` 对照。模板版本 2→3。
设计文档 `docs/product/todo-center-mountable-design.md`；边界外档《本期建设边界》增补十五。下一批＝designer 子应用挂载。
**验证**：默认 1912（另同步上批 `e7a870b` 已增但未进快照的 31 条基线差）、示例四套件 307、randomized 3、needs_http 6 全绿，
模板生成项目自带 conformance 测试绿，pytest / ruff check / ruff format --check / mypy / lint-imports 五道门全绿，`uv.lock` 未改写。

**designer 子应用挂载集成（2027-01-01，周边落地顺序拍板 A 第二批）**：接上批「下一批＝designer 子应用挂载」。先复核拍板文档
§1 记录的断层：直接 `register_designer_routes(宿主 app, ...)` 会覆盖宿主 `ProcedoError` 映射（409 `{"error":...}` 变 422
`{"detail":...}`）与 `app.state.engine`，所以本批把「独立子应用」定为唯一推荐接法：`examples/web.app.create_designer_app(engine)`
返回子 FastAPI，宿主 `app.mount('/designer', ...)`，/api 路由、state、异常表全部隔离。前端 apiBase 口径统一为「/api 之前的前缀」：
`api.ts` 的 URL 自带 `/api/...`，同域根留空、挂 `/designer` 传 `'/designer'`；`embed.tsx` 注释与 SKILL 的 `'/api'` 误写修正，
`configureDesigner` 改为每次从缺省值复位（修 2026-12-28 review 记的跨挂载粘滞）并给 `apiBase` 以 `/api` 结尾的误写加 console.warn；
`api.ts` 遇网关 HTML 错误页不再先 `JSON.parse` 盖掉真实状态码。`create_app` 的 dist-lib 托管改为显式 `designer_lib_dir` /
`PROCEDO_DESIGNER_LIB`（删 `__file__.parents[2]` 猜仓库根，目录不存在抛 `ProcedoError`）。为让宿主接线可复制，模板新增 E 件
`app/procedo_designer.py`（`mount_designer`：子应用 + `/designer-lib` 静态 + `static/designer/view.html` 渲染的
`/designer-view?code=<code>`；注册函数/产物目录都显式传入，两者都就位才返回 `BOOT.designer`，避免死入口），示例
`examples/todo_center/procedo_designer.py` 逐字节同步；`static/designer/view.html` 标 H，模板/示例逐字节。todo_center 桌面详情头
`docHeaderHtml` 与移动详情卡 `detailHeadHtml` 在 `BOOT.designer` 就位时渲染「查看流程图 ↗」，URL 只从 BOOT 取
（`app.js`/`mobile.js` 不写死 `/designer-view`）；示例 `create_app` 缺省挂设计器（仓库内 `examples/web`，`designer_register`
可注入；脚本方式启动时把仓库根补进 sys.path）。模板版本 5→6，`API_VERSION` 与公开面 107 符号不变。
**实施中撞到的真缺陷**：内存库 + 未配定义目录时缺省草稿根取 `tempfile.mkdtemp()` 原始路径，macOS `/var`→`/private/var`
符号链接下 `(root/name).resolve().parent != root`，`GET /api/definitions/<合法 code>` 被报 400「路径越界」；`resolve_json_path`
改为先归一 root 再比较（新增 `test_web_files.py` 符号链接根回归）。
**验证**：默认套件 1892（收集 1923，31 默认排除；+4：子应用 + BOOT + 只读页、无产物不出链接、`designer=False`、生成项目接线）、
示例四套件 312（web 89，+5：4 子应用/产物/坏目录 + 1 符号链接根）、randomized 3；ruff check/format、mypy、lint-imports 五道门全绿；
`cd designer && npm run build:lib` 绿；Playwright 实测 todo_center 桌面/移动详情「查看流程图」链接
`href=/designer-view?code=expense_claim`，页面加载只读设计器（顶栏「只读·发布版」、v1 已发布、画布六节点），console 仅 favicon 404。

