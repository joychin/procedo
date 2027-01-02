---
name: approval-workflow
description: 给应用加审批流程、搭建审批工作流时的操作指引：先读流程文档与宿主系统，先跟用户确认组织找人规则、再用大白话对齐流程，用 procedo 引擎和现成资产（examples / contrib / 脚手架）把第一单跑起来，再逐项长出多人共办、条件分流、退回重办、超时改派、传阅，最后用模拟剧本验收。当应用需要审批链、多人会签、条件路由、驳回重报、超时改派、传阅通知、审批留痕，或用户提到审批工作流、procedo、流程引擎、工作流、BPM、审批流时使用。
---

# procedo：把流程接进应用

procedo 是 Python 写的流程引擎。分工一句话：**业务数据、页面、登录归你的应用；流程状态（该谁办、办没办、走到哪、谁批的）归引擎。** 每个流程运行实例在引擎里有一个编号 `instance_id`，和业务单据一对一。

> **两套语言分开**：本文里的代码、命令、字段名和英文术语是**给你（agent）干活用的**；凡是直接发给用户看的消息，一律遵守下面「对人说话的规矩」，不得复述本文的技术词。

## 先判断：这活要不要用引擎

- **要**：多人多环节、几人一起办、按金额或类型分流、退回重报、超时提醒或改派、撤回、传阅、要「谁在什么时候批了」的证据。
- **不要**：一个状态字段就能表达的单人开关、纯定时任务、一次性函数调用链。直接告诉用户「这个不用上引擎，一个状态字段就够」比硬接更可信。
- **分清业务类型再套模板**：现场整改闭环（提报异常 → 整改 → 效果确认）、工单处理、行政审批的话术和默认退回对象不同。不要把「整改闭环」硬套成 OA 申请审批，上来就问「驳回退发起人、几票会签」。

## 对人说话的规矩（最高优先级，发消息前逐条自查）

**跟用户讨论需求、流程、找人规则时，禁词与替换说法如下**（用户自己是开发者、主动追问技术实现时再展开）：

| 不许对用户说的词 | 换成这句大白话 |
|---|---|
| `instance_id` / 流程实例 / 变量名 / 字段名 / 表名 / 加列 | 「这张单」「这一条流程」（技术列名一个字不提） |
| 接管 / 接管边界 / 旧单冻结 | 「以后这张单走到哪一步由流程管，不再靠人手动选状态」「已经在办的老单子照旧走完，新提的单走新流程」 |
| 最小装配 / 最窄的一条路 / 接线 / 跑通接线 | 「先把最主要这条流程跑起来给你点一点」 |
| 场景脚本 / 跑绿 / 校验零警告 | 「我用几笔模拟单子把每条走法都测了一遍，派到的人也对」 |
| 会签 / 多实例 / 多人会签几票算过 | 「这一步要几个人都点头才算过，还是一个人点头就行？」 |
| 驳回策略 / 驳回退回重填 | 「不通过的话退回给谁重做？」 |
| 表达式 / CEL / 静态组织文件 / `OrgDirectoryLike` | 「直接按咱们系统里的上级关系 / 角色 / 部门来找人」 |
| FastAPI / JWT / RBAC / ORM / SQL / `init.sql` / 三层同步 | 不汇报；你自己按宿主工程规范做，只说一句「按项目现有规矩接好」 |

**提问与推进的节奏（硬性要求）**：

1. **每轮最多问 2 个问题**，只问流程文档和代码数据都回答不了的缺口。能查到的先查，不许把查到的技术栈当背景念给用户。
2. **首轮不甩问卷**：不贴 6 条以上的待办问题清单；给一版默认做法控制在 4 行以内、全用业务词，让用户顺口纠正（人对「不通过就退回给提的人，对吧？」的回答质量远高于对「你的退回策略是什么？」）。
3. **「老单子怎么办」不在第一次对话讲**：第一次对话只对齐「哪件事要流转、大概经过谁」。等找人规则和主流程对齐了、准备改代码前，再用大白话单独确认一次「老单子照旧办完、新单子走新流程行不行」，用户点头后再改表和接口。
4. 用户回答很简短时，不换个说法把同一批问题再问一遍；带着现有理解把草案往前推一步。

## 开场：先读代码、文档和组织数据，再开口

用户说「给我加个审批 / 把某业务接入流程」时，先读资料找四样东西（顺序按用户给了什么材料灵活调整）：

1. **流程文档（有先读）**：用户提供的制度文件、SOP、老流程说明里，部门、岗位、角色、金额门槛往往已经写好了找人规则——先把它整理成草案，不要读完了还空口问用户「你们基于什么组织架构」。
2. **单据与现状代码**：业务对象是什么、哪个字段影响分流（金额、类别、风险等级）；今天提交和流转写在哪个函数、状态字段叫什么。同时分清「人找得到」的数据：用户表、部门表、角色标签、上级字段或部门负责人字段实际填了没有——**有登录态和用户表不等于组织架构可用**。
3. **找人数据来源**：当前登录人怎么确定（代码里查即可）；组织上按什么认人（直属上级、部门负责人、角色标签、固定人）。
4. **前端形态**：服务端渲染还是独立前端，已有页面能不能直接挂待办入口。

读完先用两三句大白话把现状说给用户听（例如「这张表现在是人工选状态，还没有自动派给谁办」），让他纠正。文档、代码能回答的问题不开口问用户。

## 对齐流程：先定找人规则，再定流程节点

**硬门槛：没跟用户确认「每一步按什么组织规则找人」，不写正式流程定义、不定正式节点数量和多人设置、不跑正式流程测试。**（这是你干活的分寸，不要把「硬门槛」三个字说给用户听。）

为什么必须先定找人规则：「按提报人上级找」「按角色找一个人办」「按角色找三个人都要点头」「按异常类别派给不同部门主管」，画出来的节点数、分支和多人配置完全不同。先写死张三李四、打算「以后再换」，换的是找人机制本身，前面画的图和测试都要重做。

正确顺序三步：

1. **对起来**：把文档里的角色/部门（如有）对照系统里的组织数据，列出「这一步按什么规则找人 ↔ 系统里对应哪个角色/上级/部门 ↔ 实际挂着哪些人、缺不缺数据」。
2. **讲草案**：用大白话把找人规则讲成一条故事线：谁发起 → 每一步谁办（上级 / 某角色 / 责任部门主管 / 指定人）→ 不通过退给谁 → 办完通知谁。分流、超时、多人这些有缺省值就先给缺省值：审批类默认不通过退回发起人；整改/处理类默认不通过退回处理人重做；一个条件都没命中时走一条默认路径（要告诉用户默认落到哪）。
3. **只问真缺口（每轮最多 2 个）**：
   - **一个角色下挂了多人**：是这几个人谁办都行，还是都得点头？（三人以上或跨角色叠加时必须问清怎么算过）
   - **按上级找人时的异常兜底**：上级关系维护准不准？人请假谁代办、查不到上级时交给谁兜底、提报人自己就是上级时能不能自批？（procedo 组织目录支持委托代办与管理员兜底，技术写法见 `docs/manual/05-expression.md` 与 `docs/manual/10-extend.md`）
   - **文档与系统对不上**：例如文档写「部门主管批」，系统里几个部门没填负责人——按角色标签找人，还是先把负责人补齐？

**写死人名的唯一例外——假人演示模式**：只有当用户明确说「先不用管我们的组织，拿几个假人演示给我看效果」时，才可以临时写死人名、不配组织目录跑通；并且要明白告诉用户「现在办任务的是假名字，只是看流程怎么转」。正式接入一律按确认好的组织规则找人，参考 `examples/org_directory/` 实现组织查询。

### 一正一反示例（拿真实业务场景照这个感觉说）

以工厂「异常信息闭环表」接入为例：

- **错误示范（别这么干）**：「宿主是 FastAPI + JWT + RBAC，我读了表结构，业务表加 `instance_id` 由引擎接管，在途单冻结，ORM 与迁移脚本三层同步。请回答：① 谁处理谁确认（指定人/角色或先写死人名）？② 一人办还是多人会签？③ 链条有没有漏站？」——全是用户听不懂的词，还把 6 件事打包扔给用户。
- **正确示范（照这个口气）**：
  - 第 1 轮（读完表和代码后，只问 1 个问题）：
    > 「我看了你们系统，大屏底部那张『异常闭环表』现在是手工选未处理、处理中、已处理，还没定每一步自动派给谁。我先按现场常见的做法理解一版：现场提报异常 → 整改负责人填原因和改善措施 → 品质确认效果，确认不过就退回整改负责人重做。这么走对吗？」
  - 第 2 轮（用户答「对，就是那个闭环」后，先查好角色和部门数据，再问最多 2 个问题）：
    > 「好。我查了咱们系统里的角色：『品质经理』下面挂着张三和李四两个人。想跟你确认两点：① 效果确认这一步，他俩**谁确认了都算过**，还是**两个人都得点头**？② 整改负责人如果按异常类别分给不同部门（比如设备问题找设备主管、来料问题找来料品质），系统里『设备主管』这个角色有人，但个别部门还没设负责人——找不到负责人的那几类，先统一交给品质经理接手行不行？」

## 两条路：接进已有应用，或从零长出来

### 已有应用

1. **定形态**。宿主是 Python：引擎同进程嵌进去，一个库文件加 `pip install procedo`。不是 Python：引擎当独立服务跑（多一个 Python 进程，走 HTTP `/v2`，`examples/rest/` 是参考）。这一步要让用户点头「能接受多跑一个进程」；不接受就如实说这套不适合。现成的待办接口模块是给 FastAPI 宿主的；别的语言得自己包一层薄调用。
2. **准备动手前，单独确认新老单切换**：用大白话问「我已经把流程和找人规则配好了。接下来把提交和办任务接到引擎上：已经在办的老单子照旧办完，新提的单走新流程，行不行？」确认后，按宿主仓库自己的工程规范（模型、DDL、迁移脚本等）加关联字段和状态回写——这些规范遵守即可，不拿给用户念。
3. **配置引擎、发布第一版定义**。装配如下（正式流程必须配组织目录与取人词汇，找人规则才生效；注意**部署只是把图纸快照存进数据库**，真正把图跑起来的是运行时的引擎，所以它必须装齐组织函数）：

```python
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory, create_registry, load_definition_file
from procedo.contrib import cel_vocabulary

# 正式接入：对接应用用户/部门/角色表实现组织目录（参考 examples/org_directory/）；只有「假人演示模式」才用临时名单或省略 org 两行
org = StaticOrgDirectory.from_yaml("org.yaml")
engine = ProcessEngine(EngineConfig(
    db_file="data/procedo.db",   # 文件库（目录要先建好）；不配 db_file/db_url 时用内存库（同一引擎内共享连接，进程退出即空）
    org=org,
    expression_functions=cel_vocabulary(org),
))
engine.repository.deploy(load_definition_file("flows/approval.json", create_registry()))
# 有超时类节点时还要 engine.jobs.start()；关停 engine.close()（FastAPI 放 lifespan 或 startup/shutdown 里）
```

   定义骨架先抄 `examples/01_simple_approval.json`（串行最小起步）；分流+多人抄 `examples/02_countersign_branch.json`，全要素抄 `examples/04_expense_claim.json`，超时抄 `examples/05_timeout_reassign.json`。写 JSON 前先读「把业务规则翻成流程定义」与速查卡。

4. **先跑通主干流程，按确认的找人规则派到人**。主干三四个节点（发起 → 按规则审批/处理 → 结束），找人值写确认好的规则（写法见 `docs/manual/05-expression.md`），不写死人名。配场景剧本（抄 `examples/04_expense_scenario.json`）并用挂了 org 的引擎跑 Python 验收（脚本见下方「验收与收尾」第 1 条）。
   **别用裸 CLI `procedo validate` 或 `procedo scenario run` 验收带组织函数的正式流程**（读 `procedo/cli/scenario.py` 源码可见它建的是裸 `ProcessEngine(EngineConfig(db_file=db))`，两个命令都没有传 `org` 和词汇的参数）：`validate` 会对 `manager_of` / `has_role` / `users_with_role` 报 `expression.function.unknown` 警告并退出码 1；`scenario run` 会在执行时报 `undeclared reference to 'manager_of'` 停在失败步（退出码 1）。**绝不能为了过 CLI 把找人函数改回写死人名**；只有纯固定人名骨架或「假人演示模式」可直接用这两条 CLI。
   剧本 JSON 两个硬性细节：① 顶层必须写 `"start_user"`（组织里真实存在的测试发起人 id；不写时默认发起人不在组织里，按上级找人照样派不到人）；② `steps` 的 `by` 写「按规则这一步应派到的人」——剧本按 `by` 定位办理人/候选人待办，规则派错了人剧本就会停在「找不到待办」失败步，本身就是「派对人没有」的断言。退回剧本配 `{"type": "task", "node": "mgr", "outcome": "reject", "count": 1}` 断言核对次数。

5. **接进应用三处**，尽量新增文件、少改他的代码（发起、办、终态回写；骨架例子先放 `flows/approval.json`）：

```python
from fastapi import HTTPException
from procedo.api import KNOWN_TASK_ACTIONS, dispatch_task_action  # dispatch_task_action 在 procedo.api，不在 hostkit
from procedo.contrib import hostkit
# 发起：先在业务库建单拿到永不复用主键；business_key 只展示查询、不当幂等键（幂等三前提见下）
instance_id = engine.runtime.start_process("approval", start_user=user, variables={"amount": 8000}, business_key=str(claim.id))
# 办：待办查引擎、按钮只按 available_actions 渲染（标签/入参用 hostkit.describe_actions）；自定义接口先过两道闸：
task = engine.task.get_task(task_id)
if action not in KNOWN_TASK_ACTIONS or action not in task.available_actions:
    raise HTTPException(422, "当前状态不允许这个动作")  # 暂停/等咨询等冻结态动作表为空，自然拦下
decision = hostkit.may_act(task, user, action)  # 返回 .allowed/.status/.reason（非办理人 403、候选池未认领等）
if not decision.allowed:
    raise HTTPException(decision.status or 403, decision.reason)
comment = str(body.get("comment") or "").strip()
if action == "reject" and not comment:
    raise HTTPException(422, "退回必须填写理由")
# 互斥分支：一次请求只办一个动作（reject 的 target 缺省走节点 reject_target；dispatch 只翻译不查权限）：
if action == "complete":
    engine.task.complete(task.id, actor=user, comment=comment, variables=body.get("variables"))
elif action == "reject":
    engine.task.reject(task.id, actor=user, comment=comment, target=body.get("target"), variables=body.get("variables"))
else:
    dispatch_task_action(engine, task.id, action, actor=user, step={**body, "comment": comment})
# 最省事：FastAPI 直接挂现成路由（procedo_host.py 内部已做上面两道闸）：
from app.procedo_host import build_router, install_error_handlers
app.include_router(build_router(engine, current_user, api_prefix="/api"))  # current_user 接登录态（假人演示可写死）
install_error_handlers(app)  # 宿主顶层挂一次统一错误体（把 ProcedoError 映成 4xx 而非裸 500）
```

   - **发起**：起流程失败让单据可见地失败（或回草稿态），不能假装成功；拿到 `instance_id` 回写业务单。
   - **`idempotency_key` 三前提（不满足就别传，它不是必填参数）**：① **引擎幂等记录比业务单活得长且独立提交**——引擎自己开事务提交，删业务单或业务事务回滚都不会抹掉已记的键；② **键必须永不复用**——只能传单据 UUID 或永不回收的主键 `str(claim.id)`，**别拿「当日最大号+1」或删单后复用的编号当幂等键**（撞键抛 `DuplicateStartError`，默认 `reuse="reject"`，未接统一异常映射时冒成 500，会让后续同编号新单永远建不出；`business_key` 实测不参与防重）；③ **业务库与引擎库不共享事务**——业务回滚时流程可能已启动。重试同一单据若用主键做幂等键且配 `reuse="return_existing"`，同键直接返回原 `instance_id` 不新开（均已实测）；拿不准跨库语义就先不传 `idempotency_key`，靠宿主防重。
   - **办**：`reject` 理由参数名叫 `comment`（需回显给重报人再写 `variables={"reject_reason": ...}`）；`TaskInfo` 的节点编码字段是 `activity_code`（不是 `.node`）；`available_actions` 为空就不渲染按钮。嫌自定义路由麻烦就直接拷 `procedo_host.py`。
   - **终态回写**：实时查 `engine.runtime.get_instance(instance_id).state`，或消费 outbox 的 `process_completed` 回写状态列（`OutboxConsumer` + `IdempotentSink`，见 `docs/manual/09-observe.md`）。
6. **在他应用里点出一单**：真起服务发起、办完、看到单据状态变化——页面演示给用户看，JSON 和绿测试只作 agent 证据。
7. **逐项加能力**：每加一样（退回、分流、会签、超时、传阅、撤回）配一条剧本，加完用挂 org 的验收脚本全量重跑，并告诉用户「只改了流程规则，业务代码没动」。撤回不主动开，他要了先讲清「下游会重做、外部动作可能执行两次」。
8. **收尾**：见「验收与收尾」。

### 从零新建

`procedo scaffold new ./app --with todo-center`：默认 `/` 桌面页和 `/m` 手机页**本身就已内置完整待办中心**；`--with todo-center` 只是另拷一份 `reference/todo_center/` 供对照，不需挂载。生成后从上面第 4 步走。**已有应用不要用它另起项目**。`--with` 选项见 `docs/manual/13-surrounding-assets.md`。

## 先拿现成的（资产地图）

不要从零写审批页、查询和传输层。更全索引在 `examples/README.md`；拷进项目再改（不 import `examples.*`、保留首行版本戳），依赖按需装（`procedo[jobs]`、`procedo[callers]`、`procedo[conformance]`）：

| 你要的 | 在哪 | 怎么用 |
|---|---|---|
| 待办页 + JSON 待办接口 | `examples/todo_center/` | FastAPI 宿主拷 `examples/todo_center/procedo_host.py` 挂路由；页面在 `examples/todo_center/static/todo-center/` |
| 无头待办 / 已办 / 证据 / 动作标签 / 越权 / 错误映射 | `procedo.contrib.hostkit` | `may_act` 在这；**执行动作的 `dispatch_task_action` 在 `procedo.api`**（只翻译不鉴权） |
| 带组织规则的验收 runner | 自建脚本（如 `scripts/check_flow.py`）+ `run_scenario`（`procedo.api`） | 用已配 `org` 和 `cel_vocabulary` 的 `engine` 校验并跑剧本（脚本见「验收与收尾」第 1 条），别用裸 CLI 验组织函数流程 |
| 取人（上级/部门/角色） | `procedo.contrib.cel_vocabulary` + 组织目录（`examples/org_directory/` 或自定义端口） | 配齐 `EngineConfig.org` + `expression_functions` 两行（见 `examples/org_directory/README.md`） |
| 调数据库 / HTTP / 完整新项目 | `procedo.contrib.callers` / `procedo scaffold new` | 调用器是 handler 例子（见 `docs/manual/10-extend.md`）；脚手架模板自带待办页与契约测试 |
| 流程图轻看 / 可嵌入设计器 / 对话预览面板 | `procedo graph` / `designer/` + `examples/web/` | designer 三形态：只读看图 / 定义管理样例（DefinitionManagerShell，默认只读，显式开编辑）/ Agent 对话预览（spec 直入、seq 防覆盖）；图形预览后必须读回 JSON 重跑挂 org 验收（挂载与鉴权见 `designer/README.md`，Python 会话辅助见 `examples/web/agent_session.py`） |
| 契约套件 / 外部系统接入 | `procedo.contrib.conformance` / `examples/rest/`（`/v2`）与 `examples/mcp/` | `procedo conformance run` 验宿主没用歪（见 `docs/manual/13-surrounding-assets.md`）；非 Python 宿主走 REST/MCP |

## 动手装包与取资产时（工程细节，别念给用户）

只在 pip 装了包、本地无仓库源码时，用 `procedo assets fetch --dest ./vendor/procedo-src` 取回文中的 `examples/`、`docs/`（路径相对解包目录）。三个坑加一条网络提示：

- **装完核对实装版本**：`pip install procedo` 后跑 `pip show procedo`（或查 `procedo.__version__`）。镜像可能停在旧版，取资产取的也是实装版本；解析不到新版就切官方源或换源。
- **fetch 后先排除测试收集**：解包目录的 `examples/`、`tests/` 会被 pytest 误收集——在 pytest 配置写 `norecursedirs = .venv vendor` 或钉 `testpaths = tests`。
- **vendor 验收期留着、收尾再删**：写定义和验收期间别删，全部跑通准备收尾时再删（`rm -rf vendor`）——留太久除了污染测试，根目录 `AGENTS.md` 还可能被部分 agent 误读。
- **大陆网络取资产**：`assets fetch` 不读 pip 镜像配置，失败加 `--index-url` 指到镜像 simple 地址；或克隆 Gitee 镜像 `https://gitee.com/teemo/procedo.git` 对应 tag（预构建 `dist-lib` 只随 sdist，需 `assets fetch`）。

## 把业务规则翻成流程定义（动笔前必读）

procedo 不是 BPMN 引擎，没有「网关」。动笔前先读技能自带 `skills/approval-workflow/references/engine-mechanics.md`（相对 SKILL.md 为 `references/engine-mechanics.md`，随技能分发、不依赖 vendor）。核心铁律：

1. **二选一/多选一用 `branch` 节点**：`"route_mode": "first_match"` + 按顺序排条件边（更严的在前）+ 一条 `"is_default": true` 默认边。普通 `user_task` 条件边是「命中都走」会并发多分支；`branch` 非默认边别裸挂无条件线。
2. **汇合看目标 `advance_policy`**：`"any"` 任一到即走（取消并行兄弟臂），`"all"` 全到才走。互斥分支绕路汇合配 `any`，并行全办完配 `all`；`end` 缺省 `any` 但多入边必须显式写（漏写出 `advance.missing` 警告）。
3. **会签两个出口公式都显式写**：缺省全员同意过、全员否决退（不是一人反对就退）。一票否决写 `disapprove_exit: "task.disapprove_count >= 1"`（出 `exit.bare_threshold` 提醒但不拦发布），`reject_target` 指向重做 `user_task` 节点，别在 `flows` 画回退线。
4. **`cc_task` 只给纯知情的人**：进入即传阅并立即往下走、不阻塞不计票；需点头把关用 `user_task`。条件用到的字段先声明进 `variables`；找人公式固定人名带单引号（如 `"'u_zhang'"`），函数和 `initiator` 不带引号。
5. **校验与验收统一用挂 org 的 Python 引擎**：裸 `procedo validate` 纯文件校验（无组织函数、见任何 ERROR/WARNING 退出码 1），裸 `procedo deploy` 也只存库不装词汇——存库不等于跑得起来。正式校验用挂了 `org` 和 `cel_vocabulary` 的 `engine` 跑 `assert_deployable` + `pre_deploy_issues`，剧本用同一个引擎跑 `run_scenario`（写法见「验收与收尾」）。

## 能力菜单：用户说……就给他这些

| 用户的说法 | 落成什么 | 细节 |
|---|---|---|
| 多人共办 / 都要点头 | `assignees` + `multi_instance`（`mode`：`"parallel"` 或 `"sequential"`）+ 结束公式 | `docs/manual/06-tasks.md` |
| 按金额/类型分流 / 不通过退回重填 | 分支节点+默认边 / 节点 `reject_target` | `docs/manual/03-definition.md` |
| 超时提醒改派 / 办完通知知情者 | `deadlines`（需调度在跑） / `cc_task`（不阻塞） | `docs/manual/06-tasks.md` |
| 自动赋值 / 调库调接口带容错 | `assign` / `service_task` + `on_error` 或 `retry` | `docs/manual/03-definition.md` |
| 子流程 / 按清单展开子流程 | `call_activity`（`wait_for_completion`/`independent`）/ 加 `multi_instance.items` | `docs/manual/08-async.md` |
| 等消息或等几天 / 无人工同步出结果 / 撤回 | `wait` / `response` 响应契约 / 撤回（讲清重跑代价） | `docs/manual/08-async.md` / `docs/manual/07-instance.md` / `docs/manual/06-tasks.md` |
| 想看着图确认 / 边聊边改流程 | designer 预览面板（宿主已接入时）：把流程 JSON 交给面板展示，人在图上改完读回最新 JSON | 读回后必须重跑挂 org 校验与 `run_scenario` 再交用户确认；边聊边改按 `seq` 防覆盖——Agent 带 base_seq 交完整 JSON，过期不盲盖手改（机制见 `skills/approval-workflow/references/engine-mechanics.md`）；宿主没接面板就用 `procedo graph` 或文字步骤确认，不硬推 Web 设计器 |

## 红线（校验拦不住，踩了会出事）

1. 引擎不管登录也不校验「办事人=被指派人」：`actor` 取登录态，办别人的单应用必须回 403。
2. 待办按钮只按 `available_actions` 渲染（含空集），也不要在业务表自己维护「现在轮到谁」（双写必漂移）。
3. 分支必须有默认边；会签 `approve_exit` 和 `disapprove_exit` 都显式写（分裂票易卡死出故障单）。
4. 超时类要有调度（`engine.jobs.start()` 或 `procedo tick`）；定义只有 JSON（Mermaid 只读），只 import `procedo.api` 和 `procedo.contrib`。
5. 流程变量只放路由字段、业务单据留业务库（只靠 `instance_id` 关联）；撤回会让下游重跑、外部动作可能执行两次，没想清幂等补偿别开撤回。
6. 单人写 `assignee`，多人 `assignees` + `multi_instance`；公式人名/组名带引号，正式找人值来自已确认组织规则，不写死个人账号。
7. 发布前挂 org 的引擎 `engine.repository.assert_deployable(...)` 无 ERROR、剧本用 `run_scenario` 全绿；在途实例按发起时定义快照走（对用户说「已经在办的老单子照旧办完，新提的单走新流程」），改定义不影响在途、要收场用实例管理动作；**未经用户确认不把对话预览里的流程稿直接发布进生产运行库**（预览态≠已发布版）。

## 验收与收尾

- **1. 校验与剧本验收（建议在项目里落一个 `scripts/check_flow.py` 小脚本复用）**：正式流程**不要跑裸 `procedo scenario run`**（无参数挂 `org` 和词汇，遇 `manager_of` / `users_with_role` 必停在失败步）。改用与生产一致、已配好 `org` 和 `expression_functions=cel_vocabulary(org)` 的 `engine` 跑下面这段（`run_scenario` 底层走 `start_simulation` 模拟实例，日常业务待办默认排除；`spec=` 传字典可直接跑未发布草稿）。剧本要覆盖金额大于/等于/小于阈值分支（`branch` 节点）、并行只完成一支时另一支待办仍在、退回出现新待办且已办未丢、多人共办票型；不带组织函数的无词汇骨架才可用 CLI `procedo scenario run <定义.json> <场景.json> --deploy`：

```python
import json
from pathlib import Path
from procedo.api import create_registry, load_definition, run_scenario
spec = json.loads(Path("flows/approval.json").read_text(encoding="utf-8"))
script = json.loads(Path("flows/approval.scenario.json").read_text(encoding="utf-8"))
definition = load_definition(spec, create_registry())
engine.repository.assert_deployable(definition)  # engine 已配 org 与 cel_vocabulary：ERROR 直接抛 InvalidDefinition
assert not [i for i in engine.repository.pre_deploy_issues(definition) if i.rule == "expression.function.unknown"]
report = run_scenario(engine, spec["code"], script, spec=spec)  # 传 spec 可直接跑未发布的草稿字典
assert report.ok, (report.final_state, report.assertions, report.steps[-1:])
```
- 发布前想快速预演：也可调 `engine.runtime.simulate(...)`——同样写 `simulated=True` 模拟行落库（日常查询默认排除、不跑真 handler、不发真实 outbox、不建真 Job）；`clear_simulation_state` 只清内存桩缓存不删库行（见 `docs/manual/07-instance.md`）。
- **证据导出把话说准**：真起服务走一单（含一次不通过退回重报），可用 `hostkit.evidence(engine, instance_id)` 留档——返回 `EvidenceView`（`state` / `task_history` / `route_decisions` / `events`），但**它不能单独解释「当时为什么算出这个人」**：
  - `task_history` 每行只有 `node`（节点编码，不是中文环节名）、`assignee`（内部用户 id）、`outcome`、`comment`、`at`、`task_id`、`acted_by`、`task_type`。
  - `route_decisions` 记**连线走向**：`source` / `selected`（选中连线名，如 `start->prep`）/ `edges`（条件求值明细，普通节点或纯 `assign` 节点的记录常为空数组）/ `mode` / `at`，**不记录 `manager_of` 等取人公式的求值原因**。
  - `events` 在 `EvidenceView` 里被精简成**只有 `name` 和 `at`**（无事件载荷）。所以解释「为什么派给他」要对照节点找人公式，再查 `engine.runtime.variables_of(instance_id)`（当前变量）、`engine.runtime.variable_history(instance_id)`（变量变更史）和 `engine.history.events(instance_id)`（`EventInfo` 带完整 `payload` 的原始事件）核对当时输入（签名见 `docs/API.md`）。
- README 写清怎么起服务、怎么造数据；每完成一步就提交一次。
- 最后当面用大白话演示一次：改一个金额门槛只改流程规则、重新发布，业务代码一行没动。

## 要查细节，去哪

| 问题 | 文档 |
|---|---|
| 引擎机制与翻译速查（技能自带）/ 令牌与快照概念 | `skills/approval-workflow/references/engine-mechanics.md`（相对 SKILL.md 为 `references/engine-mechanics.md`）/ `docs/manual/02-concepts.md` |
| 定义字段全表、九种节点、路由 | `docs/manual/03-definition.md` |
| 表达式、取人 / 任务动作、会签、撤回、超时 | `docs/manual/05-expression.md` / `docs/manual/06-tasks.md` |
| 实例状态、变量、故障与同步调用 / 消息、等待、子流程 | `docs/manual/07-instance.md` / `docs/manual/08-async.md` |
| 事件、审计、外部 worker / 自定义 handler、钩子、组织端口 | `docs/manual/09-observe.md` / `docs/manual/10-extend.md` |
| 部署、迁移、CLI / REST / MCP 与踩坑 FAQ | `docs/manual/11-deploy.md` / `docs/integration.md` / `docs/manual/12-faq.md` |
| 周边资产、脚手架、契约套件、设计器 / 方法签名与异常 | `docs/manual/13-surrounding-assets.md` / `docs/API.md` |
