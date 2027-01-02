# AGENTS.md — 给编码代理（与人类协作者）的工程说明

> 改代码前先读完本文件。本文件只写「干活必须知道、且从代码里扫一眼读不出来」的**现行**约定、坑与事实；逐批过程历史不要写进这里（去 `docs/agents-history.md` 或 `CHANGELOG.md`）。
>
> 事实优先级：代码实测 > 根 `docs/manual/`、`docs/API.md`、`docs/integration.md` > `docs/product/` 下的历史设计稿（设计稿正文保留当时原文，文首有阅读说明标过时点）。**产品范围与做不做的拍板权威**在仓库外《本期建设边界》（见「历史与留档」）。

## 构建与测试命令

本机优先直接用 `.venv/bin/` 下的可执行文件，绕开 uv 镜像变量改 `uv.lock` 的坑（详见下节）：

```bash
.venv/bin/pytest                              # 默认套件（testpaths=tests，全绿才准提交）
.venv/bin/pytest tests/semantics/test_x.py::test_y   # 跑单个测试
.venv/bin/pytest examples/org_directory/tests examples/rest/tests examples/web/tests examples/mcp/tests
                                              # 四个示例工程套件：不在默认 testpaths，必须显式跑
.venv/bin/pytest -m randomized                # 随机结构/动作风暴（默认排除；PROCEDO_RANDOM_ITER 默认 30）
.venv/bin/pytest -m needs_http                # 真起 HTTP 服务器冒烟（默认排除）
.venv/bin/pytest -m needs_postgres            # PG 冒烟（默认排除；无 PROCEDO_TEST_PG_URL 时自动起删 docker PG 容器）
.venv/bin/python scripts/mutation_probe.py list|verify|run <id>...
                                              # 业务规则变异探针（按需跑不进提交门；verify 静态自检，run 在临时副本改坏代码跑测试）
.venv/bin/ruff check procedo tests examples migrations
.venv/bin/ruff format --check procedo tests examples migrations
.venv/bin/mypy procedo                        # strict 类型检查
.venv/bin/lint-imports                        # 分层契约门禁（pyproject.toml 里两条 forbidden 契约）
.venv/bin/python examples/ai_review_demo.py   # 自定义节点 demo

# 若必须用 uv：先去掉指向阿里云镜像的环境变量并指定官方源
env -u UV_DEFAULT_INDEX uv sync --default-index https://pypi.org/simple

# 设计器开发模式（后端示例工程，默认内存库，流程定义事实源是 JSON 目录）
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
  .venv/bin/uvicorn examples.web.app:app --port 8901
cd designer && npm ci && npm run dev          # 前端 http://localhost:5173，/api 代理到 8901
# designer/ 内常用命令：npm run test（vitest）/ npm run build / npm run build:lib（产物到 dist-lib/）
```

CI（`.github/workflows/`，`tests/test_workflows_yaml.py` 守卫 YAML 可解析且 jobs 非空）：

- `gates.yml`：`gates`（Py 3.11/3.12：静态四道门 + 默认套件 + 四个示例套件 + randomized）、`http`（needs_http）、`designer`（vitest + build + build:lib 含包入口宿主 React 冒烟）、`postgres`（PG16 service + needs_postgres）、`audit`（uv export + pip-audit）。
- `publish.yml`：GitHub Release `published`（或手动触发）——`scripts/pypi_readme.py` 把 README 相对链接改为 GitHub 绝对链接（只改发布物），`uv build` 后经 PyPI OIDC 发布（无 token），并推 tag 到 Gitee 镜像（镜像同步也看纪律节）。

## 本机环境陷阱（都踩过，别再踩）

- **uv / pip 镜像滞后与改写 lock**：本机环境变量 `UV_DEFAULT_INDEX` 和 `pip.conf` 指向阿里云镜像——镜像同步慢且不报错（会静默装旧版包，连旧版误报一起带回来），且 `uv run`/`uv sync` 会把 `uv.lock` 里的 URL 全量改写成镜像地址。跑 uv 用 `env -u UV_DEFAULT_INDEX` + `--default-index https://pypi.org/simple`，或直接 `.venv/bin/*`；每次跑完 uv 检查 `git status` 确认 `uv.lock` 未改。判断 PyPI 新版是否已可安装要轮询 `/simple/`（它与 JSON API 缓存更新先后不定）；刚发的包本地 uv 报找不到版本时，换全新 `UV_CACHE_DIR` 再试。
- **根目录残留 `procedo.db*` / `designer.db*` 会炸测试**：`tests/conftest.py` 启动即 fail-fast（确要带着跑设 `PROCEDO_TEST_ALLOW_ROOT_DB=1`）。探针脚本起 `examples.rest` 或临时库时一律传 `db_file=':memory:'` 或用 `/tmp` 临时目录，别在仓库根落库。这些文件已在 `.gitignore`，不要提交。
- **celpy 改递归上限**：celpy 构造 Environment 会把进程递归上限抬到 2500（Python 3.11 求值窗口取 max(当前, 6000) 并 finally 恢复）。深链/栈深测试必须显式收紧上限才确定触发。
- **vite 只监听 IPv6 `::1`**：访问用 `localhost`，`127.0.0.1` 连不上。
- **批量改文件不要用 Python `write_text`**（曾把 `kernel.py` 写空）：一律用 Edit 工具改；脚本只做单行替换且先断言。
- **测试里禁模块级 `logging.disable(...)`**：会静默毒化全量套件里排在后面的日志测试。
- **designer 的 `tsc` 本机可能靠父目录假绿**：TypeScript 会向上找 `node_modules/@types`，本机 `/Users/<user>/node_modules/@types/node` 存在时 `node:fs`/`__dirname` 能过、CI（干净的 `npm ci`）报 TS2307。设计器测试或脚本用 Node 内置模块时必须在 `designer/package.json` 显式声明 `@types/node`；排查用 `tsc --noEmit --typeRoots ./node_modules/@types` 只认本地类型。

## 提交与协作纪律

- conventional commits（`feat:` / `fix:` / `test:` / `docs:` / `chore:`），每任务一提交。
- **五道门全绿才允许提交**：`pytest` + `ruff check` + `ruff format --check` + `mypy` + `lint-imports`。改了 `designer/` 前端还要跑 `npm run test` 与 `npm run build`。
- **发版后同步 Gitee 镜像**：`https://gitee.com/teemo/procedo`（main 与 tags 一并推；网页端「强制同步」可一键）。SKILL 与脚手架已把 Gitee 写成大陆网络资产获取通道——不同步＝国内用户 `assets fetch` 拿到旧 examples，`procedo validate` 报新语义错位。
- 回归测试命名或注释必须带来源（issue 号 / 批次号 / 走查发现），说明「这条测试为什么存在」。
- 会签、驳回、推进门等难块**测试先行**（先写红再写绿）。行为测试按 `docs/product/testing-methodology.md` 写：先用一句业务白话写清「谁在什么情况下做了什么之后，什么必须发生、什么必须不变」，只断言用户看得见的界面/按钮/到期时间/待办与状态，至少带一条「什么没发生」断言；写完按需把实现改坏一次确认测试能变红。不要把探索时偶然看到的行为直接照抄成断言。
- **公开面 `procedo.api` 增删符号是显式动作**：同步 `tests/test_api_surface.py` 快照与 `API_VERSION`（加符号升 minor、破坏升 major）并更新本文「当前快照」。`API_VERSION` 升主版本后，8 处插件声明 `REQUIRES_PROCEDO_API` 的主版本必须一起升（`procedo/contrib` 下 `__init__`、`hostkit`、`mcp`、`numeric.py`、`scaffold`、`conformance` 共 6 处 + `examples/rest`、`examples/web` 各 1 处）；守卫 `tests/test_plugin_compat.py` 钉主版本相等（只比 `<=` 会放过跨主版本旧声明）。
- **并行会话共享工作区时不要往共享索引 `git add`**：用临时索引（`GIT_INDEX_FILE`）+ `commit-tree` + 带旧值校验的 `update-ref` 提交，五道门在只含本次文件的临时工作树里跑，避免两会话互带对方暂存内容。
- 随机套件失败先按种子 + `PYTHONHASHSEED` 复现——「单跑变绿」不等于只是随机噪音。

## 什么时候同步改文档（跟代码同一批改，不攒到发版）

**判断总原则一句话**：如果改完之后，用户或 AI **照着原文档抄会报错、走错流程或理解反了**，文档就必须和代码在**同一任务、同一提交**里改完，不等以后补。别改完代码让文档留在旧行为上，也别攒成「一批次后统一刷文档」（实测教训：SKILL 改了验收口径，速查卡和手册还在教旧 CLI，照做必卡住）。

| 什么时候触发（命中任一条就改） | 必须同步检查/更新的文档 |
|---|---|
| **公开接口/参数/返回变了**：`procedo.api` 增删符号或改签名、`EngineConfig` 字段、CLI 命令或选项（注意 `procedo/cli/` 实际参数）、REST `/v2` 路径、`DomainEvent` 成员、MCP 工具、`available_actions` 动作表 | `docs/API.md`、`docs/manual/` 对应章（HTTP/迁移另看 `docs/integration.md`）、根 `llms.txt`、`CHANGELOG.md`「未发布」段；公开符号按纪律节同步 `tests/test_api_surface.py` 与 `API_VERSION` |
| **业务语义、默认值或限制变了**：九种节点行为、退回/撤回/会签票数口径、汇合 `advance_policy`、超时与 Job 租约、组织找人协议、模拟 `simulated` 隔离规则 | `docs/manual/` 对应章节 + `skills/approval-workflow/references/engine-mechanics.md`（机制速查）；影响「AI 怎么接、先确认什么、有哪些坑」的再改 `skills/approval-workflow/SKILL.md` |
| **宿主与周边契约变了**：`procedo_host.py` 路由/BOOT、`hostkit` 函数签名与返回字段、`contrib` 插件接口、`mount_designer`、设计器 `/api/*` 端点、表单/模型记录结构 | `docs/manual/13-surrounding-assets.md`、`docs/manual/10-extend.md`（若属扩展端口）、相关 `examples/*/README.md` 与脚手架模板 README（模板与 `examples/todo_center/` 副本有逐字节守卫） |
| **实测或用户实测踩到「照文档/示例做会踩坑」**：CLI 行为与手册不符、示例参数导致冲突/卡死、函数模块归属写错、示例代码块连抄执行报错 | 立即改 `SKILL.md` 或出错示例所在文档，**并全文搜同一主题的其它文档、速查卡和 README，把互相打架的旧说法一起改掉** |
| **工程命令/流程/结构/硬约束变了**：构建或测试命令、五道门、CI job、依赖 extras、Alembic 迁移约定、包目录布局、本机新踩的环境陷阱 | 更新本文 `AGENTS.md` 对应小节（命令/环境陷阱/包地图/硬约束）+ `docs/integration.md`（迁移或部署项） |
| **规模数字变了**：公开面符号数、节点/事件/工具/表/CLI 命令数、迁移 head、测试通过数基线、设计器路径数 | 改本文「当前快照」与 `AGENTS.md` 包地图数字，并同步 `llms.txt`、README 里引用同数字的位置 |
| **对外入口、获取方式或示例清单变了**：`assets fetch` / `scaffold new --with` 行为、`examples/` 工程增删改名、页面入口、镜像同步约定 | `README.md`、`README.zh-CN.md`、对应 `examples/README.md`、根 `llms.txt` |

**这些情况不用改文档**：

- 纯内部重构（不改公开签名、默认值、路由行为和用户可见结果）、只加内部测试/注释/类型标注、纯代码整理——不用为凑改动硬改文档。
- `AGENTS.md` 只写**现行有效**的事实与坑，不写批次过程流水账（过程去 commit message / `CHANGELOG.md`；`docs/agents-history.md` 已归档冻结不再续写）。
- `docs/product/` 下的历史设计稿正文保留当时拍板时的原文，不回写成现行实现；若被后续改动推翻，去 `docs/product/README.md` 地图和该文文首「阅读说明」标清过时常识即可。

**改完文档怎么验收（必做，别只看文字顺不顺）**：

1. **文档里的 Python 代码块抽出来在 `/tmp` 临时目录用真实引擎原样跑一遍**（别放仓库根落 `procedo.db*`）。`ast.parse` 只查语法，查不出参数名错、import 模块错、无条件顺序执行两行互斥调用等真问题（本次实测都抓到过）；CLI 和 JSON 示例同理，用真实 CLI/定义加载跑一遍。
2. **数字用工具或测试实测**，不凭记忆填（符号数、测试通过数、路径模板数、命令数）。
3. **跑文档守卫测试**：改 SKILL 或速查卡必跑 `.venv/bin/pytest tests/test_skill_guide.py -q`（SKILL ≤240 行、CLI 正则匹配必须真实存在、路径存在、速查卡 JSON 块恰好 2 个且行数 ≤320）。超 240 行时合并同类表格行、去掉重复过渡句来压行数，不许删硬规则或砍成看不懂的缩写。
4. **别把运行期临时产物带进提交**：本地起设计器/示例服务落盘的 `examples/forms/*.json`、`examples/models/*.json`、根目录 `*.db*` 等，除非用户明确要求纳入版本管理，否则保持未跟踪、不 `git add`。

## 包结构地图（现行）

```
procedo/                          wheel 唯一包含的包：内核 + 公开门面 + 官方插件 contrib
├── api.py            唯一公开门面（107 符号冻结，API_VERSION="3.0"）；宿主/CLI/插件只准 import 这里
├── definitions/      定义模型（definition.py，extra="forbid"）、9 种内置 kind（builtin.py、wait_node.py）、
│                     FlowBuilder、mermaid、语义 diff、版本判定（versioning.py）、路由预演（dry_run.py）、
│                     设计期校验（validator*.py）与部署期校验（validator_deploy.py）
├── runtime/          behavior(NodeBehavior/NodeContext)、registry、lifecycle（状态集合常量）
├── expr/             cel.py(CEL 沙箱) cel_guard catalog.py(词汇与 13 保留标识符/13 表达式位点单源)
│                     context.py conditions.py numeric_ops.py(整数与小数混算)
├── spi/              ports.py：ExpressionFunctions / FunctionSignature / ExpressionFunction
├── events/           domain.py(48 个 DomainEvent)、envelope.py(CloudEvents)、consumer.py(OutboxConsumer/IdempotentSink)
├── tasks/            九种节点行为注册与实现、assign/auto_pass/countersign/reject_flow、actions.py(动作表)、
│                     vote.py(表决行口径)、deadlines、anticipate、wait、serial_roster
├── participants/     取人与组织：resolver/roster、org_directory(Core 4 成员 / Rich·OrgDirectoryLike 12 成员协议
│                     与静态 YAML 目录)、seat_handoff
├── persistence/      db/session_scope/savepoint、tables/(15 个 wf_* Row 按域分片)、variable_index
│                     （草稿、表单、模型记录都不在内核建表——草稿与表单/模型在 examples/web 存 JSON 文件）
├── engine/           顶层只有 __init__.py，固定 8 个子包（守卫 tests/test_engine_subpackages_layout.py）：
│   ├── pipeline/     命令管线、ProcessEngine、推进循环（kernel_flow.py；route_work.py 显式工作栈做深链迭代化）、
│   │                 nested_command、error_handling（故障回滚与挂起）、config.py(EngineConfig)
│   ├── flow/         routing、branch、advance_gate、join_gate、terminate_cascade、hooks、flow_result 等
│   ├── services/     runtime/task/repository/history/incident/message/job 服务与 definition_lifecycle
│   ├── records/      令牌、任务、子实例记录 Mixin
│   ├── commands/     complete/reject/transfer/assist/consult/加签/撤回/变量写 等写命令
│   ├── subprocess/   子流程展开与多实例（按人 / 按数据）
│   ├── withdraw/     撤回与重建（withdraw_strategies 策略注册表）
│   └── simulation/   模拟试跑（simulated=True 实例）与场景脚本执行、模拟数据隔离
├── jobs/             超时/调度 Job（APScheduler 惰性导入，缺则提示装 procedo[jobs]）与超时策略
├── cli/              CLI（只经 procedo.api）：18 个顶层命令（conformance/scaffold/assets 动态挂载）
├── contrib/          官方插件（内核禁止 import contrib；插件只经 procedo.api 用内核）
│   ├── mcp/          21 工具契约核（零 mcp SDK 依赖；stdio server 壳在 examples/mcp）
│   ├── hostkit/      无头宿主助手（待办 / 证据 / 守卫，含 cc_list）
│   ├── conformance/  可执行契约套件（13 判例 C1–C12/C14 + 8 个坏宿主自检开关）
│   ├── scaffold/     scaffold new / check / apply 与 assets fetch（模板随 sdist 不在 wheel）
│   ├── callers.py    sql_execute / http_request 工厂——实现例子，不做留痕、不保证业务幂等（http 需 [callers]）
│   └── assembly.py   独立进程装配（PROCEDO_SETUP / PROCEDO_VOCABULARY / PROCEDO_ORG / PROCEDO_CORS_ORIGINS）
└── clock.py / errors.py   naive UTC 时钟 utc_now 与 ProcedoError 异常族

tests/                 默认套件（definitions/runtime/expr/semantics/suite/edge/pilot/pg + 顶层守卫）与 scripts/
examples/              流程模板 JSON + scenario/walkthrough 剧本 + 五个参考工程（todo_center、org_directory、
                       rest、web、mcp，各带 tests/，不在默认 testpaths）+ org.yaml + demo 脚本
designer/              可嵌入流程编辑器框架 + 独立参考外壳（React Flow + antd + zustand + Vite；独立外壳当前可见
                       模型设计 | 流程设计，表单设计经 config.ts 的 FORM_DESIGN_ENABLED=false 隐藏、代码保留）；
                       流程编辑器核心在 designer/src/core/（实例级 store 工厂 + EditorProvider + FlowEditorCore +
                       contract.ts 冻结 TS 契约 + httpAdapter + extensions.ts 扩展点装配 + agentSession.ts 对话 seq 状态机；
                       静态守卫 coreBoundary.test.ts）；样例壳在 src/shells/（DefinitionManagerShell 默认只读兜底、
                       AgentCollabPanel 窄栏收起内部调色板）；双入口分离：src/embed.tsx 免构建主产物用 output.paths
                       指 ./vendor/*.js；src/pkg-entry.ts + vite.pkg.config.ts 本地包入口保持裸 react/react-dom external
                       （防 bundler 双 React）；dist-lib 产物 = 主 ES 包 + pkg ES 包 + CSS + 单一自包含 .es.d.ts +
                       vendor/（4 个固定入口 + hash chunk，chunk 数浮动不写死文件数，build-vendor 自检 + smoke-package 冒烟）
scaffold/              脚手架模板 python-fastapi（manifest.json 当前 version="7"；含 pui 纯 CSS 与 static/todo-center）
skills/approval-workflow/  AI 接入引导 SKILL（SKILL.md + references/engine-mechanics.md + icon.png）
migrations/            Alembic：链无 0005 文件；单 head 0013_instance_independent（15 张 wf_* 表）
conformance/           契约套件样例流程与 org.yaml
docs/                  manual/(13 章使用者手册)、API.md、integration.md、product/(历史规范与设计稿地图)、agents-history.md
docs_research/         调研/评审/拍板记录/专项——本地留档，被 .gitignore 忽略，新克隆没有
```

### 要改某类东西，先改哪一层

- **新增/改节点 kind**：`definitions/builtin.py`（wait 在 `wait_node.py`）→ `runtime/behavior.py` 契约 → `tasks/behaviors.py` 注册与行为实现 → `tests/semantics/test_lifecycle.py` 守卫自动纳入。
- **表达式位点 / 保留标识符 / 词汇**：`expr/catalog.py`（单源）→ `definitions/validator_positions.py`（位点清单）→ `definitions/validator_conditions.py`。
- **校验规则**：设计时放 `definitions/validator_*.py`；要查库/注册表/目录的部署期规则放 `definitions/validator_deploy.py`。
- **任务动作与票数**：`tasks/actions.py`（动作与按钮表）+ `tasks/vote.py`（计票行口径）+ `engine/commands/*`。
- **领域事件**：`events/domain.py` 枚举（`tests/test_event_surface.py` 守卫引擎自发事件必须走枚举）。
- **公开面**：`procedo/api.py` + `tests/test_api_surface.py` 快照 + 本文「当前快照」。
- **待办中心页面与纯 JSON 接口**：权威源在脚手架模板 `scaffold/templates/python-fastapi/`（`app/procedo_host.py`、`app/procedo_designer.py`、`static/todo-center/`），`examples/todo_center/` 下对应文件是**逐字节副本**，有守卫测试——改一处后必须同步另一处，只改 README 文档除外。H 宿主侧（登录、业务单据、页面壳、`todo_center.py`）自由定制。

## 硬约束（违反即打回）

1. **命名直白英文**：不用 `Biz*`/`Do*` 前缀、错拼单词、`*Impl` 后缀；类名不以 `Impl`/`Factory`/`Manager`/`Util` 结尾；不搬闭源对标产品的代码与命名（无自动守卫，靠 review）。
2. **引擎核心不写按节点 kind 分支的 `if/else`**：节点行为差异通过 `NodeRegistry` → `NodeBehavior` 及行为标志（`performs_external_work` / `advances_on_message` / `replay_safe` 等）表达。守卫：`tests/semantics/test_lifecycle.py::test_engine_core_has_no_kind_branches`。
3. **钩子与行为只观察、写变量，不改路由决策**：选哪条线只能由引擎 + 条件求值决定。
4. **已办记录（TaskHistory）只追加不改原行**：驳回复活 = 新任务带 `cause_token_id`；撤回 = 追加 `outcome="withdrawn"` 操作行。
5. **所有写操作带操作人归因（`acted_by`）**：引擎不区分人和 AI，也不做权限校验——「谁能办谁的任务」由宿主/网关拦截（REST 示例接口同样不拦，见 `docs/integration.md` 安全前置条件）。
6. **`procedo/` 包内单文件 ≤ 300 行**：守卫 `tests/suite/test_file_size_contract.py`；拆文件优先按职责拆，不许写压缩成一行的代码糊弄行数。
7. **范围扩张先记外部《本期建设边界》backlog 附录**，不在写代码顺手加未经拍板的新功能。
8. **已被明确否掉的不要做**：不引入顶层 `invocation` 或节点 `is_synchronous`（已删且部署校验显式拒绝旧键）；不给 `service_task` 加引擎级 `idempotency_key` 字段或自动幂等兜底（由宿主 handler/被调用方自理）；不做 `contrib.callers` 留痕或额外 DomainEvent；预置调用器放 `contrib/callers.py` 当实现例子，不进内核契约。开发早期不考虑存量老数据迁移回填，但 Alembic 保持单 head，加列带 `_has_column` 幂等守卫、不带 `server_default`（详见迁移文件 docstring）。

## 设计文档怎么读

- `docs/product/README.md` 是文档地图，逐篇标明「现行可参考 / 部分被后续修订 / 已作废」。
- `docs/product/engine-v1/`、`docs/product/kernel-v2/spec.md` 及同目录专题稿：写于前期拍板阶段，大量路径（如 `procedo.contrib.web/rest`）、表结构（草稿表）、`invocation` / `is_synchronous` / `card_receipt` 已按瘦身收口改掉，**文首阅读说明列了与现行代码的差异**；查当前行为请直接看 `docs/manual/`、`docs/API.md`、`docs/integration.md` 与代码。
- AI 接入引导：`skills/approval-workflow/SKILL.md`（操作手册，不是字段手册；技术细节指向 `docs/manual/`，另有随包 `references/engine-mechanics.md` 供 agent 查阅机制原理）。
- 引擎语义早期参考过闭源产品的黑盒行为对拍（clean-room：只对齐业务可见行为，不搬代码与命名；原始材料仅本地留档）。

## 当前快照（截至 2027-01-02）

- **已发布版本**：`0.6.0`（tag `v0.6.0` 指向 commit `5315252`，2027-01-01；发布流水线双绿，PyPI `/simple/` 与 JSON API 均有 0.6.0，干净 venv 官方源实装与在线 `assets fetch` 冒烟已通过）。
- **公开面与规模**：`API_VERSION = "3.0"`，`procedo.api` **107** 符号；内置节点 **9** 种；`DomainEvent` **48** 成员；MCP **21** 工具；REST `/v2` **40** 个路径模板（41 个操作）；设计器 `/api` 基础 **23** 路径（28 操作），文件模式下再加 3 路径（6 操作）；CLI 顶层命令 **18** 个；保留标识符 **13** 个、表达式位点 **13** 个；`wf_*` 表 **15** 张（另有 6 张 `org_*` 在示例目录库里）；Alembic 单 head `0013_instance_independent`（链中无 `0005`）；变异探针 **56** 条；契约判例 **13** 个（C1–C12、C14）。
- **依赖与分发**：核心依赖 7 个（pyyaml / pydantic / sqlalchemy / typer / rich / cel-python / jsonschema）；extras 为 `conformance`（pytest + httpx + fastapi）、`jobs`（apscheduler）、`migrations`（alembic）、`callers`（httpx）。wheel 只含 `procedo/`；`examples/` 参考工程、`designer/` 源码、`scaffold/templates/`、`skills/`、`conformance/` 样例、`docs/` 均随 **sdist** 分发（由 `procedo assets fetch` / `procedo scaffold new` 取用；`designer/dist-lib` 由构建钩子打进 sdist）。
- **`v0.6.0` 之后未发布的主要净变化（详见 `CHANGELOG.md`「未发布」段）**：
  - 设计器并入表单设计器并加第三模式「模型设计」（顺序：模型设计｜流程设计｜表单设计），确立**模型 → 表单/流程**单向字段流：流程挂模型后变量自动对账只读、模型字段变更级联重算表单 `compiled`；中间批加过的 `SyncFlowButton`/`flowSync.ts` 已删除。流程节点用 `properties.form` 绑表单，表单产物 `input` + `form_layout` 供 `GET /api/forms/{code}/runtime` 与待办中心 `/api/form-model`、`/api/instance-detail/{id}` 消费（模板 `/api/form-model` 支持 `?node=`，manifest 升 `7`）。
  - **表单设计模式暂时隐藏（2027-01-02）**：方案未定，`designer/src/config.ts` 的 `FORM_DESIGN_ENABLED=false` 隐藏顶部「表单设计」页签、表单模式面板、模型页关联表单区/表单计数、流程节点 `FormBindingCard`（经外壳 `nodePanel` 注入槽守卫）；`src/form/` 子树与后端 `/api/forms` 原样保留，改回 `true` 恢复。隐藏时 session 恢复落到流程模式。
  - **designer 框架化批 4a 后复核修复与批 4b（2027-01-02）**：新增定义管理样例壳 `<DefinitionManagerShell />` / `mountDefinitionManager`（默认 `readonly` 兜底，区分 `/api/definitions` 与 `/api/files`）与 Agent 对话协同面板 `<AgentCollabPanel />` / `mountAgentCollabPanel` + TS 纯函数 `agentSession` 状态机 + Python `examples/web/agent_session.py`（`AgentDraftSession` 与 `deploy_confirmed`）；`examples/web` 指定产物目录时挂 `/designer-demo`、`/designer-manager`、`/designer-agent` 三个非 `/api` 便利页（演示页内联脚本有括号平衡与 `node --check` 测试）。修 P0 双 React（本地包默认入口改指裸 react external 的 `.pkg.es.js`，script 主产物保持 `./vendor/` 并另暴露 `./standalone`）与一批 P1（前端发布统一 `body.spec` 直发、纯内存 spec 自动补 `defInfo` 且 saveNow 不下载文件、`fieldOverrides` 嵌套点路径递归、扩展 id 不一致显式抛错、sdist 新鲜度与完整性自检补 `.pkg.es.js`/`react-dom.js`、SKILL/手册/README 同步）。
  - **designer 框架化批 0+1（2027-01-02）**：流程编辑器核心抽离到 `designer/src/core/`（`createEditorStore` 实例级 store、`EditorProvider`、`FlowEditorCore`、`contract.ts` 冻结 `DesignerAdapter`/平铺 `DesignerCapabilities`/扩展点/`DesignerHandle`、`httpAdapter`）；`mountProcedoDesigner` 扩 `spec`/`defaultSpec`/`onSpecChange`/`adapter`/`capabilities`/`paletteKinds` 参数（旧三行用法与 readonly 缺省不变），新增 `<FlowEditor />` 组件；受控 spec 回声抑制 + 整份替换（修 `applySpecJson` Object.assign 删键残留）；**流程变量不再随模型隐式自动对账**（改「从模型导入字段」显式动作，上条的单向自动对账口径已被推翻）；`examples/web/simulation_engine.py` 隔离模拟引擎装配 + 3 条回归。
  - 设计器控件面板白名单 19 个内置项（13 基础 + 6 布局）+ 4 个示例插件追加显示；样式修复（`index.css` 最先 import；margin/padding 归零只限 `.procedo-designer.designer` 子树；antd token 对齐 PUI `#1456f0`）。两条 CSS 铁律细节见 `designer/README.md`「样式与主题」。
  - Skill 更名并瘦身为接入手册（`name: approval-workflow`），补三坑（实装版本双查 / vendor 排除 pytest 收集 / vendor 用完即删）、组织找人确认与大白话规矩、随附 `references/engine-mechanics.md`；并按用户实测反馈修正验收口径（带组织函数流程禁用裸 CLI validate/scenario run，改挂 org 引擎跑 `run_scenario`）、`idempotency_key` 三前提、退回与越权两道闸示例、`evidence` 边界描述；`tests/test_skill_guide.py` 守卫（≤240 行、指针存在、命令真实、无流程定义 JSON、python 块可解析）。
  - 测试方法论第二批：结构矩阵 15 格清零（五张表无未探格）、风暴改按结构矩阵边缘引导、修了两个真缺陷（无来源节点驳回改为干净领域拒绝；子流程实例级 `deadline` 正常物化），探针到 56 条。
  - **designer 框架化批 2+3（2027-01-02）**：`/publish` 可选 body `spec` 直发（不碰 `.drafts`、`?published_by=` 归因）；宿主挂载形态**模拟默认走独立会话引擎**（`simulation_engine=engine` 恢复直连）；前端组件全面走实例 `DesignerAdapter`、按钮显隐统一读平铺能力表、adapter 方法缺失显式置灰；`dist-lib` 增加 React 外置 `vendor/`（只读嵌入零 import map）与自包含 `.es.d.ts`（随后批 4b 又新增 bundler 包入口 `.pkg.es.js`）；`package.json` 本地包元数据（宿主可 `npm install ./designer`）；实例级扩展点 `extensions`/`fieldOverrides`（数据权限面板官方示例）。
  - 测试规模基线：默认套件 **2326** 通过，四个示例套件 **349** 通过（org_directory 38 / rest 181 / web 126 / mcp 4）；designer vitest **282** 通过（2027-01-02 `designer-framework` 合并入 `main` 后实测全绿；`needs_postgres` 未在无 Docker/PG 环境实测过的不写进保证值）。

## 下一步与挂账（只留未完成事项）

1. **`person_key` 归一批**（已拍板进 backlog，暂不改运行代码）：`unclaim` 认领人核对、换棒 `handled_assignees` 过滤、`serial_roster_of` 回填与席位去重对大小写/格式拼写敏感的问题，后续统一口径。
2. **引擎测试方法论收尾**（见 `docs/product/testing-methodology.md` 附录 E）：结构矩阵等五张表已清零；还剩：① 建立规则清单与自动检查、给手册承诺句加标记；② 每次改动作/节点行为后把新增边缘结构持续补进随机风暴世界。第二批对抗探索还留了两个待拍板的语义分叉：咨询动作是否推迟超时兜底（与手册「别拿 consult 挡超时」口径需对齐）、驳回触发闸门条件重评时是否可能让整张实例静默完结。
3. **口头遗留**：批量审批未包含在 0.6.0 中，后续是否单独立项未拍；`procedo/tasks/` 目录改名暂缓。
4. `docs_research/` 下还有 2026-10 前后的待拍板建议（如 business_object、审计哈希链、webhook 等）——多数属早期记录，动工前先对照现行代码确认未被其它批次覆盖。

## 历史与留档

- 逐批过程历史（2026-10-07 → 2027-01-01）：`docs/agents-history.md`（归档冻结，不再往里面续写）；版本级变更：根 `CHANGELOG.md`；提交记录：`git log`。
- 本机工程留档：`docs_research/`（`.gitignore` 忽略，不入库；换机器或新克隆即不存在，正文里的路径不要当成必存在文件写死依赖）。
- 仓库外《本期建设边界》（产品范围与 backlog 拍板权威，不入库）及早期命名、节点抽象、主流引擎对标等文档均在仓库外留档。
