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
3. **配置引擎、发布第一版定义**。装配如下（正式流程必须配组织目录与取人词汇，找人规则才生效、发布期才能核对取人函数）：

```python
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory, create_registry, load_definition_file
from procedo.contrib import cel_vocabulary

# 正式接入：对接应用用户/部门/角色表实现组织目录（参考 examples/org_directory/）；
# 只有用户明确要的「假人演示模式」才用临时名单、或省略下面 org 两行
org = StaticOrgDirectory.from_yaml("org.yaml")
engine = ProcessEngine(EngineConfig(
    db_file="data/procedo.db",                          # 文件库，目录要先建好；:memory: 每个连接都是新空库
    org=org,
    expression_functions=cel_vocabulary(org),
))
engine.repository.deploy(load_definition_file("flows/approval.json", create_registry()))
# 有超时类节点时还要 engine.jobs.start()；关停 engine.close()（FastAPI 放 lifespan 或 startup/shutdown 里）
```

   定义骨架先抄 `examples/01_simple_approval.json`（串行审批，最小起步）；分流加多人共办抄 `examples/02_countersign_branch.json`，全要素抄 `examples/04_expense_claim.json`，超时改派抄 `examples/05_timeout_reassign.json`。写 JSON 前先读「把业务规则翻成流程定义」一节和技能自带的速查卡，校验口径以那里为准。

4. **先跑通主干流程，按确认的找人规则派到人**。主干三四个节点：发起 → 按已确认的找人规则审批/处理 → 结束。流程节点里的办理人写确认好的找人规则（上级、角色或部门关系，写法见 `docs/manual/05-expression.md`），不要默认写死人名。配一条流程测试剧本跑绿（写法抄 `examples/04_expense_scenario.json`，跑法是 `procedo scenario run <定义.json> <场景.json> --deploy`，细节见 `docs/manual/11-deploy.md`），**测试里要验证任务确实落到了规则该派的人头上**。第一轮先验证主干和找人规则；退回、多人共办、超时的路径等主干通了再补。
5. **接进应用三处**，尽量新增文件、少改他的代码。三处是发起、办、终态回写，抄这段：

```python
# 发起：提交接口里
instance_id = engine.runtime.start_process(
    "approval", start_user=user,
    variables={"amount": 8000}, idempotency_key=claim_no,   # 同一张单重复提交不开第二个流程
)
# 办：查引擎 + 按服务端算好的动作表渲染按钮 + 办结
task = engine.task.list_tasks(assignee=user)[0]        # 待办永远查引擎，不要在业务表里记
task.available_actions                                 # 现在能做什么：按钮就按这个列表渲染
engine.task.complete(task.id, actor=user, comment="同意")
# 办（FastAPI 的 JSON 待办路由）：拷 examples/todo_center/procedo_host.py 成 app/procedo_host.py 后
from app.procedo_host import build_router, install_error_handlers

app.include_router(build_router(engine, current_user, api_prefix="/api"))
# current_user 是「请求 → 当前登录人 id」的函数：接你的登录态，假人演示模式下可先写死一个名字
install_error_handlers(app)          # 在宿主顶层 app 上挂一次，统一错误体
```

   - **发起**：提交接口里存完单再起流程；起流程失败要让单据可见地失败，不能假装成功。定义文件把 `examples/01_simple_approval.json` 拷成 `flows/approval.json` 再改。
   - **办**：FastAPI 宿主拷 `examples/todo_center/procedo_host.py` 和 `examples/todo_center/static/todo-center/` 页面最快；想和用户自己的界面一致，就只取这些端点，按钮按 `available_actions` 渲染（要中文标签和入参规格用 `hostkit.describe_actions`）。查询和证据这些函数用 `procedo.contrib.hostkit`。
   - **终态回写**：列表页实时查 `engine.runtime.get_instance(instance_id).state`；要一个状态列就用事件表（outbox）消费 `process_completed` 回写（`OutboxConsumer` + `IdempotentSink`，见 `docs/manual/09-observe.md`）。先查后订，别一上来就上事件。
6. **在他应用里点出一单**。真起服务、发起、办完、看到单据状态变化。这是第一个交付物；JSON 和绿色测试是给 agent 自己看的证据，不是交给用户的成果——给用户演示时在页面上点给他看。
7. **按用户提的顺序逐项加能力**。每加一样（退回重办、分流、多人共办、超时、传阅、撤回）配一条测试剧本，加完全量重跑。每加完说一句「这次只改了流程规则，你的业务代码没动」。撤回不要主动开，他要了再先把「后面办过的环节会重做、外部动作可能执行两次」用大白话讲清楚。
8. **收尾**，见「验收与收尾」。

### 从零新建

`procedo scaffold new ./app --with todo-center`：模板自带引擎接线、待办页、示例流程和契约测试，然后从上面第 4 步走。**已有应用不要用它另起项目**——那会把用户的代码晾在旧工程里。命令与升级方式见 `docs/manual/13-surrounding-assets.md`。

## 先拿现成的（资产地图）

不要从零写审批页面、查询和传输层。更全的资产索引在 `examples/README.md`，按「你要什么」取：

| 你要的 | 在哪 | 怎么用 |
|---|---|---|
| 待办页 + JSON 待办接口 | `examples/todo_center/` | FastAPI 宿主拷 `examples/todo_center/procedo_host.py` 挂路由；页面在 `examples/todo_center/static/todo-center/` |
| 无头待办 / 已办 / 证据 / 动作标签 / 越权判断 / 错误映射 | `procedo.contrib.hostkit` | 直接 import，零路由零会话 |
| 取人（上级 / 部门 / 角色） | `procedo.contrib.cel_vocabulary` + 组织目录（`examples/org_directory/` 或自己实现端口） | 装配 `EngineConfig.org` + `expression_functions` |
| 调数据库 / 调 HTTP | `procedo.contrib.callers` | 两个可抄的 handler 例子，注册后节点上写 `action`（边界见 `docs/manual/10-extend.md`） |
| 一个完整可跑的新项目 | `procedo scaffold new` | 模板自带待办页、示例流程、契约测试 |
| 流程图（轻看） | `procedo graph` | 导出 Mermaid，只读投影，不能当定义格式 |
| 交互设计器 / 实例审计 / 试跑 | `examples/web/` + `designer/` | 子应用挂载 + 前端产物显式挂载 |
| 验收「宿主没把引擎用歪」 | `procedo.contrib.conformance` | 写配置文件跑 `procedo conformance run`，细节见 `docs/manual/13-surrounding-assets.md` |
| 外部系统接入 | `examples/rest/`（HTTP `/v2`）、`examples/mcp/` | 非 Python 宿主走这条 |
| 取回不在 wheel 里的资产 | `procedo assets fetch` | 按已装版本取 sdist 解包（用法与坑见下节） |

纪律：拷进自己项目再改，不在业务代码里 import `examples.*`，保留文件首行的版本戳。额外依赖按需装：超时调度 `pip install "procedo[jobs]"`，HTTP 调用器 `procedo[callers]`，契约套件 `procedo[conformance]`。

## 动手装包与取资产时（工程细节，别念给用户）

只在 pip 装了包、本地没有仓库源码时，文中的 `examples/`、`docs/` 用 `procedo assets fetch --dest ./vendor/procedo-src` 取回（下文路径相对解包目录）。三个容易踩的坑：

- **装完核对实装版本**：`pip install procedo` 后立刻跑 `pip show procedo`（或看 `procedo.__version__`）。镜像源可能静默停在旧版，而取资产取的也是实装版本，两者必须一致；刚发新版解析不到就切官方源或换源重试。
- **fetch 进 vendor 后先排除测试收集**：解包目录里的 `examples/`、`tests/` 会被 pytest 误收集。在 pytest 配置里写 `norecursedirs = .venv vendor` 或钉 `testpaths = tests`。
- **vendor 在写定义和验收期间留着、收尾再删**：手册和示例不在 wheel 里，写到一半删了再查就得重下。等流程定义、测试剧本全部验证通过后准备收尾时再删（`rm -rf vendor`）——留着过久除了污染测试收集，根目录的 `AGENTS.md` 还可能被部分 coding agent 当成当前项目说明误读。
- **大陆网络取资产不顺时**：`assets fetch` 不读 pip 镜像配置，失败就加 `--index-url` 指到同一个镜像的 simple 地址；也可 `git clone --depth 1 --branch v<已装版本> https://gitee.com/teemo/procedo.git`（结构与 fetch 产物等同，可直接当 `--from` 用；预构建设计器前端产物只随 sdist，需要时用 `assets fetch` 取）。

## 把业务规则翻成流程定义（动笔前必读）

procedo 不是 BPMN 引擎，没有「网关」词汇。写 JSON 前先读技能自带的 `skills/approval-workflow/references/engine-mechanics.md`（相对 SKILL.md 路径是 `references/engine-mechanics.md`，随技能目录分发、不依赖 `vendor`，内有可直接抄的完整示例）。五条翻译铁律：

1. **二选一 / 多选一一律用 `branch` 节点**：`"route_mode": "first_match"` + 按顺序排好的条件边（重叠条件把更严的放前面）+ 一条 `"is_default": true` 默认边。普通 `user_task` 的条件边是「命中的都走」，拿它做二选一会多条分支一起跑；`branch` 的非默认边别裸挂无条件线。
2. **汇合看目标节点的 `advance_policy`**：`"any"` 是任一到达即走（并行兄弟臂会被取消），`"all"` 是所有入边到齐才走。互斥分支绕路后汇合配 `any`；无条件并行分叉后必须都办完才继续配 `all`；`end` 缺省 `any`（首支到达就完结并取消其余待办），多入边时必须显式写出 `advance_policy`。
3. **会签两个出口公式都显式写**：不写默认是全员同意过、**全员否决退**（不是「有人反对就退」）。一票否决写 `disapprove_exit: "task.disapprove_count >= 1"`（`>=1` 会出提醒级 `exit.bare_threshold`，发布不拦），`reject_target` 指向重做的 `user_task` 节点，不要在 `flows` 里画反向回退线。
4. **`cc_task` 只给纯知情的人**：进入即传阅并立即往下走，不阻塞、不计票；需要人点头才算过的一律用 `user_task`。变量条件里用到的字段先声明进 `variables`，找人公式里固定人名带单引号（如 `"'u_zhang'"`），函数与 `initiator` 不带引号。
5. **校验别被裸 CLI 的假警告骗着改坏规则**：`procedo validate <文件>` 不加载组织函数注册表、且见 WARNING 就退出码 1，`manager_of` 等组织函数会报 `expression.function.unknown`。正式校验用装配好 `org` 的 `engine` 跑 `engine.repository.assert_deployable(d)`（拦 ERROR）加 `pre_deploy_issues(d)` 逐条核对剩余 WARNING（完整代码片段见速查卡 §8 第 3 步）。

## 能力菜单：用户说……就给他这些

先按上面速查卡定结构，再用这张表定位字段；细节读对应章节，别只按表背字段。

| 用户的说法 | 落成什么 | 细节 |
|---|---|---|
| 几个人一起批 / 都要点头 | `assignees` + `multi_instance` + 多人结束条件公式 | `docs/manual/06-tasks.md` |
| 金额超过多少走不同路 / 按类型分流 | 分支节点 + 条件边 + 一条默认边 | `docs/manual/03-definition.md` |
| 不通过退回重填 | `reject_target` | `docs/manual/06-tasks.md` |
| 几天没办提醒 / 超时转给别人 | `deadlines`（提醒或改派；要调度在跑） | `docs/manual/06-tasks.md` |
| 办完让某人知情（不把关、不阻塞） | `cc_task` | `docs/manual/03-definition.md` |
| 自动算个值 | `assign` 节点 | `docs/manual/03-definition.md` |
| 调外部接口 / 数据库，失败别卡单 | `service_task` + `on_error` / `retry` | `docs/manual/03-definition.md` |
| 一个流程是另一个流程的一步 | `call_activity` | `docs/manual/08-async.md` |
| 清单里每条各走一遍 | `call_activity` + `multi_instance.items` | `docs/manual/08-async.md` |
| 等一条消息 / 等几天再继续 | `wait` 节点 | `docs/manual/08-async.md` |
| 没有人工、当场要结果 | 导出响应契约 + 同步发起 | `docs/manual/07-instance.md` |
| 撤回 | 先讲清：下游会重跑，外部动作可能发生两次 | `docs/manual/06-tasks.md` |

## 红线（校验拦不住，踩了会出事）

1. 引擎不校验「办事的人 = 被指派人」，也不管登录。`actor` 取自己的登录态；办别人的任务，应用回 403。
2. 待办按钮只从服务端返回的 `available_actions` 渲染，包括空集（暂停或挂起时为空）。
3. 不要自己维护「现在轮到谁」——那是引擎的职责，双写必漂移。
4. 分支节点必须有默认边；多人共办的 `approve_exit` 和 `disapprove_exit` 两个公式都显式写清（默认全员否决才退，分裂票易卡死出故障单）。
5. 超时类功能要有调度在跑（`engine.jobs.start()` 或 `procedo tick`），否则静默不动。
6. 流程变量只放路由判断需要的字段；单据本体在业务库，两边只靠 `instance_id` 关联。
7. 只 import `procedo.api` 和 `procedo.contrib`，内部模块路径随时会变。
8. 定义只有 JSON；Mermaid 是只读投影。
9. 撤回会让下游重跑、外部动作可能执行两次；没想好幂等和补偿不要开放撤回。
10. 单人节点写 `assignee`，多人用 `assignees` + `multi_instance`；公式里的人名和组名要带引号。正式流程的找人值来自已确认的组织规则，不默认写死个人账号。
11. 发布前 `engine.repository.assert_deployable(...)` 无 ERROR；每条分流、并行汇合、分裂票、退回各配测试剧本，全绿才算过。
12. 改了定义不影响在途实例（正在跑的实例发起时抄走了当时的定义）；要收场用实例管理动作，别改定义硬来。

## 验收与收尾

- 设计期 ERROR 为 0、剩余 WARNING 逐条确认；每条分流 / 并行只完成一支 / 会签分裂票 / 退回重办 / 超时路径各一条测试剧本，`procedo scenario run` 全绿，并验证找人规则在缺人、多人时有预期去向。
- 发布前想先预演一遍：`engine.runtime.simulate(...)` 不落真实实例（见 `docs/manual/07-instance.md`）。
- 真起服务走一单，包含一次不通过退回重报；证据用 `hostkit.evidence`（已办、路由决策、事件三面）留成文件。
- README 写清怎么起服务、怎么造数据；每完成一步就提交一次。
- 最后当面用大白话演示一次：改一个金额门槛只改流程规则、重新发布，业务代码一行没动。

## 要查细节，去哪

| 问题 | 文档 |
|---|---|
| 写定义前的引擎机制与翻译速查（技能自带，无需 vendor） | `skills/approval-workflow/references/engine-mechanics.md`（相对 SKILL.md 为 `references/engine-mechanics.md`） |
| 引擎怎么跑：令牌、并行与汇合、快照、已办与故障单 | `docs/manual/02-concepts.md` |
| 定义字段全表、九种节点、路由、输入契约、校验规则 | `docs/manual/03-definition.md` |
| 表达式、取人、候选池、组织目录与兜底 | `docs/manual/05-expression.md` |
| 任务动作、多人共办、转办、撤回、超时 | `docs/manual/06-tasks.md` |
| 实例状态、暂停/终止、变量、故障处理、同步调用 | `docs/manual/07-instance.md` |
| 消息、等待、子流程、按数据展开 | `docs/manual/08-async.md` |
| 事件、审计、外部 worker | `docs/manual/09-observe.md` |
| 自定义 handler / 节点 / 组织目录 / 钩子 | `docs/manual/10-extend.md` |
| 部署形态、迁移、并发、CLI / REST / MCP | `docs/manual/11-deploy.md`、`docs/integration.md` |
| 踩坑 FAQ（现象 → 原因 → 做法） | `docs/manual/12-faq.md` |
| 周边资产获取、脚手架、契约套件、设计器 | `docs/manual/13-surrounding-assets.md` |
| 方法签名、异常分类与 HTTP 映射 | `docs/API.md` |
