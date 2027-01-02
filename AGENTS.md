# AGENTS.md — 给编码代理（与人类协作者）的工程说明

> 仓库级约定入口：改代码前先读完本文件。范围与语义以 `docs/product/` 现行文档为准；与设计文档冲突时，
> 以《本期建设边界》为准（仓库外，本机路径见「历史与留档」）。本文件只写「代理干活必须知道、且从代码里读不出来」
> 的约定与事实；逐批过程历史不在此文件。

## 构建与测试命令

```bash
uv sync                                   # 安装依赖（Python >= 3.11；dev 组已含示例与传输面依赖）
uv run pytest                             # 默认套件（必须全绿才能提交）
uv run pytest tests/semantics/test_x.py::test_y   # 跑单个测试
uv run pytest examples/org_directory/tests examples/rest/tests examples/web/tests examples/mcp/tests
                                          # 四个示例工程套件：不在默认 testpaths 里，必须显式跑
uv run pytest -m randomized               # 随机结构 / 动作风暴（默认排除；PROCEDO_RANDOM_ITER 默认 30）
uv run pytest -m needs_http               # 真服务器冒烟（默认排除）
uv run pytest -m needs_postgres           # PG 冒烟（默认排除；未设 PROCEDO_TEST_PG_URL 时自动 docker 起删容器）
uv run pytest --cov=procedo --cov-report=term-missing   # 覆盖率＝照明指标，不作提交门禁
uv run python scripts/mutation_probe.py list|verify|run <id>...   # 业务规则变异探针（按需跑，不进门禁；
                                          # verify 静态自检；run 在临时副本里改坏代码并跑测试）
uv run ruff check procedo tests examples migrations     # 静态检查
uv run ruff format --check procedo tests examples migrations   # 格式门（提交前）
uv run ruff format procedo tests examples migrations   # 需要时自动格式化
uv run mypy procedo                       # 类型检查（strict）
uv run lint-imports                       # 分层契约门禁（两条 forbidden 契约，见 pyproject.toml）
uv run python examples/ai_review_demo.py  # 自定义节点 demo

# 设计器（开发模式）：后端是示例工程，引擎缺省进程内内存库，定义事实源=JSON 目录
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
  uv run uvicorn examples.web.app:app --port 8901
# 可选：PROCEDO_DESIGNER_LIB=./designer/dist-lib 挂 /designer-demo（先 npm run build:lib）
cd designer && npm ci && npm run dev      # 前端 http://localhost:5173，/api 代理到 8901
```

CI（`.github/workflows/`，`tests/test_workflows_yaml.py` 守卫 YAML 可解析且 jobs 非空）：

- `gates.yml` 五个 job：`gates`（Python 3.11 / 3.12 矩阵：四道静态门 + 默认套件 + 四个示例套件 + randomized）、
  `http`（`-m needs_http`）、`designer`（`npm ci` + `npm run test`(vitest) + `npm run build`）、`postgres`（PG16 service + `-m needs_postgres`）、
  `audit`（`uv export` + `uvx pip-audit`）。
- `publish.yml`：GitHub Release `published`（或手动）触发——`test` 跑默认套件，`publish` 先跑
  `scripts/pypi_readme.py`（相对链接改 GitHub 绝对地址，仅发布物）再 `uv build`，经 PyPI OIDC 发布（无 token）。

### 本机环境陷阱（都踩过）

- `UV_DEFAULT_INDEX` 指向阿里云镜像：`uv run` / `uv sync` 会把 `uv.lock` 的 URL 全量改写成镜像地址，
  刚发上 PyPI 的版本也解析不到。跑 uv 前 `env -u UV_DEFAULT_INDEX` 并加 `--default-index https://pypi.org/simple`，
  或直接用 `.venv/bin/{python,pytest,ruff,mypy,lint-imports,alembic}`；提交前 `git status` 确认 `uv.lock` 未被改写。
- 根目录残留 `designer.db*` / `procedo.db*` 会让全量套件的竞态测试时红：`tests/conftest.py` 启动即 fail-fast
  （确要带着跑设 `PROCEDO_TEST_ALLOW_ROOT_DB=1`）。这些文件已被 `.gitignore` 忽略，不要提交。
- celpy 构造 Environment 会把进程递归上限抬到 2500（3.11 求值窗口取 max(当前, 6000) 并 finally 恢复）：
  深链爆栈类测试必须显式收紧上限才能确定性触发。
- vite dev 只监听 IPv6 `::1`：用 `localhost` 访问，`127.0.0.1` 连不上。
- 批量改文件不要用脚本 `write_text`（曾把 `kernel.py` 写空）：改文件走 Edit 工具，脚本只做单行替换且先断言。
- 新测试里不要用模块级 `logging.disable(...)`：会静默毒化全量套件里后面的日志测试。
- 本机 `pip.conf` 同样指镜像源；PyPI 的 JSON API 与 `/simple/` 索引各自缓存、先后不定——判断「已可安装」要轮询 `/simple/`。

## 提交与协作纪律

- conventional commits（`feat:` / `fix:` / `test:` / `docs:` / `chore:`），每任务一提交。
- **五道门全绿才允许提交**：pytest + ruff check + ruff format --check + mypy + lint-imports。
- **发版后同步 Gitee 镜像**：`https://gitee.com/teemo/procedo`（main 与 tags 一并推；Gitee 网页端「强制同步」可一键）。
  SKILL 与 scaffold 指引已把它写成大陆网络的资产获取通道——不同步＝装新包拿旧 examples，`procedo validate` 会语义错位。
- 回归测试（修 bug 配套的测试）命名或注释须带来源（issue 号 / 批次号 / 走查发现）——让测试携带「我为什么存在」。
- 难块（会签 / 驳回 / 推进门等）测试先行，先红后绿。
- **行为测试照《引擎测试方法论》写**（`docs/product/testing-methodology.md`，正文一屏、末尾有自查清单）：
  先用一句业务话写出这条测试守的规则——「在什么情况下，谁做了什么之后，什么必须发生、什么必须不变」；
  想三种做错的后果（该做的没做 / 动了不该动的 / 做多了）和用户看得见的东西（按钮、到期时间、提示语）；
  只断言用户看得见的东西，至少带一条「没发生什么」；用 Python 直接写；
  写完把实现按反例改坏一次，确认测试会红（按需做，不进提交门禁；只有一个测试守的规则要补第二个）。
  不要把探索时看到的行为直接写成断言。
- 公开面 `procedo.api` 增删符号是显式动作：同步 `tests/test_api_surface.py` 快照 + 在本文件「当前快照」记一笔；
  `API_VERSION` 增符号＝minor、破坏＝major；插件侧 `REQUIRES_PROCEDO_API` **主版本必须同步**（升 major 后八处声明逐一升级
  ——`procedo/contrib` 六处 + `examples/rest`、`examples/web`；守卫钉主版本：`tests/test_plugin_compat.py`，口径单源
  `tests/version_tuple.py::api_version_satisfies`；只比 `<=` 会让旧 major 的声明静默过关）。
- **并行会话共享同一工作区时不要往共享索引 `git add`**：用临时索引（`GIT_INDEX_FILE`）+ `commit-tree` +
  带旧值校验的 `update-ref` 提交，五道门在「只含本次暂存集」的临时工作树里跑（曾发生两会话互相带走对方暂存内容）。
- 随机套件失败先按种子复现（种子确定性，`PYTHONHASHSEED` 逐个跑）——「单跑绿」不等于偶发噪音。

## 包结构地图（一屏）

```
procedo/                          内核 + 官方插件（wheel 只含这个包）
├── api.py            唯一公开门面（107 符号冻结，API_VERSION="3.0"）——宿主 / 投影 / 插件只准 import 这里
├── definitions/      定义层：node flow definition builtin(九种 kind) builtin_ui builder contract graph
│                     mermaid semantic_diff versioning dry_run call_instance wait_node
│                     + validator*.py 规则组（设计时）与 validator_deploy.py（部署期：查库 / 注册表 / 目录）
├── runtime/          behavior(NodeBehavior + NodeContext 契约) registry(create_registry)
│                     lifecycle(TokenState / InstanceState + 四个状态集常量)
├── expr/             cel(CEL 沙箱 + 护栏) cel_guard catalog(词汇目录 / 保留标识符 / 位点白名单，单源)
│                     context(上下文装配) conditions numeric_ops(整数与小数直接混算)
├── spi/              ports.py：ExpressionFunctions + FunctionSignature / ExpressionFunction（目录协议在 participants）
├── events/           domain(DomainEvent 48 成员) envelope(CloudEvents 信封) consumer(outbox 消费 / 幂等)
├── tasks/            任务语义：behaviors(九种内置行为注册) user_task assign auto_pass countersign reject_flow
│                     candidates vote(表决行口径) facts deadlines anticipate actions(动作表) action_steps wait serial_roster
├── participants/     取人：resolver roster org_directory(Core / Rich 协议 + 静态 YAML 目录) seat_handoff(席位移交)
├── persistence/      db session_scope savepoint orm(唯一再出口) tables/(15 个 Row 按域分片) variable_index
├── engine/           运行时主体，按层拆 8 子包（顶层只有 __init__.py；守卫 tests/test_engine_subpackages_layout.py）
│   ├── pipeline/     命令管线与推进主循环：engine(ProcessEngine) kernel kernel_flow ops command_tail
│   │                 nested_command error_handling context config errors
│   ├── flow/         路由与生命周期：routing branch advance_gate join_gate exit_guard terminate_cascade route_audit
│   │                 declared_hooks fail_hooks flow_result instance_lifecycle instance_result mapping_values cc_support
│   ├── services/     服务面：repository_* runtime_service task_service history_* incident_* message_* job_service
│   │                 definition_lifecycle
│   ├── records/      记录 Mixin：tokens tasks children
│   ├── commands/     写命令：task_actions task_admin task_assist task_cc task_consult task_countersign_add variable_actions
│   ├── subprocess/   子流程：subprocess_fanout(多实例展开) subprocess_mi(按人 / 按数据) subprocess_support
│   ├── withdraw/     撤回重建：task_rework withdraw_hooks withdraw_strategies(策略注册表) withdraw_support
│   └── simulation/   模拟试跑与场景回归：simulation_* scenario_* sim_isolation
├── jobs/             scheduler(APScheduler 惰性导入，缺则提示 procedo[jobs]) strategies(超时策略)
├── cli/              CLI 投影面（只准走 procedo.api）：init graph validate deploy drift retire purge tick demo demo-full
│                     walkthrough + instance / message / task / scenario 子命令组（conformance / scaffold / assets 动态挂载）
├── contrib/          官方插件（内核禁止 import；插件只经 procedo.api 用内核）
│   ├── mcp/          21 工具契约核（零 mcp SDK 依赖）；stdio server 在 examples/mcp
│   ├── hostkit/      无头宿主助手（待办 / 证据 / 守卫）
│   ├── conformance/  可执行契约套件（procedo[conformance]）
│   ├── scaffold/     scaffold new / check / apply + assets fetch（模板随 sdist，不在 wheel）
│   ├── callers.py    预置 service 调用器 sql_execute / http_request——**实现例子**、不做留痕（http 需 procedo[callers]）
│   └── assembly.py vocabulary.py numeric.py _http_errors.py _registry.py   传输面装配 / 词汇扩展 / HTTP 错误映射
├── clock.py          时间戳统一 naive UTC 的唯一出口
└── errors.py         异常体系（ProcedoError 族）
tests/                默认套件：definitions/ runtime/ expr/ semantics/(内核语义逐项) suite/(黑盒验收 + 不变量账本
                      + 随机结构) edge/(竞态) pilot/ pg/(PG 冒烟) + 顶层契约与结构守卫
examples/             模板 JSON + 剧本 + 参考工程（todo_center / org_directory / rest / web / mcp，各带 tests/，
                      不在默认 testpaths）+ org.yaml + pilot + demo 脚本
designer/             流程设计器前端（React Flow + zustand + Vite，源码分发；dist-lib 由 hatch_sdist_hook 现构进 sdist）
scaffold/templates/   python-fastapi 脚手架模板（含 pui 纯 CSS 组件）
conformance/          契约套件的流程与组织样例（flows/ org.yaml）
skills/procedo-integration/   AI 接入引导（SKILL.md＝操作手册：接入顺序 / 资产地图 / 能力菜单 / 红线；指针与篇幅守卫 tests/test_skill_guide.py）
migrations/           Alembic：0001_baseline 与 create_all 同源 … 单 head 0013_instance_independent
docs/                 manual/(13 章) API.md integration.md product/(范围权威) agents-history.md
docs_research/        调研 / 评审 / 拍板记录 / 专项——本地留档，.gitignore 不入库
```

### 改动落点（先改这层，别散着改）

- 新增 / 改节点 kind：`definitions/builtin.py`（wait 在 `wait_node.py`）→ `runtime/behavior.py` 契约 →
  `tasks/behaviors.py` 注册 + 各行为实现 → `tests/semantics/test_lifecycle.py` 的 kind 守卫自动纳入。
- 表达式位点 / 词汇：`expr/catalog.py`（单源）→ `definitions/validator_positions.py`（位点清单）→
  `definitions/validator_conditions.py`。
- 校验规则：设计时 `definitions/validator_*.py`；部署期 `definitions/validator_deploy.py`。
- 任务动作与票数：`tasks/actions.py`（动作表）+ `tasks/vote.py`（表决行口径）+ `engine/commands/*`。
- 事件：`events/domain.py` 枚举（`tests/test_event_surface.py` 守卫：引擎自发事件必须用枚举）。
- 公开面：`procedo/api.py` + 快照 + 本文件「当前快照」。

## 硬约束（违反即打回）

1. **命名**：禁用遗留系统命名反例（Biz*/Do* 前缀、错拼 Service、*Impl 后缀等）；标识符一律英文；
   类禁 Impl / Factory / Manager / Util 后缀。（无自动守卫，靠 review）
2. **引擎核心不得出现节点 kind 的 if/else 分支**——节点语义只经 NodeRegistry → NodeBehavior，
   kind 知识住行为标志（`performs_external_work` / `advances_on_message` / `replay_safe` 等）。
   守卫：`tests/semantics/test_lifecycle.py::test_engine_core_has_no_kind_branches`（kind 清单接注册表单源）。
3. **钩子 / 行为只观察与写变量，不得改变路由**；路由决策只属于引擎 + 条件求值。
4. **TaskHistory（已办）只追加**：驳回复活 = 新任务 + `cause_token_id`；撤回 = 追加 `outcome="withdrawn"` 操作行、不改原行。
5. **所有操作带 actor 归因**（`acted_by`）。引擎不区分人与 AI，也不做鉴权——「谁能办谁的任务」由宿主拦
   （`docs/integration.md` 已写成部署前置条件）。
6. **单文件 ≤ 300 行**（`procedo/` 包；守卫 `tests/suite/test_file_size_contract.py`）；难块测试先行于实现。
7. **范围变化一律记入《本期建设边界》backlog 附录，不直接扩期**（该文档在仓库外，见「历史与留档」）。

## 设计文档（只读，改敏感区前先读）

- 范围权威：`docs/product/README.md`（文档地图）→ `docs/product/engine-v1/`（产品 v1，12 篇）、
  `docs/product/kernel-v2/spec.md`（内核 v2 v2.3：节点语义 / 表达式位点 / 事件面 / REST·MCP 面 / 各轮修订附录）；
  专题设计稿同在 `docs/product/kernel-v2/`。
- 接口与集成：`docs/API.md`（公开面参考）、`docs/integration.md`（表结构 / 迁移 / 超时调度 / 日志 / 部署）、
  `docs/manual/`（13 章使用者手册）、`llms.txt`（AI 入口索引）。
- AI 接入引导：`skills/procedo-integration/SKILL.md`（怎么读宿主、跟用户对齐、拿现成资产、验收；字段/语义等技术细节在 `docs/manual/`）。
- 语义基准来自闭源产品的行为对拍（clean-room：只对齐行为，不搬代码 / 命名；出处材料仅本地留档）。

## 当前快照（2027-01-01）

- 当前版本 `0.6.0`（minor：同步 / 异步收口三批 + todo_center 可挂载化 / 工作台 / 移动端 + designer 子应用挂载 +
  测试方法论与行为修复批；上一发布基线 `0.5.1` tag `v0.5.1`）；
  `API_VERSION = "3.0"`，`procedo.api` 公开面 **107** 符号
  （快照 `tests/test_api_surface.py`，死符号守卫 `tests/test_api_dead_symbols.py`）。
- 内置节点 **9** 种（start / end / user_task / service_task / call_activity / cc_task / branch / assign / wait）；
  领域事件 `DomainEvent` **48** 成员；MCP **21** 工具（`contrib/mcp/catalog.py` 契约核）；保留标识符 **13** 个
  （`expr/catalog.py`：`initiator` / `now` / `prev_task` / `task` / `instance` / `wait` / `subject` / `item` / `index` /
  `error` / `child_total` / `child_completed` / `child_failed`；引擎注入函数 `node()`）。
- 依赖：核心 7 项（pyyaml / pydantic / sqlalchemy / typer / rich / cel-python / jsonschema）；extras
  `conformance`（pytest + httpx + fastapi）、`jobs`（apscheduler）、`migrations`（alembic）、`callers`（httpx，预置调用器例子用）。wheel 只含 `procedo/`；
  周边资产（`examples/` 参考工程、`designer/` 源码、`scaffold/templates/`、`skills/`、`conformance/` 样例、`docs/`）
  随 sdist 分发，宿主用 `procedo assets fetch` / `scaffold new --from` 取用。
- 迁移：Alembic 单 head `0013_instance_independent`（加列**必须带 `_has_column` 幂等守卫**——基线 0001 是 create_all 当前元数据，
  新库建表已含新列，裸加列会撞 duplicate column；不加 `server_default`、不回填，有行表在 SQLite/PG 会拒绝无默认值
  NOT NULL 加列——开发早期无老数据的前提，见迁移 docstring）；旧库升级与链外版本恢复见 `docs/integration.md`。
- 测试规模：默认套件 2318 通过；示例四套件 330
  （org_directory 38 / rest 181 / web 107 / mcp 4）；randomized 3、needs_http 6、needs_postgres 22。
- 内核瘦身六批（拍板记录 `docs_research/内核瘦身外移-拍板记录-2026-12-31.md`，本地留档）：①目录与草稿外移
  ②传输面外移 ③extras 化 ④ORM 分片 ⑤engine 拆 8 子包——全部完成并随 0.5.0 发布；⑥深链递归迭代化已落地
  （显式工作栈，`engine/pipeline/route_work.py`，深直通链调用栈深度与链长无关）。
- **同步 / 异步收口三批**（方案 `docs_research/同步异步实施方案-2026-12-31.md`，本地留档；拍板记录同目录）已全部落地、未发版：
  批 0 `1f8d46f` 删定义顶层 `invocation` + 公开面 108→107（major → 3.0）；批 1 `349bd86` `call_activity` 两属性
  `wait_for_completion` / `independent`（BPM 引擎 模型，不等 + 绑树 ERROR、旧键 `is_synchronous` 部署期 ERROR、
  独立子实例不参与父终止 / 撤回 / 取消级联、MI + 不等按 BPM 引擎 保留）+ `Job` 租约过期即拒不续租 + 迁移 `0013`；
  批 2 `41838fa` `service_task.retry` 当场重试（每次尝试包存档点 + `CommandMark` 复原命令级缓冲，退避不推进引擎时钟）
  + `procedo.contrib.callers` 的 `sql_execute` / `http_request` **实现例子**（不留痕、不新增事件）。
  幂等键字段已拍板不做。破坏性变更清单在 `CHANGELOG.md`「未发布（目标 0.6.0）」升级必读。
  落地后 review 修复批同日提交：重试耗尽保留 handler 抛的错误类型与码（修前 `NodeError` 被包成裸
  `EngineExecutionError`、出错连线按码分流走错分支）、`sql_execute` 列值 JSON 归一（PG 驱动类型）、
  `http_request` 非 2xx 即失败、`REQUIRES_PROCEDO_API` 八处升 3.0 + 守卫钉主版本（见「提交与协作纪律」）。
- **todo_center 可挂载化（拍板 A 首批已落地，未发版）**：E 纯 JSON 待办路由单源在模板 `app/procedo_host.py`
  （`build_router(..., api_prefix="/api")` 只返 router，不写 state / 异常表 / `/`；`install_error_handlers` 宿主显式调），
  参考实现 `examples/todo_center/procedo_host.py` 与 `static/todo-center/` 为逐字节副本（守卫测试钉住）；H 管登录、
  业务单据、表单/详情与 HTML 壳，`static/todo-center` 标 H；默认模板 `/` 内置完整待办页面，
  `--with todo-center` 仅另拷 `reference/` 对照。设计：`docs/product/todo-center-mountable-design.md`。
- **todo_center 工作台完善（2027-01-01，未发版，模板版本 `3`→`4`）**：按 `ui-system-design.md` §4/§5.3/§6、
  参考飞书 aPaaS 待办中心补齐四视图（待办 / 已办 / 我发起的 / 抄送我的）与流程证据检索——下划线筛选 Tab、
  节点 kind 图标、单号/发起人/到期倒计时、横向 Steps 按令牌轨迹着色（驳回重跑 `×N`）、路由审计表
  （时刻/来源节点/条件公式/求值/选中线）、会签票数进度（只计审批类 agree/reject）、审批记录统计 + 头像时间线、
  冻结态提示、主按钮 + 「更多操作」下拉。数据面：hostkit 新增 `cc_list`/`CcItem` 与列表行实例事实
  （`business_key`/`start_user`/`instance_state`/`created_at`）、证据 `RouteItem.at/source/mode` 与
  `HistoryItem.task_type`；E 路由新增 `GET {api_prefix}/cc`、`POST {api_prefix}/cc/{cc_id}/read`；
  H 新增 `GET /api/my-instances`、详情追加 `instance`/`tokens`；BOOT 增 `node_kinds/node_order/flow_name` 与
  `routes.cc/my_instances`，`app.js` 只认 BOOT.routes、不写死 `/api/...`（C14 守卫补断言）。
  `examples/todo_center/static/todo-center/` 与模板逐字节同步；`API_VERSION` 与公开面 107 符号不变。
- **todo_center 移动端入口 `/m`（2027-01-01，未发版，模板版本 `4`→`5`）**：H 路由 `GET /m` 与桌面共用同一
  BOOT 与 JSON 端点；页面壳 `static/todo-center/mobile.{html,css,js}`（H，模板为权威源、示例逐字节副本）——
  底部四 Tab（待办 / 已办 / 我发起 / 我的）、待办内 全部/待我/候选池/抄送 筛选、全屏详情（Steps、会签逐人票行、
  候选池提示、只读单据、路由决策、时间线）、底部动作条与 Sheet（拒绝必填 / 转发协办咨询加签 / 放弃认领 /
  传阅已知悉 / 撤回）、动态发起表单（`/api/form-model`）。`GET /api/instance-detail/{id}` 追加 `pending`
  （未完结待办：会签待投名单 / 当前办理人）；桌面顶栏加「手机端」入口。测试守卫：移动壳逐字节副本、
  `mobile.js` 语法与不写死端点、自定义前缀下 `/m` 同源、生成项目 `/m` 可达。
- **designer 子应用挂载集成（2027-01-01，未发版，模板版本 `5`→`6`）**：`examples/web` 增
  `create_designer_app(engine)`——独立子 FastAPI；`app.mount("/designer", ...)` 后路由 / `app.state` /
  `ProcedoError` 处理器隔离在子树内，不污染宿主。`create_app(designer_lib_dir=...)` / `PROCEDO_DESIGNER_LIB`
  显式挂 `/designer-lib` 与 `/designer-demo`（删 `__file__.parents[2]` 猜仓库根；目录不存在直接报错）。
  模板 E 新件 `app/procedo_designer.py`（示例 `examples/todo_center/procedo_designer.py` 逐字节副本）：
  `mount_designer` 组合「子应用 + 前端产物 + 只读页面 `/designer-view?code=<code>`」，注册函数与产物目录由
  宿主显式传入，两者都就位才下发 `BOOT.designer`；模板 H 新件 `static/designer/view.html`。
  todo_center 桌面详情头 / 移动详情卡在 `BOOT.designer` 就位时渲染「查看流程图 ↗」（纯 URL 跳转，URL 只从
  BOOT 取，不嵌 React / 不共享 store）；`examples/todo_center.create_app` 缺省挂设计器（仓库内 `examples/web`，
  拷出后可用 `designer_register` 注入）。设计器前端：`apiBase` 口径修正为 `/api` **之前**的前缀（误写 `/api`
  时 console.warn）、`configureDesigner` 每次从缺省值复位（修跨挂载粘滞）、非 JSON 错误体保留 HTTP 状态与
  文本片段；顺带修 `examples/web/json_files.resolve_json_path` 根符号链接误判（macOS `/var`→`/private/var`，
  内存库缺省草稿根曾把合法 code 报 400「路径越界」）。
- **引擎测试方法论（2027-01-01 拍板，首批已落地、未发版）**：`docs/product/testing-methodology.md`——目标是把业务规则
  层面的问题都测到。做法：每条规则写成一句话 → 配一个正例、三个反例 → 只断言用户看得见的东西 → 把实现改坏、确认测试会红 →
  登记清单；用五张表（动作 × 什么时候不允许做 / 动作 × 流程结构 / 节点 × 发生了什么 / 会签出口 × 各种票 / service 重试 ×
  错误 × 策略）盘规则，没有「还没探」的格子才算测全；找没列出来的规则靠成批的拒绝测试、按表引导的风暴、agent 进程内探索。
  首批把 38 条规则各改坏一次：35 条有测试守、2 条没人守、1 条靠别处防线拦住、7 条只有一个测试守——`ceb069f` + `a65e8cf`
  补齐这些测试（`tests/semantics/test_withdraw_blind_spots.py`、`test_single_point_second_lines.py`）。
  探针与 52 条变异清单已入库：`scripts/mutation_probe.py`（`verify` 静态自检 + `run` 临时副本改坏并跑测试），
  守卫 `tests/test_mutation_catalogue.py`（清单失效即红灯）。其后「agent 进程内对抗探索」复核 8 条疑点：
  6 条真缺陷已修（`44af7d4`：空目标/咨询误拦协办/转办并席/换棒时限/驳回裸断言/直派 unclaim 按钮），
  2 条按拍板落地（`e6321b9`：暂停恢复顺延 due_at、会签入口即否决按驳回退回）。
- **0.6.0 已发布（2027-01-01）**：tag `v0.6.0`（版本提交 `77859c6`）；GitHub Release 触发 publish
  （run 53101797377：test + publish 双绿，OIDC + 数字证明上传）；PyPI `/simple/` 与 JSON API 均已见 0.6.0
  （描述 0 相对链接、无 `<picture>`）；干净 venv 从官方源 `/simple/` 实装冒烟通过（`__version__=0.6.0`；
  暂停后 `mark_cc_read` 被拒 → 恢复 → 办结走完）。本机用 `uv pip install` 装刚发布的包若报
  「no version of procedo==X」→ 换全新 `UV_CACHE_DIR` + `--index-url https://pypi.org/simple/` 即可。
- **AI 集成 Skill 改为接入手册（2027-01-01，未发版）**：`skills/procedo-integration/SKILL.md` 从 809 行
  参考手册瘦身为约 170 行操作指引（先读宿主 → 用业务话对齐 → 已有应用/从零新建两条路 → 资产地图
  examples/contrib/scaffold → 能力菜单 → 红线 → 验收与文档指针）。技术细节归 `docs/manual/`：
  预置调用器边界补进第 10 章、宿主待办六条契约补进第 13 章；`examples/README.md` 的六条契约链接改指第 13 章。
  旧 `tests/test_skill_recipes.py`（skill 内示例实跑守卫）退役——示例迁出后其覆盖的引擎行为由
  `tests/semantics` 承接；新守卫 `tests/test_skill_guide.py` 钉篇幅（≤240 行）、指针存在、命令真实、
  定义 JSON 不回流 skill、示例片段可解析。
- **AI 集成 Skill 补装配三坑（2027-01-01，未发版）**：SKILL.md 增「装包与取资产时三个容易踩的坑」——
  装完 `pip show`/import 双查实装版本（镜像静默停在旧版且不报错、旧版还带已修的校验误报）、
  `assets fetch` 进 vendor 后立刻排除 pytest 收集（sdist 的 examples/tests 会被收集）、vendor 用完即删
  （sdist 根 `AGENTS.md` 会被部分 coding agent 当作本项目说明自动读入）。新增守卫
  `test_skill_keeps_setup_pitfalls`。来源＝opencode 技能改造之旅对打（归档 `out/opencode-retrofit-20270101/`，
  沙盒 `/tmp/procedo-retrofit-20270101`；用户 review 后坐实：0.5.1 撞上 0.6.0 已修的 reject_target
  可达性误报，属镜像滞后的二次伤害）。
- **表单设计器并入流程设计器（2027-01-01，未发版）**：procedo 表单设计器 React 重写版
  （`procedo_compile_frontend/react`，仓库外）整树迁入 `designer/src/form/`（约 1 万行 +
  导出资产；vite/tsconfig `'@'` 别名指向该子树，内部导入零改写）。统一外壳＝流程/表单双模式
  （`shellStore.ts` 一行状态，无 router——嵌包形态 BrowserRouter 会与宿主路由打架；双面板
  常驻 CSS 隐藏，键盘按当前模式分发；readonly 审计嵌入不出表单模式）。表单持久化＝
  `examples/web/form_routes.py` 四端点（`/api/forms`，文件模式落 `<definitions_dir>/forms/<code>.json`，
  `resolve_forms_dir` 与草稿同构：显式 > 定义目录 forms/ > 库旁 .forms > 临时目录；测试
  `examples/web/tests/test_web_forms.py` 8 例）。流程引用表单＝节点扩展字段 `properties.form`
  （**内核零改动**；start/user_task 属性面板绑定卡 `FormBindingCard`：下拉选/一键新建绑定/跳设计）。
  结合点＝表单数据项面板**合并绑定流程的变量**（文本→单行、数字→数值、布尔→逻辑、list→多选、
  object→长文本；`origin: 'flow'` 只读；拖入即成绑定控件，字段与流程变量同名——条件/取人公式/
  input 契约同源）；`fetchFlowSpec` 双形态取流程（文件 `/api/files`、托管 `/api/definitions`）。
  依赖随迁：antd / @ant-design/icons / @dnd-kit / immer / i18next / dayjs（**不引** react-router /
  idb-keyval / html-to-image）；vitest + jsdom 随迁原版 **211 个单测全绿**，CI designer job 加
  `npm run test`。dev 高度链：index.html 补 `html,body,#root{height:100%}`（守卫只管 index.css；
  lib 嵌入宿主自给挂载点高度，不受影响）；antd `App` 包裹层用 `.procedo-designer-host` 接高度链
  （css 守卫要求顶层选择器以 `.procedo-designer` 开头）。设计稿与验收记录
  `docs/product/designer-form-integration.md`；运行时产物第二批已落地（见下一 bullet）。
- **表单运行时产物（2027-01-01，未发版，表单设计器第二批）**：
  `designer/src/form/features/form-designer/runtime/compileForm.ts` 纯函数把表单文档编译成
  `input`(JSON Schema)+ `form_layout` v1（ui-system-design §6；PUIForm 渲染）；映射口径见
  设计稿 §5——单选/下拉统一落 `select`（PUIForm 词表有 radio 但无渲染分支，会退化成纯文本）；
  多选/关联表单等无 widget 控件跳过并产诊断；条件必填只告警不进 `input.required`；
  span 取控件 `options.span`、缺省回落 PUIForm defaultSpan；分组标题切 sections。
  表单记录加 `compiled` 字段（`workspaceStore` 保存/发布时现算；`form_routes._RECORD_KEYS`
  放行并校验形状）→ 新端点 `GET /api/forms/{code}/runtime`（契约冻结清单 +1，无 compiled
  → 404 提示先保存）；「查看 DSL」抽屉加「运行时产物」页签（实时编译 + 诊断）。
  todo_center `/api/form-model` 消费「flow_code 匹配 + 带 compiled + updated_at 最新」的表单
  （`_compiled_form_for`，目录解析与设计器同源 `resolve_forms_dir`；内存库/拷出宿主回退
  硬编码表单）→ 新增 `tests/test_todo_center_designed_form.py` 3 例、test_web_forms 8→11 例。
  本批 vitest **224**（+compileForm 13 例）。
- **表单 ↔ 流程闭环（2027-01-01，未发版，表单设计器第三批）**：①字段写回流程变量——
  `form/features/form-designer/runtime/flowSync.ts`（纯函数：编译产物里流程变量还没有
  的字段 → 追加项，类型 string/number/boolean/array→list/object；非法标识符名进 skipped）
  + `SyncFlowButton`（头部按钮：绑定流程且有缺字段才出现，确认弹窗列清单；`appendFlowVariables`
  写回流程定义：文件 PUT `/api/files`、托管 PUT `/api/definitions`；`refreshFlowVars` 重拉）。
  ②版本历史 `VersionsDrawer`（头部「版本历史 (N)」：发布快照列表/`roundTripDoc`+`RuntimeForm`
  只读预览/「恢复为草稿」→ `restoreSheetVersion` 写回草稿并重算 compiled，历史行不动）。
  ③模板（scaffold python-fastapi，manifest 6→7）`/api/form-model` 加 `?node=`：节点
  `properties.form`（不带取 start）→ 表单目录（`flows/forms/` 或库旁 `.forms`）命中带
  compiled 记录即下发 `compiled.input + form_layout`；任务表单只认节点精确绑定不模糊兜底；
  无绑定回退宿主 `_claim_form_input()`+`form_layout_store`（宿主业务字段 reason 仍归模板）。
  测试：设计器 vitest **227**（+flowSync 3 例）；`tests/test_pui_base.py` 新增生成项目用例
  （该文件 7/7）；本批默认 2316。冒烟实测：同步 3 字段回写流程 JSON、发布 v1/v2 → 历史
  列表 → 预览 v1 → 恢复 v1 画布回到 3 控件。
- **表单收尾（2027-01-01，未发版，第四批）**：① 设计器「发布」改确认弹窗可填版本备注
  （≤100 字 → `history[].remarks`，版本历史列表显示）；② todo_center 详情页
  `/api/instance-detail/{id}` 接设计器表单产物——有 compiled 时 input 沿用 compiled 并补
  宿主业务字段 `reject_reason`（PUIForm 归入「其他信息」组）、form_layout 用 compiled；
  无产物回退 `DETAIL_FORM_INPUT/DETAIL_LAYOUT`。`tests/test_todo_center_designed_form.py`
  3→5 例。
- **模型驱动：模型（字段）设计（2027-01-01，未发版，第五批）**：设计器三模式（模型设计｜流程设计｜
  表单设计，模式条按此序）——业务模型（业务对象）是字段定义层（对齐飞书 aPaaS 数据表 / procedo业务模型）：
  字段在模型上定义一次（编码/名称/类型/默认值/必填/规则；系统字段 4 个 isSystem 不可删）；表单属于模型
  （数据项面板列模型字段、控件绑模型字段编码、画布新拖控件保存时写回模型）；流程挂在模型上（模型字段
  可同步成流程变量）。后端 `examples/web/model_routes.py`：`/api/models` CRUD 落
  `<definitions_dir>/models/<code>.json`（resolve_models_dir 同构；字段编码合法标识符且模型内唯一；
  契约清单 +4）。前端：`src/ModelMode.tsx`（模型列表/详情/字段表/新建字段/属性弹窗 DataItemPropertiesModal/
  关联表单/关联流程跳转）；workspaceStore 加 `models`、`schemaCodeOf = model_code || flow_code || code`、
  `upsertDataItems/removeDataItem` 按模型路由、`createModel/updateModel/deleteModel/linkFlowModel`、
  新模型自带系统字段；FormMode 新建表单必选模型 +「所属模型」列可跳；FormBindingCard「新建表单」自动
  归流程挂的模型；ProcessSettings「业务模型」区块挂/换/解绑 +「同步 N 个模型字段 → 流程变量」（数值→number、
  逻辑→boolean、附件/子表/复选/多选→list、其余 string；保存写回定义）。表单记录加 `model_code`
  （`form_routes._RECORD_KEYS` 放行——冒烟撞出 422 后补）；流程归属存**模型记录 `flows` 数组**
  （ProcessDefinition `extra=forbid` 写不进根字段）。**UI review 同批修**：ConfigProvider 品牌 token
  `colorPrimary/colorLink=#1456f0` + `button.autoInsertSpace:false`（统一品牌蓝、去「刷 新」插空格）；
  `.form-home > *` 限宽 1180 居中（宽屏表格不再拉散）；删除按钮 title / 全同步提示 / 关联流程间距。
  测试：`test_web_models.py` 6 例 + `test_web_forms.py` +1；示例 web 100→107；设计稿 §7。冒烟实测全链：
  建模型→加字段→属模型建表单（数据项列模型字段）→新控件保存写回模型（`datemyd4hwaodv1z`）→流程挂模型
  （flows=[expense_claim]）→同步 1 字段→`04_expense_claim.json` variables +1。
- **可用性审查（2027-01-01，未发版，第六批）**：按真实任务三模式走查（playwright），修四件：
  ① **未使用字段单击没反应**（与画布「单击或拖拽添加控件」提示矛盾）→ 未使用字段单击直接加绑定
  控件到画布末尾、已使用单击仍选中画布控件（`PalettePanel` onAddDataItem + `DataItemRow` 单击
  分流 + 行 title 写明用法）；② 术语统一：表单设计器侧「数据项」→「字段」（Palette 页签/搜索框/
  controlExists/markEmpty/pickItem/deleteConfirm 等 app locale 文案）；③ 页面标题「procedo ·
  设计器」+ 流程空态 h2「procedo 设计器 · 流程设计」；④ 流程空态上方空 topbar 白带（编辑态
  无打开流程 Topbar 不渲染；readonly 品牌条保留）。**遗留记档**：必填/显示/只读仍是条件串编辑器
  （模型字段「必填」无一键开关）、spec/i18n 个别资产文案未逐条改、刷新回流程空态（无 router 取舍）。
  设计稿 §8（含「审查通过无需改动」清单，下批勿重复查）。
- **表单设计器控件面板瘦身（2027-01-02，未发版）**：左侧控件面板只开放基础控件（单行文本 /
  长文本 / 日期 / 数值 / 单选框 / 复选框 / 下拉单选框 / 逻辑 / 附件 / 超链接 / 下拉多选框 / 电话 /
  时间）与布局控件（分组标题 / 子表 / 描述说明 / 分割线 / 容器 / 标签页），外加 4 个示例插件；
  原版导出 46 种里的地图定位（地址）/ 图片 / 手写签名 / 选人 / 关联表单 / 计算公式 / 关联查询 /
  单据号 / 按钮 / OCR / 电子签章 / AI / 系统字段 / 网页嵌入只有占位壳子、运行时没实现，面板
  不再提供。白名单 `BASIC_PALETTE_TYPES` 在 `designer/src/form/spec/index.ts`（`paletteGroups`
  过滤；`spec/form-palette.json` 导出资产保持原样），旧表单里已有的这些控件照常加载/渲染/编辑；
  守卫 `designer/src/form/spec/palette.test.ts`（3 例）。

- **遗留修复批（2027-01-02，未发版，第七批）**：修上一批记档的三件遗留 + 接通模型字段规则：
  ① **模型字段「必填」一键开关**（`ModelMode.tsx` 字段表 Switch 写 `requiredFormula: 'true'`/清空，
  系统字段不给开关；新建字段弹窗加必填勾选）；② **模型字段级规则接通表单/运行时**——
  `compileForm(doc, schemaFields?)`：字段级静态必填与控件级或合并进 `input.required`（条件式
  告警）、默认值控件级优先回落字段默认；`workspaceStore` 三处编译传 `schemaFieldsFor(record)`
  （模型字段+旧口径表单数据项）、DslDrawer 实时编译同口径；预览 `RuntimeForm fields` +
  `rules.ts fieldRulesByControl`/`rulesOf` 第三参 + `runtimeStore` verify 回落字段级规则
  （模型点必填 → 预览红星 + 提交「此项为必填项」）；**模型字段变更级联重算该模型下所有表单
  `compiled` 并落盘**（`recompileModelForms`——冒烟撞出的真缺陷：改必填不重算，要等每张表单
  再保存才生效）；③ **术语覆盖层** `ui/property/terminology.ts`（`relabel` 把界面上的「数据项」
  换成「字段」，盖属性面板标签与弹窗标题，**spec 资产不动**）+ FormulaEditor/demo/compileForm
  诊断文案；④ **刷新恢复** `src/sessionMemory.ts`（localStorage 记 shell 模式+打开对象、flow
  引用按 fileName/code；App 订阅 defInfo 记录、启动后重开、失败静默落空态；深链优先、readonly
  不参与）。测试：vitest **239**（+12：rules 2、compileForm 4、sessionMemory 3、并行批 palette 3；
  vitest include 放宽到 `src/**`，`sessionMemory.test.ts` 曾因在 src/ 顶层被漏跑）；设计稿 §10。
  实测：开关落盘→预览星号+提交必填→runtime 级联 `required:['amount']`→刷新回模型详情/流程重开 04。
  **注意**：并行会话同日在 `446a7f3` 做了控件面板瘦身（spec/index.ts）；本批改的是运行规则与
  壳层，文件不重叠（AGENTS/设计稿正文合并）。
- **样式注入顺序修复（2027-01-02，用户反馈「表单设计器样式丢了」）**：根因＝`main.tsx`/`embed.tsx`
  把 `import './index.css'` 写在 `App` 之后，index.css 的全局重置 `.procedo-designer *{margin:0;padding:0}`
  后注入、同特异性压掉 `form-designer.css` 的 `.fd-item{padding:4px 8px}` 等规则（迁移起就埋着，
  控件多才显眼）。修法：index.css 提到最前（重置先注入）。**别把 index.css 挪回 App 后面**；
  CSS 作用域守卫只查 index.css 文本，管不到注入顺序。设计稿 §10.5。
- **模型驱动层级修正（2027-01-02，未发版，第八批）**：用户指正「模型是根，表单和流程的字段都来自
  模型」后把流程侧关系扳正。① **流程设置重做**：所属模型（原业务模型）选中即
  `variablesFromModelFields` 同步流程字段（`form/data/modelVars.ts` 纯函数：数值→number、逻辑→
  boolean、附件/子表/复选/多选→list、其余 string、系统字段不进、同名 sample 保留）；有模型时
  「流程字段（来自模型）」只读 chips、**手写流程变量编辑器与「同步模型字段→流程变量」按钮移除**
  （无模型才退回手写变量）；**打开流程自动对账** `store.ts reconcileFlowVarsFromModel`（挂模型才
  生效；不一致就地 mutate 标 dirty+toast；只读不参与；取不到模型不拦打开）。② **删表单→流程
  推送**：SyncFlowButton / flowSync.ts+test / appendFlowVariables / refreshFlowVars 退役——字段
  流转只剩 模型→表单/流程 一条；表单设计器头部加「模型 · XX」chip 跳模型设计。③ **模型详情
  流程区块**：改名「流程」+「新建流程（属于此模型）」弹窗（linkFlowModel 先挂 → 进流程设计
  写最简定义并打开 → 自动按模型字段同步）；**打开流程对话框**卡片标「模型 · XX」。测试：
  vitest **240**（+modelVars 4 −flowSync 3）；设计稿 §11。实测：04 打开显示模型 9 字段/流程字段
  5 只读 chips；新建流程展开即带模型字段；表单头部模型 chip。**注意**：`flow_code` 表单运行时
  绑定与 legacy 手写变量仍保留（兼容旧示例流程/旧表单），新流程一律从模型出。
- **UI REVIEW 批：reset 收缩 + antd token 对齐 pui（2027-01-02，未发版）**：用户反馈「列表/button
  都很怪异」→ 根因②＝`index.css` 的 `.procedo-designer * { margin:0; padding:0 }` 以同特异性
  `(0,1,0)` 且更晚注入压掉 antd v5 的 `:where()` 样式（`.ant-btn` padding 0/height 24、
  `ant-table-cell` 内边距错乱）。修法：`box-sizing` 保留通用；**margin/padding 归零收缩到流程
  设计器子树 `.procedo-designer.designer, .procedo-designer.designer *`**（流程根同时挂 `designer`
  + `procedo-designer` 两类；表单/模型/列表页与全部 antd 不再中招）。**别再把 margin/padding
  加回通用选择器**（CSS 作用域守卫只查顶层选择器，管不到）。`App.tsx` 的 `ConfigProvider` theme
  按 `ui-system-design.md` §3 / `pui/tokens.css` 补齐：品牌 `#1456f0`（hover `#0f49d1` active
  `#0c3da8`）、语义 ok/warn/err `#2ea121/#ff8800/#f54a45`、文字/底色/描边色阶、圆角 6/4/8
  （Modal 12）、`fontSize:13`、控件高 32/28/40、Table 表头 `#f8f9fa`/`#646a73`/边线 `#eff0f1`；
  外壳 .modebar 描边/页签字/激活底、模型关联行描边/必填星同步拉回 token。验证：vitest 240、
  tsc/build/build:lib 通过，逐屏截图+computed 抽查（模型列表/详情、表单列表/画布、流程空态/
  画布、打开弹窗）均对齐。设计稿 §12。

## 下一步与挂账
## 下一步与挂账

1. ~~第⑥批：深直通链推进递归迭代化~~ **已落地（2026-12-31，专项文档有实施状态头）**。
   落地＝显式工作栈 `procedo/engine/pipeline/route_work.py`：`route` 只决策与入队，停靠/完结都是工作项，
   `complete_token_and_route` 末尾单一泵 LIFO 深度优先推进（`_draining` 防泵内重入）；
   `activate(defer_completion=False)` 收束到 mark——嵌套链根「本链跑完再返回」语义保持，
   子流程/MI 逐子启动、驳回复活、管理员手术零调用点改动。两段式/DFS/竞速收尾推迟/汇聚放行/
   钩子与事件顺序全部逐帧对齐；全量套件 + randomized 100 迭代 + edge 竞态 + examples 四套件 + 五道门全绿。
   `test_deep_chain_guard.py` 改钉「长链可跑完」（300 节点 × 栈上限 600、千节点），
   `RecursionError → EngineExecutionError` 兜底保留为残余递归最后防线（`ops.py` 注释同步）。
2. ~~周边下一批：`designer` 子应用挂载集成~~ **已落地（2027-01-01，见上「当前快照」；设计稿
   `docs/product/todo-center-mountable-design.md` §5 已改为落地实录）**。下一步周边方向待拍板（暂无挂账）。
3. **`person_key` 归一批**（2026-12-31 拍板进 backlog、暂不改运行代码）：`unclaim` 认领人核对、
   换棒 `handled_assignees` 过滤、`serial_roster_of` 回填 / 席位去重的拼写敏感问题。
4. 口头挂账（未落设计文档）：批量审批进 0.6.0（发版是否等它就绪未拍，见同步异步实施方案 §6「方案外未拍」）；`tasks/` 改名暂缓。
5. 待拍板：`docs_research/engine-v1空头承诺处置建议-2026-10.md` 六项（business_object / 审计哈希链 / 任务页 /
   docker / webhook / CLI apply）。
5. ~~已知未修观察：`CallActivitySpec.is_synchronous` 引擎零消费~~ → 已随同步异步收口批 1 删除，换
   `wait_for_completion` / `independent` 两属性（BPM 引擎 模型，设计期 / 部署期显式拒绝旧键）。
6. **引擎测试方法论后续**（方法论附录 E，不挡发版）：四张表已盘点完（拒绝 168 格+暂停 12 格 / 结构 56 格还剩
   15 格未探 / 节点×事件 40 点全覆盖 / service 策略 16 组合全覆盖）；探针与 44 条清单已入库。剩余：结构矩阵
   15 格未探 → 风暴按表引导 → agent 进程内探索出疑点 → 规则清单与自动检查、手册承诺句加标记。

## 历史与留档

- 逐批过程历史（2026-10-07 → 2027-01-01）：`docs/agents-history.md`；发布级变更：`CHANGELOG.md`；其余 `git log`。
- `docs_research/`：调研 / 评审 / 拍板记录 / 专项——**本地留档，`.gitignore` 不入库**（新克隆没有这些文件）。
- 仓库外（不入库，本机路径）：《本期建设边界》（范围权威 + backlog 附录）
  `../procedo_compile/out/本期建设边界.md`；同目录另有命名规范、节点抽象与扩展设计、AI 友好设计、
  主流流程引擎借鉴分析、实施规划等早期文档。
