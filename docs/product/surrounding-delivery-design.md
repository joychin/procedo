# 周边工程交付设计（surrounding-delivery-design）

> **阅读说明（2027-01-02 对照代码补注）**：本文的九条拍板与「周边不进 wheel、随 sdist 分发、参考实现归宿主拷改」
> 原则仍是现行交付纪律（批 4 飞书卡片线已移出，故为 13 判例、8 个 BadHost 自检开关；下文批 4 段落仅作历史记录）。
> 但有几处数值和路径是成稿当时的状态，今天已变：
> - `procedo.api` 现为 **107 个符号、`API_VERSION="3.0"`**（不是文首写的 104 / `"1.3"`）。
> - `procedo.contrib.web` 与 `procedo.contrib.rest` 后来已移出 wheel，分别在 **`examples/web/`** 和 **`examples/rest/`**；
>   设计器草稿从数据库表改成了磁盘 JSON 文件（`DraftStore` 写 `.drafts/<code>.json`），`wf_designer_draft` / `wf_designer_scenario` 已删。
> - 组织目录 DB 实现在 `examples/org_directory/`（6 张独立 `org_*` 表）；`call_activity` 顶层 `invocation` 等早期字段已删。
> - 现行操作手册与完整参数见 `docs/manual/13-surrounding-assets.md`、`docs/manual/README.md` 和 `examples/README.md`。

> 状态：**九条拍板已定（2026-12-30 逐条确认；第 9 条＝周边资产随 sdist 分发）；批 1–5 全部已实施（2026-12-30）；
> 批 4（飞书卡片移动审批线）按 2026-12-31 拍板整批移出仓库**——`examples/feishu_card/`、conformance
> C13 判例与 BadHost 第 9 开关、`hostkit.card_receipt` 随批删除（判例总数 14→13、开关 9→8；
> 内核打磨优先，IM 卡片适配不再随仓交付；本节以下批 4 相关记述保留为历史记录）
> （批 1：hostkit + `_http_errors` 抽出 + 参考实现改薄 + 已办/撤回面 + `ACTION_SPECS` 守卫；
> 批 2：conformance 套件 world / C1–C12+C14 / CLI+pytest 双入口 / BadHost 自检 / world 覆盖守卫；
> 批 3：scaffold new/check/apply + 锁文件 + `assets fetch` 三级取包链 + sdist 瘦身与打包守卫；
> 批 4：C13 `card.callback_safety` 与 BadHost 第 9 开关 + 飞书卡片适配器 + 移动 H5 + 3 秒预算实测；
> 批 5：SKILL「周边工程怎么取」与跨 IM 清单 + 手册第 13 章 + 产品/手册索引 + 根目录 `CHANGELOG.md` 发布说明）。
> 制定 2026-12-30。前身＝[scaffolding-plan.md](scaffolding-plan.md)（批 1–3 已落地：业务蓝图 /
> 待办中心参考实现 / Mermaid + designer 配方）——本稿把它从「AI 生成应用时的三样辅助」扩成
> 「周边工程的交付形态 ＋ 可执行契约 ＋ 脚手架与升级口径」。
> 约束：**内核零改动**；`procedo.api` 公开面 104 符号与 `API_VERSION="1.3"` 不变；新增全部落在
> `procedo/contrib/` 插件位（受 `tests/test_projection_surface.py` 的 `GUARDED_DIRS` 纪律自动覆盖）。
> 实施中的范围变化按仓库纪律记《本期建设边界》backlog 附录。

## 1. 问题与判据

### 1.1 三个已发生的失效（决定形态选择）

| 失效 | 证据 | 对设计的要求 |
|---|---|---|
| 散文契约会漂 | `available_actions` 与咨询软挂起不一致（多智能体对打发现，已由 scaffolding-plan 批 1 修正）；`list_tasks(candidate=)` 默认含已被他人认领的任务，须显式 `assignee=""` 才是「仍在池内」（全仓 review 2026-12-28 T5；口径注释现居 `procedo/contrib/hostkit/todos.py` 的 `todo_list`——批 1 已把它从参考实现收进 hostkit） | 契约必须可执行 |
| 参考实现自身也会漂 | 参考实现 `act` 把所有 `ProcedoError` 一律映射 409（原 `todo_center.py:199`），与 SKILL 错误表按类型分型不一致；六条契约测试不覆盖这一条（**批 1 已修**：`_http_errors` 单一映射表 + 统一错误体，新增 `test_error_body_is_unified` 判例） | 引擎面知识要有单一来源 |
| 契约测试有盲区 | `tests/test_todo_center_example.py` 的契约 5 用「非办理人 + 伪造 actor」断言 403，实际被契约 6 的 403 覆盖；真正的伪造场景（**合法办理人**带 `body.actor=他人`）没测 | 判例要能证伪具体机制 |

### 1.2 两刀四象限

| | 只读 | 改状态 |
|---|---|---|
| **引擎面**（正确性依赖引擎语义） | 进包：`contrib/hostkit` 查询组合 / 动作标签与入参 / 证据聚合、`export_mermaid`；**2026-12-31 改判**：`web` 审计路由与整后端随 `examples/web/` 示例源码分发，不进 wheel | 进包：`dispatch_task_action` 派发、`available_actions`、`_http_errors` 错误→HTTP 状态码映射、MCP 21 工具契约核；**2026-12-31 改判**：REST `/v2` 路由与 FastAPI 应用、`examples/web` FastAPI 挂载、MCP stdio 壳均移入 `examples/` 参考工程（随 sdist 分发、可拷改，不进 wheel） |
| **宿主面**（依赖登录 / 业务 / 界面） | 源码分发、拷改：页面、布局、列表、图页 | 源码分发 ＋ 可执行契约：动作按钮、认领、驳回表单、越权 403、卡片回调 |

一句话判据：**必须跟着引擎版本走的 → 进包；必须迁就宿主的 → 源码给出去、用户拥有。**

> **2026-12-31 改判（内核瘦身批 2/3）**：原判「REST `/v2` 与 `contrib.web` 审计面进 wheel」废止。理由：它们绑死 FastAPI/uvicorn，鉴权、路由组织与 Web 框架选型都高度迁就宿主。改为 `examples/rest`、`examples/web`、`examples/mcp/server.py` 参考工程（版本戳 + `procedo assets fetch` / `scaffold new --with` 取码）；无框架依赖的错误映射（`contrib/_http_errors.py`）、MCP 21 工具契约（`contrib/mcp/catalog.py` 等）与表达式词汇加载（`contrib/vocabulary.py`）仍留 wheel。核心依赖同步去掉 fastapi/uvicorn/mcp/apscheduler/alembic（见外部《本期建设边界》2026-12-31 backlog 附录）。

口径说明：本稿的「进包」一律指**进 wheel**。周边资产（模板 / 参考实现 / 卡片适配器 / designer）
**不进 wheel，但随 sdist 分发**（拍板 9、§3.5）——sdist 只下载解包、不安装，用户照样拥有并可改。

## 2. 拍板记录（2026-12-30 逐条确认）

| # | 拍板项 | 结论 | 关键护栏 |
|---|---|---|---|
| 1 | 套件是否要求宿主提供 JSON 三面 | **要** | 字段只强制 `task_id`；world 两档供给；C14 同源判据；不适用项显式豁免且算「未覆盖」 |
| 2 | 参考实现是否进包 | **不进 wheel** | 权威副本留仓库 `examples/todo_center/`；副本头部写版本戳 ＋ sha256；差异检测比对新版本 sdist（依赖 PyPI / 镜像可达，取不到只报本地改动） |
| 3 | designer 怎么给 | **不主动拉取** | 锁文件记来源版本 ＋ 打印取法（`procedo assets fetch` 与 `git clone` 两条）；版本读 `designer/package.json`（现 0.4.0，与引擎同号） |
| 4 | 卡片适配器 | **只做飞书一家**（webhook） | 跨 IM 不变的要点写进 SKILL；不做通用抽象层（**已随 2026-12-31 移除拍板废止**） |
| 5 | scaffold `--apply` | **自动快进**「上游变了且本地未动」的引擎侧文件 | 双哈希判据；工作区必须干净；结束提示跑套件并列冲突清单 |
| 6 | 隐藏动作清单 | **允许显式声明** `hidden_actions` | 只能写配置文件；报告固定打印；必须是 `KNOWN_TASK_ACTIONS` 子集 |
| 7 | 已办 + 撤回面 | **补进参考实现** | hostkit 给 `done_list`；判例 C12；带 `allow_withdraw` 开关 |
| 8 | Node/跨栈 REST 版参考实现 | **暂不处理（挂起）** | — |
| 9 | 周边资产怎么到达 agent / 开发者 | **随 sdist 分发**（瘦身）＋ 包内命令 `procedo assets fetch` ＋ SKILL 增「周边工程怎么取」一节 | sdist 只下载解包、**不安装进 site-packages**（不违背拍板 2 的理由）；必须显式 exclude `designer/node_modules` 等并加打包守卫测试；资产与引擎严格同版本 |

**由拍板 2/3/5 推出、拍板 9 收口的口径**：wheel 里只放**工具与引擎面知识**，不放任何要被用户改造的
资产——骨架模板、参考实现、卡片适配器、designer 一律不进 wheel；但它们**随 sdist 分发**（整仓），
由包内命令 `procedo assets fetch` 按已装版本取回并解包，`procedo scaffold` 从解包目录生成 / 更新
（`--from <解包目录 | 仓库路径 | git URL>`），访问不到时退化为只做本地哈希比对。**「不进 wheel」不等于
「不进 sdist」**——sdist 不安装、不进 site-packages、不覆盖用户代码。

## 3. 分层与打包

### 3.1 资产落位

| 资产 | 形态 | 落点 | 版本锚 | 谁拥有 |
|---|---|---|---|---|
| 引擎面助手（查询组合 / 动作标签与入参 / 越权判据 / 证据聚合 / 错误映射 / 卡片回执语义） | 进 wheel，纯函数 | `procedo/contrib/hostkit/`、`procedo/contrib/_http_errors.py` | 随 wheel ＋ `REQUIRES_PROCEDO_API` | 引擎 |
| 契约（判例） | 进 wheel，可执行套件 | `procedo/contrib/conformance/` | 随 wheel | 引擎 |
| 脚手架命令（不含模板）＋ 资产取用命令 | 进 wheel，工具 | `procedo/contrib/scaffold/` ＋ CLI `procedo scaffold` / `procedo assets fetch` | 随 wheel | 引擎 |
| 骨架模板 / 参考实现 / 卡片适配器 | **不进 wheel**；源码留仓库、**随 sdist 分发** | `examples/todo_center/`、`examples/feishu_card/`（新，后于 2026-12-31 移出）、`scaffold/templates/`（新） | 副本头部版本戳 ＋ sha256；锁文件记 sdist 版本 | 宿主（拷走后） |
| 共享 UI 基座（`static/pui` 四个静态文件） | **不进 wheel**；模板内静态资产，**随 sdist 分发** | 权威源 `scaffold/templates/python-fastapi/static/pui/`；参考实现同步副本 `examples/todo_center/static/pui/`（逐字节守卫） | `manifest.json` 标 `"static/pui": "engine"`（E），随锁文件 sha256 与 `scaffold apply` 自动快进 | 引擎（E）；宿主主题覆写走自有 H 文件（见 [ui-system-design.md](ui-system-design.md)） |
| designer | 源码分发，**不进 wheel**、不主动拉取、**随 sdist 分发** | 仓库 `designer/`（git 跟踪 29 个 src 文件 / 336K；`dist`、`dist-lib` 不入 git） | 锁文件记 sdist 版本；版本读 `package.json` | 宿主 |

**wheel 现状**：`pyproject.toml:78-79` 的 `packages = ["procedo"]`——`examples/`、`designer/`、`skills/`
都不在 wheel 内（拍板 2「不进 wheel」的既有事实基础）。实测 0.3.0 wheel：**448K / 196 条目**
（`procedo` 191 ＋ dist-info 5）。

**sdist 现状**（实测 0.3.0，**15M / ~3300 条目**）：已是整仓——`designer` 2789（其中
**`node_modules` 2751**、`src` 27、**`dist-lib` 2**，其余为配置与文档）、`tests` 234、`procedo` 191、
`docs` 49、`examples` 21（含 `examples/todo_center`）、`migrations` 11、`skills/approval-workflow` 1、
`scripts` 1，另有 `uv.lock` / `llms.txt` / `AGENTS.md` / `alembic.ini` / `.github` 等根文件。

**两个必须治理的问题（拍板 9 的前提）**：

1. `designer/.gitignore` 已写 `node_modules/ dist/ dist-lib/ .vite/ *.local *.tsbuildinfo`，但 sdist
   仍含 `node_modules`（2751 文件，约占全部条目的 83%）与 `dist-lib`——**嵌套 .gitignore 未生效**
   （现象为实测；机制为推断：hatchling 只读根 `.gitignore`）。`pyproject.toml` 现**没有**
   `[tool.hatch.build.targets.sdist]` 段。
2. 因此瘦身必须**显式 exclude**，不能指望 .gitignore：

```toml
[tool.hatch.build.targets.sdist]
exclude = [
  "designer/node_modules",
  "designer/dist",
  "designer/.vite",
  "designer/*.tsbuildinfo",
  "**/__pycache__",
  "**/*.pyc",
]
```

配套**打包守卫测试**（见 §9）：现构 sdist 后断言「不含 `node_modules` / `dist` / `.vite` /
`*.tsbuildinfo`」且「含 `examples/todo_center`、`designer/src`、`skills/approval-workflow`、
（落地后）`scaffold/templates` 与 `conformance`」。`tests/` 与 `docs/` 保留在 sdist（体积小、对
照抄实现有价值）。

### 3.2 hostkit（无头宿主助手）

零路由、零会话、零状态。**停止条件**：一旦需要「记住用户」或「决定下一步跳哪」就停（那是框架）。

| 模块 | 签名 | 回收的引擎面知识 |
|---|---|---|
| `todos.py` | `todo_list(engine, user, *, limit=None) -> list[TodoItem]` | assigned ∪ claimable 的组合与去重；`assignee=""` 才是「仍在池内」；行内带实例事实（`business_key`/`start_user`/`instance_state`/`created_at`） |
| `todos.py` | `done_list(engine, user, *, limit=200)` | 已办查询（`history.task_history(assignee=…)`，`engine/history_service.py:115`） |
| `cc.py` | `cc_list(engine, user) -> list[CcItem]` | 传阅件（`cc_task` 通知行）收件人视角 + 已读事实（`task.list_cc_tasks(recipient=…)`），新→旧 |
| `actions.py` | `ACTION_SPECS: dict[str, ActionSpec]`、`describe_actions(available, *, hidden=())` | 动作中文标签、引擎必填入参、work/dispatch 分组 |
| `guard.py` | `may_act(task, actor, action) -> Decision` | 403 判据：assignee 非空且 ≠ actor → 拒；未认领且非 claim → 放行让引擎候选守卫答 409 |
| `evidence.py` | `evidence(engine, instance_id) -> EvidenceView` | 证据三面（已办 / 路由决策 / 事件）聚合与归一；`RouteItem` 带 `at`/`source`/`mode`、`HistoryItem` 带 `task_type` |
| `errors.py` | `http_status_for(exc)`、`problem_body(exc)` | 与 REST 共用同一张映射表 |
| `cards.py` | `card_receipt(outcome)` | 引擎结果 → IM 回执语义（成功 / 已处理 / 请重试 / 无权） |

**`ACTION_SPECS` 的入参口径**（对齐 `procedo/tasks/action_steps.py`）：`step` 键为
`comment / variables / target / to / users / opinion`；`transfer` 必填 `to`；`assist` / `consult` /
`add_countersigner` 必填 `users`（`_users_of` 容忍 list 或逗号串）；`complete_consult` 的 `opinion`
缺省 `agree`；`reject` 的 `comment` 必填是**宿主策略**（SKILL 契约 4）而非引擎必填——两者在
`ActionSpec` 里分字段表达（`requires` / `policy`）。

**守卫**：`set(ACTION_SPECS) == KNOWN_TASK_ACTIONS`（10 个：complete / reject / transfer / assist /
consult / claim / unclaim / add_countersigner / complete_assist / complete_consult）——动作表新增动作
而无标签 / 入参规格即红灯。`withdraw` 单列：它作用于已办历史行，不在动作表内
（`procedo/tasks/actions.py` 的 `allowed_actions` 不含它；入口 `engine/task_rework.py:61`）。

**已实施（批 1）**：落位 `procedo/contrib/hostkit/`，出参模型集中在 `models.py`（pydantic，宿主
`model_dump(mode="json")` 直出，字段名与参考实现既有 JSON 形状对齐）；`guard.same_person` 供
`todos` 复用（裸 id 与 `user:` 前缀互认）；`describe_actions` 对未知动作**报错**而非静默丢弃
（`ACTION_SPECS` 与词表由守卫锁死，此处报错只为暴露宿主自造动作）；`evidence` 取全量
（`limit=None`——证据面是审计用途，不做 200 条硬顶）。

### 3.3 错误映射单一来源

`status_of` / `error_payload` 抽到（原 `contrib/rest/_common.py`，REST 示例现居 `examples/rest/_common.py` 复用）
`procedo/contrib/_http_errors.py`，rest 与 hostkit 共用；REST 行为与错误体不变（REST 路由表快照守卫
钉住）。现行判据：`exc.status` 显式值 → `NotFoundError` 404 →（`TaskNotAvailableError` /
`DuplicateStartError` / `JobStateError`）409 →（`DefinitionError` / `ConditionError`）422 → 类名兜底表
（`InputContractError` 422、`DefinitionConflictError` 409、`LockConflictError` 409、
`ParticipantCountMismatchError` 422、`ParticipantLimitError` 422、`FormulaError` 422、
`RestRequestError` 422、`RestConflictError` 409）→ 500。

### 3.4 插件位与既有守卫

- 新增 contrib 子包须声明 `REQUIRES_PROCEDO_API`；`tests/test_plugin_compat.py` 的 slots 是**硬编码
  6 项**（`contrib.mcp` / `contrib.hostkit` / `contrib.conformance` / `contrib.scaffold` / `contrib`（cel_vocabulary）/
  `contrib.numeric_vocabulary`）——新增插件位必须同步登记，或把守卫改为自动发现 contrib 子包。
  示例侧传输面（`examples/rest`、`examples/web`）各有自己的兼容声明守卫（`test_rest_api_surface` / `test_web_api_surface`），
  口径与 contrib 相同：主版本与门面一致（`tests/version_tuple.py::api_version_satisfies`）。
- `tests/test_projection_surface.py` 的 `GUARDED_DIRS = ("procedo/cli", "procedo/contrib")` 自动覆盖
  新子包（对内核的直接 import 只准经 `procedo.api`）。
- 公开面快照 `tests/test_api_surface.py` 与死符号守卫 `tests/test_api_dead_symbols.py` 不动
  （hostkit / conformance / scaffold 都不进 `procedo.api`）。

### 3.5 周边资产取用通道（拍板 9）

**问题**：agent 场景只有两样东西——SKILL 与 `pip install procedo`。wheel 纯净（周边资产不在内），
而 SKILL 尚未告诉 agent「周边工程怎么取」；原口径「从仓库取」在 agent 场景有硬伤（git / GitHub
未必可达、版本靠 agent 自己拼）。

**载体＝sdist**：与已装 wheel **严格同版本**的整仓；只需 PyPI（内网镜像可用），不需要 git；
**只下载解包、不安装**，故不违背拍板 2「进包后用户不容易修改」的理由。

**三条命令（agent 视角）**

1. `pip install procedo` —— 引擎；wheel 保持纯净。
2. `procedo assets fetch --dest ./procedo-src [--index-url <镜像>]` —— 按**自身已装版本**
   （`importlib.metadata.version("procedo")`）取 sdist 并解包；不安装、不进 site-packages。
   内部优先走 PyPI JSON API（`/pypi/procedo/<version>/json` 取 `packagetype == "sdist"` 的 URL），
   镜像不支持时回退 `pip download --no-deps --no-binary :all:`。
3. `procedo scaffold new myapp --from ./procedo-src --with todo-center [--with designer]` ——
   从解包目录生成；副本头部写版本戳 ＋ sha256，锁文件记来源。

**为什么不让 agent 自己跑 `pip download --no-binary`**：它会触发构建后端取元数据（依赖网络与
hatchling），且版本号不该由 agent 拼——版本错配是这条链路最容易出的错。

**SKILL 要写的一节「周边工程怎么取」**（批 5 落地；`skills/approval-workflow/SKILL.md` 现 656 行
无此节）：

- **版本对齐**：资产必须与已装引擎同版本（`assets fetch` 自动保证；手工取用
  `importlib.metadata.version("procedo")` 拼版本号）。
- **路径表**：待办中心参考实现＝`examples/todo_center/`；飞书卡片适配器＝`examples/feishu_card/`；
  骨架模板＝`scaffold/templates/`；designer＝`designer/`；契约 world＝`conformance/`（落地后）。
- **三条纪律**：拷进自己的项目再改（不 import 仓库件）；保留副本头部版本戳（否则
  `scaffold check` 判断不了来源）；改完跑 `procedo conformance run`。
- **一条禁令**：不要 `pip install --no-binary :all: procedo` 从源码装——它只会构建 wheel，周边资产
  不会进 site-packages，等于白装还慢。

## 4. 可执行契约（conformance）

### 4.1 强制口径

- 套件是**开发期工具**，不参与宿主请求链路；宿主不跑它就不知道它存在，引擎也不依赖它。
- 判例结果三态：`pass` / `fail` / `skip(waived | unavailable)`。
- 有 `fail` → 退出码非 0；`unavailable`（含宿主未提供三面）**默认也算失败**，除非配置里显式 waiver
  并写理由；waived 仍显示「未覆盖」，**不算通过**。
- 强制程度由「谁跑」决定：引擎仓库 CI 对参考实现**强制全绿**；宿主 CI 由模板给三行 pytest，宿主
  自愿；运行时不存在。

### 4.2 端口配置

```json
{
  "app": {
    "base_url": "http://127.0.0.1:8021",
    "auth": { "type": "query", "name": "as" },
    "routes": {
      "todos":    ["GET",  "/api/todos"],
      "act":      ["POST", "/api/todos/{task_id}/{action}"],
      "evidence": ["GET",  "/api/evidence/{instance_id}"],
      "done":     ["GET",  "/api/done"],
      "withdraw": ["POST", "/api/done/{task_id}/withdraw"],
      "page":     ["GET",  "/"]
    }
  },
  "engine": { "mode": "db", "db_file": "./data/procedo.db" },
  "world":  { "dir": "./conformance", "start": "engine" },
  "hidden_actions": [],
  "allow_withdraw": true,
  "waivers": { "evidence.three_faces": "本应用不提供证据页" }
}
```

- `routes.withdraw` / `routes.page`（及 `done`）可选：分别供 C12、C14 使用，缺省即「未覆盖」
  （内置默认只给 `todos`/`act`/`evidence` 三条参考路径，可选路由不自动填默认值，防误打非预期端点）。
- `engine.mode`：`db`（套件自开 `ProcessEngine` 读真值，SQLite 文件或数据库 URL）、`python`
  （`factory` 路径）、`rest`（宿主挂 `/v2`）。
- `auth`：query / header / bearer 映射 / login 四型——宿主只需回答「怎么以某用户身份访问」。
- 形状最小子集：只强制 `task_id`；`actions` / `claimable` 可选，字段名可用配置映射。
- `hidden_actions` 必须是 `KNOWN_TASK_ACTIONS` 的子集，写未知动作直接报错（防「我漏实现了」伪装成
  「我隐藏了」）。
- **前置条件**：套件会 deploy `__conformance_*` 定义并发起实例，只允许在测试库跑；结束 best-effort
  `remove_instance`（定义 purge 在有实例引用时会拒）。

### 4.3 world（测试世界）

套件自带的固定夹具，使判例可复现、可跨宿主一致；不依赖宿主业务数据。

```
conformance/
├── org.yaml                       标准组织：u_zhang(申请人) u_bob(审批) u_fin1/u_fin2(财务) u_ceo …
└── flows/
    ├── __conformance_simple.json  单人审批：complete / reject / transfer / 加签 / 咨询
    ├── __conformance_pool.json    候选池：claim / unclaim（含 role:finance 组引用）
    └── __conformance_sign.json    会签：多办理人、票数
```

- 组织必需：候选池的组引用要靠目录解析；宿主登录白名单也得认这些用户（参考实现
  `user not in ORG["users"]` → 401）。
- 冻结态 / 模拟实例不需要专门流程：套件用引擎动作造（对运行中实例 pause / suspend；
  `start_process(simulated=True)`）。冻结态＝`FROZEN_INSTANCE_STATES`（paused / suspended）。
- **宿主测试环境必须加载同一份组织**，否则组引用解析不了。
- **供给两档**：`engine`（默认，套件用引擎 `start_process` 起实例，宿主零配合；前提是宿主列表由
  引擎驱动）与 `host`（配置声明宿主业务发起端点——如参考实现 `POST /api/claims`——走真实路径，
  覆盖业务表关联与「发起时引擎报错不落 500」）。scaffold 模板默认 `host` 档，极简宿主用 `engine` 档。

### 4.4 判例表

oracle 一律向引擎取真值，不信宿主自述。

| ID | 判据 | oracle |
|---|---|---|
| C1 `todo.filter_by_user` | 列表 ⊆ 引擎「该用户可见集」，且其 assigned 全在 | `list_tasks(assignee=)` / `(candidate=, assignee="")` |
| C2 `todo.pool_only_unclaimed` | 他人认领后不进我的列表；本人认领后只出现一条 | 引擎任务行 assignee |
| C3 `actions.from_engine` | 返回动作 == 引擎 `available_actions` − `hidden_actions`；空集如实为空 | `TaskInfo.available_actions` |
| C4 `authz.not_assignee_403` | 403，且引擎侧任务未变 | `get_task` 前后对比 |
| C5 `actor.not_forgeable` | **合法办理人**带 `body.actor=他人` → 历史 `acted_by` == 会话身份 | `history.task_history` |
| C6 `reject.reason_required` | 空理由 4xx 且引擎无变化；有理由则落 comment / 变量 | 历史行 + 变量 |
| C7 `idempotent.late_duplicate` | 重复提交 / 已办结后提交 → 4xx（409/404），非 5xx；引擎只有一条已办行 | 历史行计数 |
| C8 `errors.typed_mapping` | 未知动作 4xx；不存在任务 404；引擎错误不落 500 | 状态码 + 错误体 |
| C9 `evidence.three_faces` | 三面存在且条数与引擎严格一致（`events` 须 `==`；已办另核首条 `outcome`） | 三个 history 面 |
| C10 `frozen.empty_actions` | 冻结态实例的待办动作为空且不 500 | 引擎实例态 |
| C11 `simulated.isolated` | 模拟实例任务不进列表 | `include_simulated=False` 语义 |
| C12 `withdraw.own_only_and_one_vote` | 撤回他人已办 / 撤 reject / 冻结态 / 终态实例 → 4xx（409）；一票一撤（重复撤回被拒）；撤回追加 `outcome="withdrawn"` 行且**不改原票**；源节点重建（撤回人重新拿到待办）、下游未完令牌按重跑语义取消/重建（仅当 `allow_withdraw`）；子项前置 `reject`/`complete` 失败或未推进到 `completed` 均判 FAIL 不跳过 | 引擎 withdraw 守卫（`assert_vote_not_withdrawn`）+ 撤回前后 `get_task` / 令牌对比 + 历史行 |
| C13 `card.callback_safety` | 未配置 `app.routes.card` → unavailable（未显式 waiver 即失败）；点击 body 兼容飞书卡片回调（`action.value` 带 `task_id`/`action`，默认动作 `complete`，可用 `app.card.action`/`value_*_key` 改；IM id 经 `app.card.id_map` 映射后发给引擎回调端点）：① 越权点击（open_id 不属于当前办理人）→ HTTP<3 秒（恒要求 <3s）且任务未办结、无新 `agree` 行；② 本人点击 → <3s、HTTP<400、引擎恰 1 条 `agree` 且 `acted_by`（回退 `assignee`）== 当前办理人；③ 迟到点击（办完后再点）→ <3s、HTTP<500、不再新增 `agree`；④ 新实例并发双击两次（`ThreadPoolExecutor` + `Barrier` 同时发送，载荷为真实 v2 `schema="2.0"` `card.action.trigger` 结构）→ 每次 <3s、HTTP<500、`agree` 恰 1 条 | 引擎 `get_task` / `task_history` + 回调 HTTP 状态与 `perf_counter` 实测耗时 |
| C14 `surface.same_source` | 若宿主提供 `routes.page`：SSR 页（HTML 含任务 id）task id 集 == JSON 面；SPA 壳页（HTML 不含任务 id）必须引用同一 `routes.todos` 端点（证伪「两套数据源」）；未配 page → unavailable | 两面 id 集合 / 同源端点引用 |

### 4.5 套件自身的可信度

- **自检（mutation）**：包内 `procedo/contrib/conformance/badhost.py`（9 开关 `BadHost`），仓库守卫测试
  `tests/test_conformance.py` 与 `procedo conformance selftest` 命令：
  基线宿主全绿；`no_user_filter`→C1、`trust_body_actor`→C5、`no_403`→C4、`no_reject_reason`→C6、
  `hardcoded_actions`→C3、`pool_includes_claimed`→C2、`no_evidence`→C9、`card_no_authz`→C13
  **8 个开关精确各打红 1 条**；
  `everything_500` 同属「引擎错误→HTTP 状态映射」轴，精确打红 `{C8, C12}` 两条（两者都要求引擎拒绝
  映射 4xx 而非 500，自测断言精确集合相等，既非空也不误伤其余判例）。
- **world 随 wheel 说明**：`world/` 是套件自带的**测试夹具**（测试工具自有资产，非宿主周边工程），
  随 wheel 分发使 `pip install procedo[conformance]` 开箱可跑；仓库根 `conformance/` 是其逐字节镜像
  （`test_world_repo_mirror_byte_identical` 守卫），供 SKILL 路径表与仓库读者使用。
- **host_start 默认 body**：`world.start="host"` 默认 `{"amount": 8000, "reason": "conformance"}`
  （参考业务流金额 >5000 进财务池，首票批完不到终态，使 C12 撤回主链路可在宿主业务流上成立）。
- **world 覆盖守卫**：world 必须能为 `KNOWN_TASK_ACTIONS` 每个动作造出可用任务、并为两种冻结态造出
  待办——动作表或状态集扩了而 world 没跟上即红灯（思路沿用 `test_node_features_cover_engine_kinds`）。
- **入口**：`procedo conformance run -c procedo-conformance.json`（CLI，不依赖 pytest）；
  `pytest --pyargs procedo.contrib.conformance`（CI）。依赖走 extra `procedo[conformance]`
  （pytest + httpx）。

## 5. 参考实现（不进 wheel）

### 5.1 现状（已核实）

`examples/todo_center/todo_center.py`：单文件 **351 行 / 15,186 字节**；**JSON 三面 + JS 外壳**
（`GET /api/todos`、`POST /api/todos/{task_id}/{action}`、`GET /api/evidence/{instance_id}`、
`GET /` 只是 fetch 这些 JSON 的 HTML）；演示登录 `?as=` / `X-Actor`；
`tests/test_todo_center_example.py`（190 行 / 9 例）用 `TestClient` 走这些 JSON 端点。

### 5.2 要做的三件

1. **改薄**：各端点改调 hostkit（登录、单据表、HTML 留在宿主面）；`except ProcedoError` 一律 409
   改为按类型分型（复用 `_http_errors`）。
2. **补「已办 + 撤回」面**（拍板 7）：`GET /api/done`（`done_list`）+
   `POST /api/done/{task_id}/withdraw`；`allow_withdraw=false` 时不暴露，判例 C12 标未覆盖。
3. **补版本戳**：文件头 `# procedo-reference: todo_center@<version> sha256=<…>`。

**批 1 实施结果（2026-12-30，5237cb3）**：三件全部落地——端点改调 hostkit、错误按类型分型并统一
错误体（宿主自拦 `host.<status>` / 引擎错误类名，前端只认一种形状）；`GET /api/done` +
`POST /api/done/{task_id}/withdraw`（`allow_withdraw=False` 时**不注册端点**、`withdraw_enabled=false`，
页面不出按钮）；版本戳**只写版本**（`# procedo-reference: todo_center@0.4.0`，守卫测试钉住与包版本
一致）——**sha256 不入文件头**（文件无法自含自身哈希），改由 scaffold 锁文件记（§6.2）。

### 5.3 取用与差异检测（不进 wheel 的连带后果）

- 取用：`pip install procedo` → `procedo assets fetch --dest ./procedo-src` →
  `procedo scaffold new <dir> --with todo-center --from ./procedo-src`；无网络时手工拷 + 手工写版本戳。
- `procedo scaffold check`：锁文件哈希 vs 本地副本 → 判断「用户改过没有」（离线可做）；**新版本 sdist**
  里的仓库副本 vs 锁文件哈希 → 判断「上游变了没有」（**需 PyPI / 镜像可达，不可达则降级为只报本地
  改动**）。这比原口径（依赖 git 可达）宽松：内网镜像即可。

## 6. 脚手架与锁文件

### 6.1 产出（E＝engine-owned，H＝host-owned）

```
app/procedo_engine.py        E   装配（org / 词汇 / flows 部署）
app/procedo_host.py          E   可挂载纯 JSON 待办/已办/撤回/证据路由（api_prefix）+ 错误映射
static/pui/                  E   共享 UI 基座（Token / CSS / PUIForm）
app/business.py  schema.sql  H   单据表 + instance_id 一对一
app/main.py                  H   登录占位、业务发起、表单/详情、HTML 壳与路由组装
static/todo-center/          H   默认富待办页面壳（index.html / app.js / todo-center.css，2027-01-01 拍板 A）
flows/*.json  scenarios/*.json  H
conformance/                 E   标准 org + __conformance_* 流程族
tests/test_conformance.py    E   三行：跑套件
procedo-conformance.json     E
README.md  .env.example      H
.procedo/scaffold.lock.json  E   模板版本 + 每文件 owner + sha256
```

命令避开已占用的 `init`（它现在是建库）：`procedo scaffold new | check | apply`。

### 6.2 锁文件格式

```json
{
  "procedo": "0.4.0",
  "template": { "name": "python-fastapi", "version": "1" },
  "source": { "kind": "sdist", "version": "0.4.0", "index": "https://pypi.org/simple" },
  "files": {
    "app/procedo_engine.py":     { "owner": "engine", "sha256": "…" },
    "app/procedo_host.py":       { "owner": "engine", "sha256": "…" },
    "procedo-conformance.json":  { "owner": "engine", "sha256": "…" },
    "tests/test_conformance.py": { "owner": "engine", "sha256": "…" },
    "app/business.py":           { "owner": "host",   "sha256": "…" }
  },
  "designer": { "source": "sdist", "version": "0.4.0" },
  "reference": { "name": "todo_center", "version": "0.4.0", "sha256": "…" }
}
```

### 6.3 check 四态与 apply

| 本地 vs 锁 | 上游 vs 锁 | 状态 | apply 行为 |
|---|---|---|---|
| 同 | 同 | 未变 | 跳过 |
| 同 | 异 | 上游变了 | **快进**（E 才自动快进，H 只报告） |
| 异 | 同 | 本地已改 | 只报告 |
| 异 | 异 | 冲突 | 只报告 + 给 diff |
| 本地无 / 锁无 | 上游有 | 上游新增 `upstream_added` | E **新建落盘并入锁**；H 只报告（本地已有同名同内容归 `unchanged` 补入锁；同名不同内容归 `conflict`） |
| 锁有且本地未改 | 上游无（清单已知） | 上游已删 `upstream_removed` | E **删盘并出锁**；H 只报告；若本地改过归 `conflict` 绝不删 |

护栏（2026-12-31 收紧）：① 只自动动 E 归属的安全同步项（`upstream_changed` / `upstream_added` /
`upstream_removed`），H 文件与冲突永不自动改盘；离线（`--from` 缺省或子树不可读）一律
`upstream_unknown=True`，不报增删态；② 工作区不干净就拒绝（版本控制即回滚手段），无版本控制用
`--dry-run` 看 diff 手工改；③ **仅当未处理清单 `unhandled_conflicts` 为空时才把锁内
`template.version` 推进为上游版本**（有未处理项时已快进文件哈希仍写锁，但模板版本不虚报）；
④ 结束打印「现在跑 `procedo conformance run`」与未处理项清单（区分冲突与上游增删）；⑤
`reference/` 树仅对锁内已有 `reference/` 项（`--with todo-center`）的项目进入上游映射——
未引入的项目不扫上游参考实现，避免把整套参考判成 H 归属上游新增、`unhandled` 永不空而
`template.version` 永不推进（2026-12-31 review 修正）。锁内
`source.version` 读源 `pyproject.toml`、`designer.version` 读源 `designer/package.json`
（缺失记 `unknown`），`assets fetch` 则按完整文件名精确匹配并在每级回退里核验包内版本。

**不做**：三路合并、整应用生成、覆盖 H 文件。

### 6.4 designer 锚定

`--with designer` 只在锁文件记 `{source: "sdist", version}` 并打印取法：`procedo assets fetch --dest
./procedo-src` 后拷 `designer/`，或 `git clone --depth 1 --branch v<version>
https://github.com/joychin/procedo`（或从已有 checkout 拷 `designer/`）；版本判定读
`designer/package.json` 的 `version`（离线可行，现 0.4.0 与引擎同号）。注意 `dist` / `dist-lib`
不入 git；sdist 则由 `hatch_sdist_hook.py` 在打包时现构并强制纳入 `dist-lib`（开放项 3），
宿主经 `assets fetch` 解出 sdist 即可免 Node 直接取 `dist-lib`；走 `git clone` 自取源码时才需
`npm install` + `npm run build:lib`。

## 7. 移动审批（飞书卡片 + 响应式 H5）

> **本节所述实现已按 2026-12-31 拍板整批移出仓库**（`examples/feishu_card/` 与 C13 判例）；
> 以下保留为设计记录。

**形态**：卡片只做轻动作 + 回执，详情走响应式 H5；不做原生 App、不做「procedo 移动端」。

1. **推送**：`OutboxConsumer.poll()` + `IdempotentSink` 消费 `task_created`——载荷已含建卡所需全部
   字段（`task_id / activity_code / task_type / assignee / actor / name / due_at / definition_code /
   business_key / start_user`，`engine/task_actions.py:283`），**无需反查**。候选池任务 `assignee=""`
   需宿主用目录展开收件人。至少一次投递，重复由业务侧幂等兜底。
2. **回调**：验签 → 解析按钮 value → **IM 用户 id → 引擎主体 id 映射（宿主职责；与裸 id + `user:`
   前缀互认口径一致）** → `may_act` → `dispatch_task_action` / REST → 回执。
3. **迟到与过期**：先 `get_task` 判现况；`TaskNotAvailableError` → 「已处理」；卡片交互有效期
   14/30 天，过期回执引导到 H5。

**硬约束**（飞书）：回调 3 秒内必须响应；更新卡片的 token 30 分钟内最多 2 次；一个应用只有一个回调
地址；按钮靠 key/value 区分 → 适配器必须「先回执、后更新」。

**批 4 落地与实测（2026-12-30）**：
- `examples/feishu_card/`（参考实现 H＝宿主面，不进 wheel，随 sdist）模块划分（2026-12-31 Review 修复后）：
  `card_render.py`（卡片 JSON、验签、`TokenBudget` 30 分钟 2 次频控）、
  `card_security.py`（v2 `event.*` / v1 平铺解析、签名 + ±5min 时间窗 + `verification_token` 校验、更新卡片 JSON）、
  `card_store.py`（独立 SQLite `DeliveryStore` 按 `(task_id, recipient)` 持久去重与保存 `sent_at`）、
  `adapter.py`（`FeishuCardAdapter`：outbox 推卡持久去重、候选池 `pool_recipients` 展开、`open_id` 映射、14 天有效期、
  v2 `event.token`/`msg_id` 频控 key、`handle_callback` 返回 `(status, resp_json, defer)`）、
  `h5_pages.py`（响应式 H5 `/m` 与 `/task/{task_id}`，按 `requires`/`policy` 渲染参数输入）、
  `h5_api.py`（H5 JSON 详情/办理逻辑，实例状态精确查、查不到为 `"unknown"`）、
  `feishu_card.py`（FastAPI 宿主：默认强制非空 `encrypt_key` 且 `allow_unmapped_passthrough=False`，`demo_mode=True` 显式演示；
  回调 `defer` 与 `adapter.pump()` 均进 `BackgroundTasks`；各 `.py` 首行均带版本戳）。
- 轻动作口径：卡片只执行 `complete`（直派）与 `claim`（候选池认领）；`reject` 等需理由动作在卡片点击时
  返回引导 H5 的回执且不触发引擎动作（理由与表单在 H5 完成）。
- C13 实测：`world.start="engine"` 与 `"host"` 两档下，`examples/feishu_card` 开 `allow_unmapped_passthrough=False`
  （强制走 `ou_*`→`u_*` 绑定映射）跑 **14/14 全绿、0 waiver**；参考实现 `todo_center` 本身无卡片端点，
  其配置与模板默认显式 waiver C13（模板说明需要时挂 `examples/feishu_card` 并移除豁免）。
- **3 秒预算实测留档**（`tests/test_feishu_card.py` 基准测试，SQLite 文件库，各 150 次事务）：
  `complete` 事务 p50=5.791ms、p95=6.308ms、max=32.029ms；`reject` 事务 p50=2.680ms、p95=3.045ms、
  max=5.076ms——最大耗时约为 3 秒预算的 1%，「先回执、后更新」主要防网络抖动与慢外呼而非本地事务本身。
  未实测项如实记：真实飞书租户公网收发卡片（沙箱无凭证，`sender=None` 走本地台账）；Postgres 下同库并发跑套件。

**范围**：只做飞书一家（webhook 形态；长连接留给宿主），落在 `examples/feishu_card/`（不进 wheel，
随 sdist 分发）；
跨 IM 不变的要点（身份映射 / `may_act` / 已处理回执 / 迟到先查现况 / 3 秒预算）写进 SKILL，作为
第二家 IM 的抄写清单。**不做通用 IM 抽象层**——各家的按钮回调与 token 更新机制差别大，抽象层是
猜的，猜错的抽象比没有抽象更贵。

## 8. 五批切片

| 批 | 内容 | DoD（可证伪） |
|---|---|---|
| 1 ✅ 已落地（5237cb3） | hostkit + `_http_errors` 抽出 + 参考实现改薄 + 已办/撤回面 + `ACTION_SPECS` 守卫 | 达成：既有 9 例契约**断言未改**全绿（另加 4 例：已办/撤回面、撤回关闭、统一错误体、版本戳）；REST 错误映射与路由快照不变；各端点缩到几行 |
| 2 ✅（2026-12-30；C13 随批 4 补齐，本批落地其余 13 条） | conformance（world / port / C1–C12+C14 / 报告 / CLI + pytest 入口）+ 自检 + world 覆盖守卫 | 参考实现全绿（engine/host 两种 world.start + header 鉴权）；BadHost 7 开关精确 1 对 1 + everything_500 精确 {C8,C12}；world 覆盖 10 动作 + 2 冻结态；真 uvicorn HTTP 下 `conformance run` exit 0/1 与 `pytest --pyargs` 13 passed 实测通过 |
| 3 ✅ 已落地（2026-12-30） | scaffold new/check/apply + 锁文件 + `python-fastapi` 模板 + `procedo assets fetch` + sdist 瘦身 exclude + 打包守卫 | 达成：sdist 从 ~15MB/3300+ 条目瘦到 **1.97MB / 685 条目**（0 node_modules/dist/.vite/tsbuildinfo，保留 dist-lib 与周边资产）；真实 sdist → CLI `assets fetch` → `scaffold new` → 真 uvicorn 起服务 → `conformance run` CLI exit 0（报告 ok=True）；模板 CI 测试 0.91s 全绿；四态表与 apply 三条护栏（仅快进 E、git 干净守卫、结束提示跑套件）全测；本地改 E 冲突不覆盖 |
| 4 ✅ 已落地（2026-12-30） | 飞书卡片参考适配器 + 响应式 H5 + C13（14 判例、BadHost 9 开关） | 达成：`tests/test_feishu_card.py` 8 例全绿（模拟回调正常/迟到/越权/双击由 C13 实测 + 飞书验签/open_id 映射/token 频控/先回执后更新/过期与复杂动作引导 H5）；feishu_card 应用在 engine/host 两种 world.start 下 14/14 零豁免通过；BadHost `card_no_authz` 精确只杀 C13；3 秒预算实测留档（complete p95 6.3ms、reject p95 3.0ms） |
| 5 ✅ 已实施（2026-12-30） | SKILL / 手册 / 索引 / 发布说明（含 **SKILL「周边工程怎么取」一节**：版本对齐 / 路径表 / 三条纪律 / 一条禁令） | 达成：`tests/test_skill_recipes.py` 新增守卫覆盖新命令（用 CliRunner 实调 `--help` 证命令存在）、5 个 sdist 路径表项（且校验仓库真实存在）、三条纪律一条禁令与跨 IM 清单要点；`tests/test_sdist_contents.py` 扩展断言 sdist 含 `examples/feishu_card/` 全部文件、`docs/manual/13-surrounding-assets.md` 与 `CHANGELOG.md`；手册第 13 章与 `docs/product/README.md`、`docs/manual/README.md` 已更新 |

依赖：批 1 → 批 2（套件要打宿主，宿主先变薄）；批 2 → 批 3（模板里的 conformance 配置）；
批 2 → 批 4。

### 批次提交索引（每批独立提交、五道门全绿；均用临时索引隔离并行会话「撤回重构 v3」未提交 WIP）

- 批 1：`5237cb3`（hostkit 与 `_http_errors` 等主体）→ `8fbe5a8` / `71c99e4`（C12 拍板 A 判据对齐撤回重构 v3）
- 批 2：`a7e6f89`（conformance 批 2，13 判例 + BadHost 7+1 开关；C13 后于批 4 补齐）
- 批 3：`e6b7697`（scaffold / `assets fetch` / sdist 瘦身与端到端）
- 批 4：`1b7a35f`（C13 + BadHost `card_no_authz` + 飞书卡片与移动 H5，判例总数 14、BadHost 9 开关）
- 批 5：本提交（SKILL / 手册 13 / `CHANGELOG.md` / 索引 / 守卫测试与 selftest 文案收口）

## 9. 测试与验证总纲

| 测试 | 证伪的错误机制 |
|---|---|
| hostkit 单测 | 池内语义 / 去重 / 403 判据 / 错误映射实现错 |
| `ACTION_SPECS == KNOWN_TASK_ACTIONS` | 新动作无标签、无入参规格 |
| 套件自检（BadHost） | 判例空转（永远绿） |
| world 覆盖守卫 | 新动作 / 新冻结态没有判例 |
| scaffold 往返 | 锁与四态判断错；apply 覆盖用户改动 |
| 真实服务冒烟（复用 `tests/test_real_server_smoke.py`） | 只在 TestClient 里绿 |
| 既有守卫 | REST 路由表快照 / 公开面快照 / 投影面纪律 / 插件兼容声明 |
| sdist 打包守卫（`tests/test_sdist_contents.py`，`slow`） | 嵌套 .gitignore 失效 → `node_modules` / `dist` / `.vite` / `*.tsbuildinfo` 再次混进 sdist；或周边资产被误排除 |

## 10. 兼容、迁移、恢复

- **内核零改动**；新增全是 contrib 插件位，公开面 104 符号与 `API_VERSION="1.3"` 不变（hostkit 若需
  新符号则升 minor）。
- `_common.py` 抽出共享映射：REST 行为与错误体不变（快照守卫钉住）。
- 升级＝引擎升级后 `procedo assets fetch`（取新版本 sdist）→ `procedo scaffold check` +
  `procedo conformance run`，得到待补清单；不自动改用户文件。
- 回滚：hostkit / conformance / scaffold 都是新增包，宿主改回旧实现即可；`apply` 只动未改动的
  E 文件且要求工作区干净。
- 在途：套件只在测试库 deploy `__conformance_*` 并发起实例。

## 11. 风险、未知与最小判别动作

| 未知 | 最小判别动作 |
|---|---|
| 套件对非 Python 宿主是否够用（鉴权形态、非 JSON、SSR） | 拿参考实现 + BadHost + 一个 header 鉴权的第二宿主跑一遍，看能否不写宿主代码判红（拍板 8 挂起，故未做 Node 实证） |
| 套件引擎与宿主引擎同库并发写（SQLite 锁 / Postgres） | 用 Postgres URL 对参考应用跑完整套件，记录 LockConflict 出现率 |
| ~~卡片 3 秒预算 vs 动作事务耗时~~（批 4 已实测销账） | SQLite 文件库各 150 次实测：complete p95=6.31ms / max=32.03ms，reject p95=3.05ms / max=5.08ms，远低于 3000ms；仍坚持「先回执、后用 token 更新」防网络与飞书接口抖动 |
| 模板 / 参考实现不进 wheel ⇒ 生成与快进依赖 PyPI / 镜像可达 | 内网镜像跑 `procedo assets fetch --index-url`；镜像不支持 JSON API 时验证 `pip download` 回退；不可达时确认 `check` 降级路径可用 |
| 嵌套 .gitignore 未生效 ⇒ sdist 被 `designer/node_modules` 污染（实测 2751 文件 / 15M） | 现构 sdist 后 `tar -tzf` 断言无 `designer/node_modules`、`dist`、`.vite`、`*.tsbuildinfo`；打包守卫测试入 CI（§9） |

## 12. 开放项

1. **拍板 8 挂起**：Node/跨栈 REST 版参考实现暂不处理。
2. ~~模板是否进包~~ —— **已由拍板 9 收口**：模板**不进 wheel、随 sdist 分发**，`procedo assets fetch`
   取回；不再需要「模板随 wheel 换离线可用」的例外。
3. ~~designer 预构建产物~~ —— **批 3 实施期自主拍板保留（2026-12-30）**：`dist-lib` 仅 2 文件约 668K，
   有意保留在 sdist，让只读嵌入宿主免 Node 工具链直接可用；`tests/test_sdist_contents.py` 显式断言保留。
   （2026-12-31 F-P1-07 收口：由根目录 `hatch_sdist_hook.py` 在 sdist 构建时自动执行 `npm run build:lib`
   （缺 `node_modules` 先 `npm ci`）并 `force_include` 进包，保证干净 checkout 无本地残留也可复现。）
4. ~~索引登记~~ —— **已完成**（2026-12-30 已收录进 `docs/product/README.md` 的「设计稿」清单）。
5. ~~`assets fetch` 的镜像形态~~ —— **批 3 实施升级并实测**：实测发现 uv 创建的 venv **默认没有 pip
   模块**（`No module named pip`），单纯回退 `pip download` 会在 uv 环境直接失败。改为**三级取包链**：
   ① PyPI JSON API → ② **PEP 503 simple HTML 直链解析下载**（无需 pip、不触发 PEP 517 元数据构建，
   内网 simple 镜像普遍支持）→ ③ `pip download --no-deps --no-binary :all:`（自动选 `python -m pip`
   或 PATH 上的 `pip3`）。①②均用本地 HTTP 服务真请求实测；③因不依赖公网，用 mock `subprocess.run`
   单测钉住命令参数与归档收集。公网 PyPI 未实测（仅本地模拟同源接口）。
6. ~~C12 判例口径与撤回重构 v3 冲突~~ —— **已收口（2026-12-30 拍板 A）**：C12 删去「下游有进展 →
   409 并提示改用驳回」，判据改为「仅本人 + 一票一撤 + 源节点重建 / 下游重跑」，ID 随之改为
   `withdraw.own_only_and_one_vote`（原 `..._and_gate` 已名不副实）。理由：判例要能证伪**真实**机制，
   闸门已不存在却写进判据只会逼出 waiver；下游白跑的代价由宿主幂等补偿承担（撤回重构 v3 已把「谁有权
   撤、下游怎么办」划归宿主）。批 1 的撤回面即按此实现（`done_list.withdrawable` 只判行级事实：审批类
   + agree + 本人经办 + 该票未撤过；实例冻结/终态与下游后果交引擎答 409）。

## 依据（外部）

| 依据 | 结论 |
|---|---|
| Camunda（不用 Tasklist，把人工任务带进自有门户/移动端，同一套 REST + form-js）<https://www.camunda.com/platform/use-cases/orchestrate-human-workflows/> | 办理面归宿主 |
| Flowable（可 headless，用自定义 UI 替换 Work/Engage）<https://documentation.flowable.com/latest/develop/fe-introduction> | 办理面归宿主 |
| n8n OEM（把画布暴露给终端用户需单独商业协议、不可白标）<https://n8n.io/oem/> | 整套 UI 嵌进宿主是产品级承诺，不是模板 |
| Temporal Web UI（独立仓库 + 独立服务）<https://docs.temporal.io/web-ui> | 同上 |
| shadcn 拷改代价（逐文件手工打补丁、重跑 add 会覆盖改动）<https://www.matthewswong.com/en/blog/shadcn-ui-component-architecture/> | 拷改路线的补丁形态 |
| copier 更新机制（模板版本化 + update）<https://copier.readthedocs.io/en/latest/updating/> | 脚手架可升级的参照；本稿取「版本化 + 报告」，不取三路合并 |
| K8s conformance（同一套开源套件、用户可复跑、认证随版本更新）<https://www.cncf.io/certification/software-conformance/> | 契约可做成可执行套件 |
| 飞书卡片回调与交互约束 <https://open.feishu.cn/document/feishu-cards/card-callback-communication?lang=zh-CN>、<https://open.feishu.cn/document/common-capabilities/message-card/message-card?lang=zh-CN>、<https://open.feishu.cn/document/feishu-cards/configuring-card-interactions?lang=zh-CN> | 移动审批形态与 3 秒预算 |
