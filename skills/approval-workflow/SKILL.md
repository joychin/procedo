---
name: approval-workflow
description: 给应用加审批流程、搭建审批工作流时的操作指引：先读懂宿主系统，再跟用户用业务话对齐流程，用 procedo 引擎和现成资产（examples / contrib / 脚手架）把第一单跑起来，再逐项长出会签、条件分流、驳回、超时、传阅，最后用场景脚本验收。当应用需要审批链、会签数票、条件路由、驳回重报、超时改派、传阅通知、审批留痕，或用户提到审批工作流、procedo、流程引擎、工作流、BPM、审批流时使用。
---

# procedo：把流程接进应用

procedo 是 Python 写的审批流程引擎。分工一句话：**业务数据、页面、登录归你的应用；流程状态（该谁办、办没办、走到哪、谁批的）归引擎。** 每个流程实例有一个 `instance_id`，和业务单据一对一。

这份指引教你怎么把引擎接进用户已有的系统，或者在引擎上从零长出一个系统。字段全表、表达式、异常、部署这些技术细节在 `docs/manual/`，本文只在需要时指路。文中的 `examples/`、`docs/` 在仓库和 sdist 里；只在 pip 装了包时，用 `procedo assets fetch --dest ./vendor/procedo-src` 取一份（取回来的目录里就带 `examples/` 与 `docs/`，下文路径相对它或仓库根）。

网络直连 PyPI 不顺（典型是中国大陆）时：装包跟着用户配好的 pip 镜像走即可，但 `procedo assets fetch` 是自带下载器、不读 pip 配置，失败就加 `--index-url` 指到同一个镜像的 simple 地址；装包报「no version of procedo==X」多半是镜像还没同步刚发布的版本，改用官方源直连重试。资产还有一条不走 PyPI 的取法：`git clone --depth 1 --branch v<已装版本> https://gitee.com/teemo/procedo.git`——tags 与发布版本一一对应，克隆目录结构等同 fetch 产物，可直接当 `--from` 用；designer 的预构建 dist-lib 只随 sdist 分发，克隆里没有，需要时用 `assets fetch` 取 sdist。

装包与取资产时三个容易踩的坑：

- **装完核对实装版本**：`pip install procedo` 之后立刻跑 `pip show procedo`（或看 `procedo.__version__`）确认实际装到哪个版本。镜像源可能静默停在旧版且不报错，旧版还可能带着已修复的校验误报（验收时会看到假警告）；实装版本就是后续 `assets fetch` 取到的资产版本，两者必须一致。
- **fetch 进 vendor 后，先把它排除出测试收集**：`assets fetch` 解开的是完整 sdist，里面的 `examples/`、`tests/` 会被 pytest 当成你项目的测试收集而报错（缺可选依赖、模块重名）。在你项目的 pytest 配置里排除：`pytest.ini` 写 `norecursedirs = .venv vendor`，或钉 `testpaths = tests`。
- **vendor 用完即删**：它是参考资料不是项目代码（`examples/`、`docs/` 看完就够）。留在项目里有副作用——除测试收集污染外，sdist 根上的 `AGENTS.md` 会被部分 coding agent 工具当作「本项目说明」自动读入。`rm -rf vendor`，需要再看就重取。

## 先判断：这活要不要用引擎

- **要**：多人多环节、会签数票、按金额或类型分流、驳回重报、超时提醒或改派、撤回、传阅、要「谁在什么时候批了」的证据。
- **不要**：一个状态字段就能表达的单人开关、纯定时任务、一次性函数调用链。直接告诉用户「这个不用上引擎，一个状态字段就够」比硬接更可信。

## 开场：先读代码，再开口

用户说「给我加个审批」时，先读他的项目，找四样东西：

1. **单据**：业务对象是什么表，哪个字段是分流判断依据（金额、类型、部门）。
2. **登录**：当前用户从哪来（session、JWT，还是根本没有登录）。
3. **现状**：今天的提交和审批写在哪个函数里，状态字段叫什么，有没有一堆 `if status == ...`。
4. **前端**：服务端渲染还是 SPA；已有页面能不能加按钮。

读完用两句话把现状说给用户听，让他纠正——不要问他「你的架构是什么」，代码能回答的问题不开口。第一次对话里就要讲清**接管**：原来手写的状态流转由引擎替掉，业务表加一列 `instance_id` 和流程对上（可以再留一个粗粒度状态列给列表展示），已有的在途单据冻结不动、新单走引擎。不讲清，他会两套逻辑并存，以后必然漂移。

## 对齐流程：用业务话，给缺省值

把用户的描述复述成一条故事线：谁发起 → 每一站谁办 → 什么条件走哪条路 → 驳回退回哪 → 几个人一起办时几票算过 → 多久没办提醒或转给谁 → 办完通知谁。

只问真的缺、又替他定不了的：

- **人从哪来**：应用里有用户表，就照它实现组织查询（`OrgDirectoryLike`，写法见 `docs/manual/05-expression.md`，参考 `examples/org_directory/`；或先用静态组织文件）；没有登录就先写死几个名字跑通，并说明这是临时的。
- **分流一个条件都没命中走哪**：给一条默认边，并告诉他默认边接去哪。
- **驳回退回哪一站**：默认退回发起人重填。
- **多人会签几票算过、几票算不过**：默认两人都同意才过、有人反对就退；三个人以上必须问。

其余给缺省值让他改，人对「驳回退回提交人，对吧？」的回答质量远高于对「你的驳回策略是什么？」。**对用户说话把 `instance_id`、JSON、字段名这些收起来**：会签说「两个人都得点头」，驳回说「退回来重填」。可以这样开口：

> 我先按最常见的做法搭一版：提交 → 主管批 → 超过五千加财务一起批 → 有人驳回就退回提交人重填 → 办完通知发起人。哪一步不对你直接说。

## 两条路：接进已有应用，或从零长出来

### 已有应用

1. **定形态**。宿主是 Python：引擎同进程嵌进去，一个库文件加 `pip install procedo`。不是 Python：引擎当独立服务跑（多一个 Python 进程，走 HTTP `/v2`，`examples/rest/` 是参考）。这一步要让用户点头「能接受多跑一个进程」；不接受就如实说这套不适合。现成的待办接口模块是给 FastAPI 宿主的；别的语言得自己包一层薄调用，这个成本提前说清。
2. **最小装配，发布第一版定义**。下面就是全部装配（按组织取人时 `org` 和 `expression_functions` 两样一起配，不配取人函数，取人位发布期无法静态核对）：

```python
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory, create_registry, load_definition_file
from procedo.contrib import cel_vocabulary

# 先只写死人名的最小版：org 与 expression_functions 两行可以不要
org = StaticOrgDirectory.from_yaml("org.yaml")          # 或用应用的用户表实现 OrgDirectoryLike
engine = ProcessEngine(EngineConfig(
    db_file="data/procedo.db",                          # 文件库，目录要先建好；:memory: 每个连接都是新空库
    org=org,
    expression_functions=cel_vocabulary(org),
))
engine.repository.deploy(load_definition_file("flows/approval.json", create_registry()))
# 有超时类节点时还要 engine.jobs.start()；关停 engine.close()（FastAPI 放 lifespan 或 startup/shutdown 里）
```

定义骨架先抄 `examples/01_simple_approval.json`（串行审批，最小起步）；分流加会签抄 `examples/02_countersign_branch.json`，全要素抄 `examples/04_expense_claim.json`，超时改派抄 `examples/05_timeout_reassign.json`。发布前跑 `procedo validate <定义.json>`，零警告零错误才算过。

3. **先跑最窄的一条路**。主干三四个节点：发起 → 审批 → 结束，先写死人名。配一条场景脚本跑绿（写法抄 `examples/04_expense_scenario.json`，跑法是 `procedo scenario run <定义.json> <场景.json> --deploy`，细节见 `docs/manual/11-deploy.md`）。**第一轮只验证这条最简路和接线**；驳回、会签、超时的路径等接线通了再补。
4. **接线三处**，尽量新增文件、少改他的代码。动手前先告诉用户：「我会加几个文件、改你提交那一个函数、在你的表上加一列」。三处是发起、办、终态回写，抄这段：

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
# current_user 是「请求 → 当前登录人 id」的函数：接你的登录态，演示期可先写死一个名字
install_error_handlers(app)          # 在宿主顶层 app 上挂一次，统一错误体
```

   - **发起**：提交接口里存完单再起流程；起流程失败要让单据可见地失败，不能假装成功。定义文件把 `examples/01_simple_approval.json` 拷成 `flows/approval.json` 再改。
   - **办**：FastAPI 宿主拷 `examples/todo_center/procedo_host.py` 和 `examples/todo_center/static/todo-center/` 页面最快；想和用户自己的界面一致，就只取这些端点，按钮按 `available_actions` 渲染（要中文标签和入参规格用 `hostkit.describe_actions`）。查询和证据这些函数用 `procedo.contrib.hostkit`。
   - **终态回写**：列表页实时查 `engine.runtime.get_instance(instance_id).state`；要一个状态列就用事件表（outbox）消费 `process_completed` 回写（`OutboxConsumer` + `IdempotentSink`，见 `docs/manual/09-observe.md`）。先查后订，别一上来就上事件。
5. **在他应用里点出一单**。真起服务、发起、办完、看到单据状态变化。这是第一个交付物；JSON 和绿色场景是给 agent 自己看的证据，不是交给用户的成果。
6. **按用户提的顺序长肉**。每加一样（驳回、分流、会签、超时、传阅、撤回）配一条场景，加完全量重跑。每加完说一句「这次只改了流程定义，你的代码没动」——这是引擎的卖点，要说出来。撤回不要主动开，他要了再先把重跑语义讲清楚。
7. **收尾**，见「验收与收尾」。

### 从零新建

`procedo scaffold new ./app --with todo-center`：模板自带引擎接线、待办页、示例流程和契约测试，然后从上面第 3 步走。**已有应用不要用它另起项目**——那会把用户的代码晾在旧工程里。命令与升级方式见 `docs/manual/13-surrounding-assets.md`。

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
| 取回不在 wheel 里的资产 | `procedo assets fetch` | 按已装版本取 sdist 解包 |

纪律：拷进自己项目再改，不在业务代码里 import `examples.*`，保留文件首行的版本戳。额外依赖按需装：超时调度 `pip install "procedo[jobs]"`，HTTP 调用器 `procedo[callers]`，契约套件 `procedo[conformance]`。

## 能力菜单：用户说……就给他这些

这张表只指路，别按它背字段——写哪一条之前先读对应章节，发布前用 `procedo validate` 核对。

| 用户的说法 | 落成什么 | 细节 |
|---|---|---|
| 几个人一起批 / 都会签 | `assignees` + `multi_instance` + 会签出口公式 | `docs/manual/06-tasks.md` |
| 金额超过多少走不同路 / 按类型分流 | 分支节点 + 条件边 + 一条默认边 | `docs/manual/03-definition.md` |
| 驳回退回重填 | `reject_target` | `docs/manual/06-tasks.md` |
| 几天没办提醒 / 超时转给别人 | `deadlines`（提醒或改派；要调度在跑） | `docs/manual/06-tasks.md` |
| 办完通知谁 | `cc_task` | `docs/manual/03-definition.md` |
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
4. 分支节点必须有默认边；会签的过和不过两个出口都写清——缺了会运行期挂起出故障单。
5. 超时类功能要有调度在跑（`engine.jobs.start()` 或 `procedo tick`），否则静默不动。
6. 流程变量只放路由判断需要的字段；单据本体在业务库，两边只靠 `instance_id` 关联。
7. 只 import `procedo.api` 和 `procedo.contrib`，内部模块路径随时会变。
8. 定义只有 JSON；Mermaid 是只读投影。
9. 撤回会让下游重跑、外部动作可能执行两次；没想好幂等和补偿不要开放撤回。
10. 单人节点写 `assignee`，多人用 `assignees` + `multi_instance`；公式里的人名和组名要带引号。
11. 发布前 `procedo validate` 零警告零错误；每条分流一条场景脚本，全绿才算过。
12. 改了定义不影响在途实例（正在跑的实例发起时抄走了当时的定义）；要收场用实例管理动作，别改定义硬来。

## 验收与收尾

- `procedo validate` 零警告零错误；每条分流 / 驳回 / 超时路径一条场景脚本，`procedo scenario run` 全绿。
- 发布前想先预演一遍：`engine.runtime.simulate(...)` 不落真实实例（见 `docs/manual/07-instance.md`）。
- 真起服务走一单，包含一次驳回重报；证据用 `hostkit.evidence`（已办、路由决策、事件三面）留成文件。
- README 写清怎么起服务、怎么造数据；每完成一步就提交一次。
- 最后当面演示一次：改一个阈值只改 JSON、重新发布，代码一行没动。

## 要查细节，去哪

| 问题 | 文档 |
|---|---|
| 定义字段全表、九种节点、路由、输入契约、校验规则 | `docs/manual/03-definition.md` |
| 表达式、取人、候选池 | `docs/manual/05-expression.md` |
| 任务动作、会签、转办、撤回、超时 | `docs/manual/06-tasks.md` |
| 实例状态、暂停/终止、变量、故障处理、同步调用 | `docs/manual/07-instance.md` |
| 消息、等待、子流程、按数据展开 | `docs/manual/08-async.md` |
| 事件、审计、外部 worker | `docs/manual/09-observe.md` |
| 自定义 handler / 节点 / 组织目录 / 钩子 | `docs/manual/10-extend.md` |
| 部署形态、迁移、并发、CLI / REST / MCP | `docs/manual/11-deploy.md`、`docs/integration.md` |
| 踩坑 FAQ（现象 → 原因 → 做法） | `docs/manual/12-faq.md` |
| 周边资产获取、脚手架、契约套件、设计器 | `docs/manual/13-surrounding-assets.md` |
| 方法签名、异常分类与 HTTP 映射 | `docs/API.md` |
