# procedo 集成与部署指南

## 安装与运行

```bash
uv sync                                   # Python >= 3.11
uv run pytest                             # 全量测试
uv run procedo init --db procedo.db       # 初始化 SQLite 库
uv run procedo deploy <template.json>     # 部署定义（版本判定/幂等去重/破坏性清单）
uv run procedo validate examples/01_simple_approval.json
uv run procedo demo-full                  # 全流程 DoD 演示（事件回放）
uv run procedo retire <code>              # 定义退役（purge 物理清除 / drift 文件对账）
uv run procedo instance vars <iid>        # 实例变量面（vars-set 写 / var-history 血缘）
uv run procedo task claimable <user>      # 我可认领的待办（候选关联：具体人 ∪ 组引用经目录展开）
uv run procedo walkthrough examples/04_expense_claim.json --script examples/04_expense_walkthrough.json
                                         # 流程演练台：真实实例逐步走查（每步打印路由决策/变量变化/事件；
                                         # 缺省内存库跑完即弃，--script 给剧本自动走，不给则交互扮演）
```

嵌入使用：宿主项目里 `pip install procedo`（开发本仓库可 `pip install -e .`）后，统一 `from procedo.api import ...`（唯一公开门面，当前版本 `API_VERSION = "3.0"`；直接 import 内部深路径不受兼容承诺保护）。指定库位置写 `ProcessEngine(EngineConfig(db_file="procedo.db"))` 或 `EngineConfig(db_url="postgresql+psycopg://...")`——`ProcessEngine` 构造函数本身只收一个 `EngineConfig` 对象，**Python 引擎本身不读 `PROCEDO_DB`**，环境变量是由下面列出的外围壳（CLI、REST/MCP 示例进程、Alembic）读取后转成引擎配置的。

依赖与 extras（按 `pyproject.toml` 实测）：

| 安装方式 | 装了什么、什么时候用 |
|---|---|
| `pip install procedo`（核心） | 只带 7 个核心依赖：`pyyaml`、`pydantic`、`sqlalchemy`、`typer`、`rich`、`cel-python`、`jsonschema`。`ProcessEngine`、SQLite/PostgreSQL 连接（PG 需自带驱动如 `psycopg[binary]`）、定义校验、任务办理全可跑 |
| `pip install 'procedo[jobs]'` | 加 `apscheduler`：进程内后台定时轮询 `engine.jobs.start(...)` 用；手动 `engine.jobs.tick()` / `procedo tick` 不装它也能用 |
| `pip install 'procedo[migrations]'` | 加 `alembic`：宿主用 Alembic 管理数据库结构升级用 |
| `pip install 'procedo[callers]'` | 加 `httpx`：使用 `procedo.contrib.callers.http_request` 预置 HTTP 调用例子用（`sql_execute` 只用核心 SQLAlchemy，不需要它） |
| `pip install 'procedo[conformance]'` | 加 `pytest` / `httpx` / `fastapi`：跑宿主契约测试套件 `procedo.contrib.conformance` 用 |
| 外围示例自装 | FastAPI / `uvicorn`（`examples/rest`、`examples/web`）和 `mcp>=1.10.1,<2`（`examples/mcp` stdio 服务）不随核心安装自动带入，用哪个示例就在宿主里装哪个 |

## 改名切换说明（flowork → procedo，v0.3.0）

v0.3.0 起产品由 flowork 改名 procedo（拉丁语「我推进」，process 的词根祖先），
全量零兼容硬切、无过渡期。本节仅服务从 ≤0.2.0 老包升级的场景；新接入直接看「新」列即可：

| 面 | 旧（≤0.2.0） | 新（≥0.3.0，当前仍生效） |
|---|---|---|
| Python 包 | `import flowork` / `from flowork.api import …` | `import procedo` / `from procedo.api import …` |
| 异常基类 | `FloworkError` | `ProcedoError` |
| CLI 命令 | `flowork …` | `procedo …` |
| 环境变量前缀 | `FLOWORK_...`（如 `FLOWORK_DB`、`FLOWORK_ORG`、`FLOWORK_SETUP`） | `PROCEDO_...`（如 `PROCEDO_DB`、`PROCEDO_ORG`、`PROCEDO_SETUP`；每个变量由哪个外围进程读取见后文「环境变量速查」） |
| REST actor 头 | `X-Flowork-Actor` | `X-Procedo-Actor` |
| 日志根命名空间 | `logging.getLogger("flowork")` | `logging.getLogger("procedo")` |
| MCP server 名 | `flowork` | `procedo` |
| 默认库文件名 | `flowork.db` | `procedo.db` |
| 扩展包兼容常量 | `REQUIRES_FLOWORK_API` | `REQUIRES_PROCEDO_API`（当前引擎主版本为 `3`，插件须声明 `"3.0"` 或 `"^3.0"` 口径） |
| designer 嵌入 | `mountFloworkDesigner` / `flowork-designer.es.js` | `mountProcedoDesigner` / `procedo-designer.es.js` |

- **数据库零迁移**：表名（`wf_*`/`org_*`）与 schema 全部未动，存量 `flowork.db`
  手动以 `PROCEDO_DB=/路径/flowork.db`（或 `--db`）指向即可沿用。
- **CloudEvents source 按事实记录**：新事件 `source=procedo://{engine_id}`，历史行
  保留 `flowork://` 旧值不回填；消费方如按 source 前缀过滤，两者都需识别。
- **日志接入**：宿主 handler 的挂载名从 `"flowork"` 改为 `"procedo"`（配方见下节）。

## 表结构（SQLite，可平迁 PostgreSQL）

内核 15 张 `wf_*` 表定义在 `procedo/persistence/tables/`（按域分片），统一经 `procedo/persistence/orm.py` 再导出：

| 表 | 内容 |
|---|---|
| wf_process_definition | 定义（code+major+revision、content_hash、发布后不可变） |
| wf_process_instance | 实例（definition_snapshot 快照；version 乐观锁；deadline_at；result 结果信封 JSON；simulated=模拟隔离标记；parent_index=多实例子流程迭代序；independent=独立子实例标记（不参与父级联，创建时定格）） |
| wf_token | 令牌（会签三计数：item/approve/disapprove；reject_flag；serial_roster 串行当轮名单；count_base_token_id 撤回重建继承基数） |
| wf_task / wf_task_history | 待办（活表，办结/取消即从活表移除归档）/ 已办（只追加不删改，驳回复活新增行并带 `cause_token_id` 溯源，撤回追加 `outcome="withdrawn"` 行） |
| wf_cc_task | 传阅件（含已读标记） |
| wf_identity_link | 候选关联（候选人/候选组展开关联，供认领与候选查询） |
| wf_event_outbox | 领域事件表（CloudEvents 载荷，投递成功写 `delivered_at`） |
| wf_job / wf_incident | Job 表（超时调度 `job_kind='schedule'` 与外部 worker 任务 `job_kind='worker'` 共用一张表，靠状态机与租约管理）/ 故障单（实例异常或 Job 死信产生，状态 `open`/`resolved`） |

补充说明（按当前模型实测）：

- `wf_message_buffer` / `wf_message_subscription` | 消息缓冲（带 TTL 过期时间）/ 等待节点订阅（记录关联键与状态）。
- `wf_variable_index` | 变量检索索引（定义里标了 `searchable: true` 的变量写入可检索值）。
- `wf_variable_history` | 变量变更血缘（改前/改后值与修改人 `actor`；`source` 区分来源，如 `engine`、`task_output`、`task_reject`、`external_update`、`node_assign`、`node_error_mapping`）。
- `wf_route_decision` | 路由决策审计（逐条件边求值结果、是否选中 `selected`、求值时变量快照；`on_error` 走错线时另记 `mode='on_error'` 行——模拟报告与详情页「为什么走这条线」的数据来源）。

目录表（6 张 `org_*`：`org_unit` / `org_user` / `org_role` / `org_role_assignment` / `org_delegation` / `org_directory_audit`）已外移至参考实现 `examples/org_directory/`（独立 `Base`，`open_directory(url)` 装配；不进 wheel、不随内核建表）。内核建表（`engine.create_schema()` 或 Alembic 基线）**只建上表 15 张 `wf_*`**；宿主接自有组织库时实现 `EngineConfig.org` 接口（最低要求 `CoreOrgDirectory`：三个方法 `is_member` / `snapshot` / `delegation_of` 加属性 `admins`）即可。示例目录读面带进程内缓存（写操作清缓存失效）；`admins` 取 `org_role` 中 `admin` 角色的持有人（与表达式 `to_admins` 兜底同源）。

## 库迁移（Alembic）

基线迁移与引擎启动建表（`engine.create_schema()` 走 `create_all`）同源同构——两条路殊途同归；增量变更走 Alembic
（完整操作手册另见 `docs/manual/11-deploy.md`）：

```bash
PROCEDO_DB=/path/prod.db uv run alembic upgrade head    # 空库建全表 / 有库升级（当前 head = 0013_instance_independent）
PROCEDO_DB=/path/legacy.db uv run alembic stamp 0001_baseline  # 旧库先对齐基线（确认该库确为基线结构后）
PROCEDO_DB=/path/legacy.db uv run alembic upgrade head          # 继续跑 0002+ 增量迁移补缺失列/索引
PROCEDO_DB=/path/prod.db uv run alembic revision -m "..."  # 新增量迁移
```

> 不要直接 `stamp head`：那会把版本标记直接写成最新版本号，中间各增量迁移的存在性守卫被整体
> 跳过——早于 simulated/activity_code 等列的旧库可能永久缺列。
>
> **表数核对**：刚用空 SQLite 文件实测 `alembic upgrade head`，链为
> `0001 → 0002 → 0003 → 0004 → 0006 → 0007 → 0008 → 0009 → 0010 → 0011 → 0012 → 0013`，
> 跑完 `alembic_version = 0013_instance_independent`，库里共 16 张表＝**15 张 `wf_*` + `alembic_version`**。
> 迁移链里**没有 `0005`**（原 0005 只改过已退役的草稿表，在 0.5.0 移除）；`0007` 建的 `wf_designer_scenario` 又在 `0009` 删掉，
> 所以新库不会有设计器场景表。`engine.create_schema()` 走 `create_all` 同样建 15 张 `wf_*`（不含 `alembic_version`）。

**常规从 PyPI 0.4.0 升级**：`0005` 是 0.4.0 迁移 head（`0010_instance_result`）的祖先节点，
正常执行过 0.4.0 迁移的库只在 `alembic_version` 记录 `0010_instance_result`，直接
`PROCEDO_DB=/path/prod.db uv run alembic upgrade head` 即可沿 `0010 → 0011 → 0012 → 0013` 升级。
`0013_instance_independent`（加 `wf_process_instance.independent` 列）带幂等守卫（基线 create_all 已含则跳过）、
不加 `server_default`、不回填：表里已有实例行时 SQLite / PostgreSQL 都会拒绝无默认值的 NOT NULL 加列——按「开发早期、
无老数据」前提处理，带实例数据的旧开发库请重建。
三点说明：
1. **旧 `org_*` 目录表原样保留**：0.4.0 库里的 6 张 `org_*` 表结构与新示例 `examples.org_directory`
   完全一致；继续用示例的 `DirectoryStore` 装配即可保留原有目录数据，内核不再读写它们。
2. **退役草稿表不自动 DROP**：`wf_designer_draft` 已从内核模型移除，但迁移不会自动删表（避免误删数据）。
   库里的旧草稿行**也不会自动迁移成文件草稿**——0.5.0 起草稿改存文件目录（web 示例的 `drafts_dir`，
   缺省 `<definitions_dir>/.drafts` 或文件库同级 `.drafts/`）。有未发布草稿请先在旧版导出重建；
   确认不再需要后再手动执行 `DROP TABLE IF EXISTS wf_designer_draft`。
3. **`alembic check` 的已知差异属预期**：从 0.4.0 升级后若跑 `alembic check`，会报 7 张表
   （6 张 `org_*` + `wf_designer_draft`）及 org 表 3 个索引的 `remove_table` / `remove_index` 提示——
   因为它们已不属于内核共享元数据，**内核自有表零结构差异**。这是外移设计的结果，不要据此自动删表。

**特殊：版本标记停在 `0005_draft_layout` 的库**：迁移 `0005`（designer_draft layout 列）在 0.5.0
中删除（链改为 `0004_drop_agent → 0006_event_order`），stamped `0005_draft_layout` 的库直接
`upgrade head` 会报 `Can't locate revision identified by '0005_draft_layout'`。恢复路径如下
（`0005` 只给草稿表加过 `layout` 列，回退标记到 `0004` 后重跑 `0006+` 不会跳过任何非草稿表结构；
**`--purge` 必须加**——不加时 `stamp` 自己也会因找不到库中现版本 `0005_draft_layout` 而报错；以下命令已实测）：

```bash
# 1. 先删已废弃的草稿表（确认无需保留其中草稿数据；PROCEDO_DB 支持文件路径或完整 URL）
PROCEDO_DB=/path/prod.db uv run python -c "import sqlalchemy as sa, os; \
  u = os.environ['PROCEDO_DB']; u = u if '://' in u else 'sqlite:///' + u; \
  e = sa.create_engine(u); c = e.connect(); \
  c.execute(sa.text('DROP TABLE IF EXISTS wf_designer_draft')); c.commit(); c.close()"
# 2. --purge 忽略库中无法定位的 0005 标记，直接重写为现链上的 0004
PROCEDO_DB=/path/prod.db uv run alembic stamp --purge 0004_drop_agent
# 3. 正常升级到最新 head（0013）
PROCEDO_DB=/path/prod.db uv run alembic upgrade head
```

连接串解析规则（`procedo/persistence/db.py::url_from_value`）：含 `://` 的字符串视为完整数据库 URL，否则按 SQLite 文件路径处理。
**谁从哪里读连接串，一张表看明白（避免最常见的「配了环境变量却不生效」坑）**：

| 使用入口 | 怎么指定数据库 | 是否读 `PROCEDO_DB` |
|---|---|---|
| Python 嵌入 `ProcessEngine(EngineConfig(...))` | `EngineConfig(db_file="procedo.db")` 或 `db_url="sqlite:///..."` / `"postgresql+psycopg://..."` | **不读**（纯代码配置） |
| Alembic（`alembic upgrade head` 等） | `PROCEDO_DB=/path/db` 环境变量（或 `alembic.ini` 里显式 `sqlalchemy.url`，显式配置优先） | **读**；未设时默认当前目录 `procedo.db` |
| REST 示例独立进程（`examples.rest.app:app`） | `PROCEDO_DB=/path/db` 环境变量 | **读**；未设时默认当前目录 `procedo.db` 并打 warning 日志 |
| MCP stdio 示例（`examples.mcp.server`） | `PROCEDO_DB=/path/db` 环境变量 | **读**；未设时默认当前目录 `procedo.db` |
| `procedo` 命令行（CLI） | `--db /path/db` 参数 | **不读**（不带 `--db` 时默认当前目录 `procedo.db`） |
| 设计器示例独立进程（`examples.web`） | **从不读写 `PROCEDO_DB`**（故意忽略，设了会打日志提示）；试跑/场景会话库用 `PROCEDO_DESIGNER_DB` 指定独立临时库 | **忽略** |

引擎启动建表保持幂等 `create_all`（开发/测试零配置）；生产结构升级走 Alembic（两者共用同一份 15 表元数据，并存不冲突）。

**PostgreSQL（spec §14 支持矩阵：生产一等）**：连接串直接可用，不改代码：

```bash
# alembic 命令来自 migrations extra（pip install "procedo[migrations]"；本仓库 dev 组已含）
PROCEDO_DB=postgresql+psycopg://user:pw@host:5432/procedo uv run alembic upgrade head
uv run procedo tick --db "postgresql+psycopg://user:pw@host:5432/procedo"   # CLI 不读 PROCEDO_DB
PROCEDO_DB=postgresql+psycopg://user:pw@host:5432/procedo uv run uvicorn examples.rest.app:app
```

> **设计器两种部署形态，写哪个库分清楚**：
>
> - **独立进程**（`uvicorn examples.web.app:app`）：引擎是进程内临时库，`PROCEDO_DB` 被有意忽略
>   （设了启动时提示）。定义事实源是 `PROCEDO_DEFINITIONS_DIR` 指向的 JSON 目录或浏览器本地文件；
>   要留存会话痕迹用 `PROCEDO_DESIGNER_DB` 指向**与生产库分开**的专用临时库。
> - **宿主挂载**（`register_designer_routes(app, engine)` / `create_designer_app(engine, ...)`，
>   与 REST 对称；扩展全跟引擎走、零额外配置）：`validate` / `publish` 作用于传入的主 `engine`
>   ——`publish` 可带 body `{"spec": ...}` 直发当前内存内容（不碰 `.drafts`），也可不带 body 走
>   草稿通道；**模拟默认走独立模拟会话引擎**（独立内存库，共享宿主注册表/词汇/目录/handler 名录，
>   `simulated=True` 行不落宿主库；传 `simulation_engine=engine` 恢复直连——模拟行写传入引擎的库）。
>   子应用级权限：把设计器路由挂进 `FastAPI(dependencies=[...])` 带管理员依赖的子应用（覆盖全部
>   `/api` 子路由），不要在无鉴权网关下裸挂写路由；`readonly` 是 UI 开关不是安全边界。
> - 自定义扩展走独立进程时用 `PROCEDO_SETUP=模块`（四钩子：nodes/org/vocabulary/handlers，
>   见 designer/README）。

PG 驱动 `psycopg[binary]` 在 dev 依赖组。冒烟套件（方言/并发/迁移链）：

```bash
uv run pytest -m needs_postgres          # 未设环境变量时自动 docker 起删一次性容器；无 docker 整组跳过
PROCEDO_TEST_PG_URL=postgresql+psycopg://... uv run pytest -m needs_postgres   # 用现成实例
```

> 现成实例会被每个测试前 `DROP SCHEMA public CASCADE` 清空。护栏：连接串的库名
> 必须含 `test`；库名不含 test 时须显式 `PROCEDO_TEST_PG_RESET_SCHEMA=1` 确认
> 该库可清空，否则套件拒绝运行。

## 超时调度

生产环境三种形态任选：

1. **REST 示例独立进程内置调度（默认）**：`uvicorn examples.rest.app:app` 启动时
   自动开启后台轮询（默认 30s，`PROCEDO_JOB_INTERVAL` 可调；`PROCEDO_JOBS=off` 关闭；
   APScheduler 来自 `procedo[jobs]` extra，未装时缺依赖会提示安装）。
   设计器 web 进程缺省**关闭**调度（`PROCEDO_JOBS=on` 可显式开启），且不连运行时库。
   多副本部署安全：tick 内逐 Job CAS 认领（条件 UPDATE），同一 Job 只会被
   一个副本执行。
2. **独立 tick worker**：cron/systemd 周期调用 `procedo tick --db procedo.db`，
   与 web 进程解耦（同一认领机制保证不重复）。`--limit N` 封顶单轮执行数
   （积压时余量留给下一轮——给有执行时限的定时任务用）。
3. **嵌入式**：`engine.jobs.start(interval_seconds=30)`（APScheduler，需 `procedo[jobs]`），随进程
   `engine.jobs.stop()`。不装 APScheduler 时可用 `engine.jobs.tick()` 或 `procedo tick` 推进（不依赖 APScheduler）。

测试/脚本环境直接 `engine.jobs.tick()`（时钟经 `EngineConfig.now` 注入，确定性）。
认领、策略执行与结果落库在同一事务：进程崩溃整体回滚（Job 回到 scheduled），
不存在滞留 running 的中间态；失败按 30s 起步指数退避重试，超限进 dead-letter。

## 并发模型

一句话说明：**同一实例串行靠实例行乐观锁；不同实例天然并行；调度 Job 的「同一轮领取」靠条件 UPDATE（CAS）保证只有一个副本抢到。**
多副本部署（多个 web 进程 / 独立 tick worker / 多外部 worker）不需要额外的分布式锁组件，但要理解每种机制防的是什么、不防什么：

- **同一实例写串行化**：每个写命令单事务执行，并统一触碰实例行（`CommandContext.touch` → `version` 乐观锁自增）。同实例的两个并发命令，后提交者遇到版本冲突时自动重试 `EngineConfig.lock_retries`（默认 3）次，仍冲突则抛 `LockConflictError` 明确拒绝——**绝不静默覆盖**。汇聚判断与路由决策在同一事务内完成，读的是本事务一致性视图。
- **跨实例并行**：不同实例不互相锁行，天然并行；在跑实例钉着启动时的 `definition_snapshot` 定义快照，并发部署新版本不会改写到途流程的图纸。
- **内部超时/调度 Job（`job_kind='schedule'`）**：`tick` 内逐 Job CAS 认领（`UPDATE ... WHERE state='scheduled'` 原子抢占），多副本同时 `tick` 同一条 Job 只有一个副本能把它改为执行中；认领、策略执行与结果落库在同一事务里，进程中途崩溃事务回滚、Job 回到 `scheduled` 等下轮再试——所以**外部副作用型 handler 在重试后可能再次执行， handler 自己要做幂等**（引擎不替外部系统保证恰好一次）。
- **外部 worker Job（`job_kind='worker'`）**：`activate_jobs` 用租约抢占，租约默认 5 分钟且过期不续租。如果 worker 干活超过租约时间，租约到期后**别的 worker 可以重新领到同一张 Job 并行干活**（即使第一个 worker 还在跑）；同时第一个 worker 因为租约已过期，交差时会被 `complete_job` 拒收（`JobStateError`）。所以外部 worker 必须设计成**执行可重复、业务侧去重/幂等**，不要把租约当成「绝不两人同时干」的硬互斥锁。
- **启动幂等**：同 `idempotency_key` 并发到达，按 `reuse` 策略（`reject` / `return_existing` / `allow_duplicate`）收敛，数据库唯一索引兜底。是否传入 `idempotency_key` 完全由调用方决定，引擎不自动派生默认值。
- **等待先到先赢**：`wait` 节点的消息命中与定时到期是两条独立命令，各自 `touch` 实例行——并发到达时乐观锁串行化，**先提交者推进令牌，后到者发现订阅已终态或令牌已完结就直接跳过**（不重试、不进死信），不需要单独的仲裁代码。

### 竞态测试矩阵（上述声明的证据索引）

| 竞态窗口 | 机制 | 证据测试 |
|---|---|---|
| 同任务并发 complete×2（单引擎/多副本） | 活表状态守卫 + 乐观锁 | `tests/edge/test_action_races.py` |
| complete vs reject | 活表状态守卫（后到者 `TaskNotAvailableError`） | 同上（真线程 + 双确定性交错） |
| 人工办理 vs 超时自动通过 | Job 执行时复查任务状态（skip） | 同上（恰一结局，不重试不死信） |
| 暂停 vs 推进 | 实例状态门（暂停拦截办理） | 同上（互斥生效，恢复后放行） |
| 多 worker 抢同一批 Job | 租约 CAS 认领互斥 | 同上（易主汇报 `JobStateError`） |
| 多副本并发 tick 同一 Job | CAS 认领 | `tests/edge/test_hardening.py` |
| 同 key 并发启动 | 幂等三策略 + 唯一索引 | `tests/semantics/test_start_idempotency.py` |
| 旧快照并发写（丢失更新） | 乐观锁 `StaleDataError` | `tests/edge/test_hardening.py` |

> SQLite 默认部署（WAL）下单写者进一步天然串行；生产多副本换 PostgreSQL 时，
> 上述机制不变（连接串与部署命令见「库迁移」节）；乐观锁冲突在所选隔离级别
> 下的重试表现由 `tests/pg/` 冒烟套件在真 PG 上对照验证。

### 命令内调用引擎（handler、声明式钩子）

宿主在 handler/钩子里回调引擎 API 时，统一规则如下（2026-12-28 修复后复查）：

- **复用命令会话**：命令内的一切引擎读写都用当前命令的会话（读得到在途数据），
  目录写（`DirectoryStore`）随外层命令一起提交或回滚。
- **嵌套写调用是独立原子单元**：它中途失败只回滚这次调用，外层可以捕获异常
  后继续；它涉及的实例会挂起并记故障单，回滚区间内的事件不会发出。外层整体
  失败时只记外层错误（不重复记嵌套那份）。
- **SQLite 的边界**：单写者。命令内不要另开事务绕开外层——那会直接
  `database is locked`；外层尚未写过数据时，引擎内部的只读嵌套不开启存档点
  （避免钉住读快照让并发写者冲突）。
- 不要另起线程或长阻塞调用引擎（连接与事务都绑定在当前命令上）。
- **节点声明了 `on_error` 时进入段是存档点（2026-12-30）**：handler/声明式 on_enter 钩子抛
  `EngineExecutionError`（含 `NodeError`）→ 引擎回滚进入段后按声明处置（continue / 走出错
  连线）。handler 里的半截写入、嵌套命令建的行、嵌套命令失败留下的延迟故障单全部随段作废
  ——**已处置的错误不会在提交后再冒出故障单**；handler 想让兜底分支按码分流就抛
  `NodeError(code, message)`。详见 `docs/product/kernel-v2/assign-and-error-handling-design.md`。

证据：`tests/semantics/test_nested_command.py`（内存库与文件库双形态）、
`tests/semantics/test_error_handling.py`（命令级缓冲复原逐条红绿）。

## 对接外部系统与宿主扩展

内核代码本身只提供 Python 接口与 15 张 `wf_*` 表；HTTP、MCP 网络传输、组织库、页面壳全部在外围参考工程里，方便你换框架或加鉴权。

- **REST `/v2`（参考工程 `examples/rest/`，随 sdist 分发、不在 wheel 内；需自装 `fastapi`/`uvicorn`）**：
  - 路由装配函数：`from examples.rest import register_rest_routes; register_rest_routes(app, engine)`（固定挂 `/v2` 前缀，没有 prefix 参数）。
  - 路由规模：**40 个路径模板（41 个 HTTP 操作）**，逐条清单见 `docs/API.md` 第 13 节或服务自带 `/docs`。任务动作覆盖 `claim` / `unclaim` / `complete` / `reject` / `transfer` / `assist` / `complete_assist` / `consult` / `complete_consult` / `add_countersigner` / `withdraw` / `anticipate`，已办搜索 `POST /v2/tasks/history/search`。
  - 统一错误体形如 `{"error": {"code", "message", "details"}}`（`code` 为异常类名如 `TaskNotAvailableError`，未识别的一般 `ProcedoError` 映射 500；校验类错误在 `details.issues` 给出明细）；操作人通过 `X-Procedo-Actor` 请求头或请求体传入，优先级 `body.actor` > `X-Procedo-Actor` 头 > `body.user`（兼容字段），全缺返回 422。
  - 同步发起：`POST /v2/instances` 请求体带 `"sync": true`——纯自动流程当次跑完返回 200 与结果信封（由定义顶层 `response` 决定 `result` 内容），中途遇人工任务或等待返回 202（`result: null`），后续轮询 `GET /v2/instances/{instance_id}/result`；没传 `sync` 则立即返回实例 id。Python 侧对应 `start_process_result(code, start_user=..., ...)`（该方法本身**无 `sync` 参数**，行为就是跑完当前命令内能跑的步然后返回 `InstanceResult`）。
  - 运维接口：`POST /v2/definitions/validate` 只校验不发布（返回 `{ok, issues}`）、`deploy` 响应带 `warnings`、`POST /v2/incidents/{incident_id}/resolve` 处理故障单。

  > **安全前置条件（必须做）**：REST 示例面**不校验「请求头里的 actor 是不是这张任务的 assignee」**——任意 actor 头都能对任何人的任务调 complete/reject（已办行会如实记下 `assignee` 和 `acted_by`，但不会拦截）。鉴权是宿主的职责：上生产前必须由网关或 `register_rest_routes` 前的中间件完成身份认证与权限校验，`X-Procedo-Actor` 绝不能原样透传不可信客户端的值。

  ```bash
  PROCEDO_DB=/path/prod.db uv run uvicorn examples.rest.app:app   # 独立进程（源码/sdist 根目录）
  ```

  独立进程要加载自定义 handler / 自定义节点 / 组织目录，用环境变量 `PROCEDO_SETUP=你的模块名` 指定钩子模块（`procedo/contrib/assembly.py` 统一装配，按优先级读 `nodes` / `org` / `vocabulary` / `handlers` 四个钩子），或用 `PROCEDO_VOCABULARY=模块:工厂` 只加表达式函数；宿主自己写 FastAPI 装配时，直接把这些对象配在自己的 `ProcessEngine` / `EngineConfig` 上即可，无需环境变量。

- **MCP（AI 工具接入）**：21 个工具的契约核在 wheel 内 `procedo/contrib/mcp/`（零 `mcp` SDK 依赖，工具名清单见 `catalog.py` 或 `docs/API.md` 第 12 节），stdio 传输壳为参考示例 `examples/mcp/server.py`（需自装 `mcp>=1.10.1,<2`）：

  ```bash
  PROCEDO_DB=/path/prod.db uv run python -m examples.mcp.server   # stdio（源码/sdist 根目录）
  ```

  AI 与人走同一个任务办理内核（引擎不区分操作者是人还是 AI，只认 `actor` 归因）。

- **设计器后端与前端挂载**：
  - 参考后端 `examples/web/`：把设计器的 `/api` 路由（定义草稿文件读写、校验、发布、模拟/场景试跑、表单 `/api/forms`、模型 `/api/models`）挂进宿主 FastAPI。三种挂法：
    1. 独立进程：`PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml uv run uvicorn examples.web.app:app --port 8901`。
    2. 直接挂进现有 FastAPI：`from examples.web.app import register_designer_routes; register_designer_routes(app, engine)`（可选 `definitions_dir` / `drafts_dir` / `forms_dir` / `models_dir` 等关键字参数）。
    3. 挂成隔离子应用（推荐）：`examples.web.app:create_designer_app(engine)` 返回独立子 `FastAPI`，路由和错误处理器隔离在子树内；`app.mount("/designer", sub_app)` 时前端 `apiBase` 记得传 `"/designer"`（`/api` 之前的部分）。
  - 脚手架模板里更省事：拷过去的 `app/procedo_designer.py` 提供 `mount_designer(app, engine, register_routes=..., lib_dir=..., static_dir=...)`，把子应用、前端静态产物和只读流程图页 `/designer-view?code=<流程编码>` 一起挂好（产物目录与注册函数都到位才在 `BOOT.designer` 下发入口 URL，详情页的「查看流程图 ↗」据此显示）。
  - 设计器前端 `designer/`：流程编辑器核心 `<FlowEditor />`（可带 `spec` 独立嵌入、扩展点与自定义 `adapter`）+ 独立管理台外壳（模型设计 | 流程设计 | 表单设计）。`npm run build:lib` 产出免构建 `procedo-designer.es.js`（引用 `./vendor/`）与本地包入口 `procedo-designer.pkg.es.js`（裸 react external），共享 `procedo-designer.css` 与 `.es.d.ts`。`mount_designer` 只挂只读看图页；管理员维护流程定义用 `<DefinitionManagerShell />` / `mountDefinitionManager`（默认只读兜底），Agent 对话确认用 `<AgentCollabPanel />` / `mountAgentCollabPanel`（Python 宿主会话辅助 `examples/web/agent_session.py`）。鉴权依赖必须挂在承载设计器路由的子 `FastAPI(dependencies=[Depends(...)])` 上再 `mount`（挂在父应用再 `mount` 不会保护子应用路由）。设了 `designer_lib_dir` 或 `PROCEDO_DESIGNER_LIB` 时 `create_app` 还提供 `/designer-demo`、`/designer-manager`、`/designer-agent` 三个免构建演示页。定位是**可嵌入的流程编辑器框架与定义管理样例底座**（管理员维护流程定义/草稿；也可嵌入 Agent 对话流程确认面板），终端用户的审批办理页用待办中心参考实现（见下一条）。

- **待办中心与组织目录**：
  - 待办中心参考实现 `examples/todo_center/`：纯 JSON 路由在 `procedo_host.py`（`build_router(..., api_prefix="/api")` 只返回 APIRouter），页面在 `static/todo-center/`（桌面四视图 + `/m` 手机端）。宿主自己的业务单据页、登录态、表单壳由宿主写，再 `app.include_router(...)` 挂载 JSON 接口即可（脚手架默认 `/` 已内置完整页面）。
  - 组织系统：通过 `EngineConfig.org` 注入。内核最低只调用 **Core 协议的 4 个成员**（3 个方法 + 1 个属性）：`is_member(user, group)` 方法（认领/候选查询判归属）、`snapshot(user_id)` 方法（身份快照）、`delegation_of(user_id, when=None)` 方法（代理委托查询）与 `admins` 属性（无处理人时返回兜底管理员 id 列表）。**少实现任何一个，对应功能触发时就会直接报错**（不会静默跳过）。需要上级、部门负责人、角色成员等丰富查询时，实现完整 12 成员协议（`RichOrgDirectory` / `OrgDirectoryLike`，即 11 个方法 + `admins` 属性）——持久化参考实现 `DirectoryStore`（`examples/org_directory/`）已全部实现，配合 `procedo.contrib.cel_vocabulary(store)` 即可在 CEL 公式里用 `manager_of` 等组织函数。`escalate_to` 超时升级取人用的是节点或策略上配的改派表达式，内核本身不含组织架构层级硬编码。

## 运维要点

- **实例异常挂起**：未接住的技术故障会把实例置为 `suspended` 并写一张 `open` 状态的 `wf_incident`（同步 `service_task` 失败与 branch 无匹配是先回滚当前命令、再另开独立事务挂起）。修好根因后调 `engine.runtime.resolve_incident(incident_id, action=..., actor=...)` 五选一：
  - `resume`：实例须为 `suspended`——恢复 `running`、补消费挂起期缓冲的消息、推进已可完成的令牌并关闭故障单。**不会重跑已回滚的同步 handler**（需重提现场留下的上游待办）；对已是 `running` 的实例也报 `InstanceStateError`（孤儿故障单除外，只关单）。
  - `retry`：先把该实例所有 `dead_letter` 状态的 Job 重置为 `scheduled`（立刻到期可领取）再做与 `resume` 相同的恢复；同样不重跑已回滚的同步 handler。
  - `skip`：把故障关联的未完令牌视为完成并按路由推进（绕过会签/汇聚条件，相关未完待办会被取消归档）——相当于管理员拍板「这一步不做了放行」，慎用。
  - `cancel`：取消整张实例（终态 `cancelled`，联动关单）。
  - `fail`：**终止**整张实例（终态是 **`terminated`**，不是 `failed`——`failed` 状态枚举存在但代码零写入）。
  - 孤儿故障单（如启动首节点失败随事务回滚、实例根本没建出来）：`resume`/`retry` 只把单据关掉，不会重建实例；`cancel`/`fail`/`skip` 会因找不到实例报错，单据保持 `open`（可对单据做标记说明处理）。
- **死信 Job 人工重派**：`engine.jobs.requeue(job_id)`——仅对 `dead_letter` 状态的 Job 生效（否则抛 `ValueError`），把它重置为 `scheduled`、清零 `retry_count`、立刻到期；**它不自动改回实例的 `suspended` 状态，也不关闭故障单**，恢复实例仍需配合 `resolve_incident(..., action="resume")`（或用 `resolve_incident(..., action="retry")` 一次批量重置全部死信并恢复实例）。
- **防死循环**：同一节点单实例完成次数上限 `EngineConfig.max_node_loops`（默认 50）；实例级人数规模上限可用 `EngineConfig.max_participants`（默认 `None` 不设限，设了超限会报错挂起而不是悄悄截断名单）。
- **乐观锁与重试**：所有写命令触碰实例行 `version`；冲突自动重试 `EngineConfig.lock_retries`（默认 3）次，仍失败抛 `LockConflictError`。
- **时间戳**：落库与比较统一用 **不带时区的 UTC（naive UTC）**，正常时钟来源 `EngineConfig.now`（默认 `procedo.clock.utc_now`）；如果给 `EngineConfig(now=...)` 传了返回带 `tzinfo` 时间的函数，`EngineConfig` 构造时直接报错。各部署机器请以 NTP 对时。

### 哪些地方不走注入时钟（`EngineConfig.now` / 测试假时钟管不到）

引擎命令、路由与 Job 调度都走 `EngineConfig.now`，但下面几处仍是真实墙钟时间，测试注入假时钟时要注意：

- `OutboxConsumer.poll` 写 `delivered_at` 的时间戳与 `purge_delivered` 的保留期截止计算（`procedo/events/consumer.py`）；
- `service_task.retry` 当场重试之间的退避 sleep——用真实等待时间，**不推进注入的虚拟时钟**；
- 宿主绕过引擎直接调 `DirectoryStore` 目录接口时的委托窗口/撤销时间（引擎内部路径的 `delegation_of` 已传入 `config.now`）；
- ORM 行级列默认时间戳 `default=_now`（各表 `created_at` 等审计展示字段；不过已办归档的耗时 `cost_seconds` 用的是 `config.now`）。

独立进程相关环境变量完整对照（`PROCEDO_SETUP` / `PROCEDO_VOCABULARY` / `PROCEDO_CORS_ORIGINS` / `PROCEDO_DEFINITIONS_DIR` 等）见上「对接外部系统与宿主扩展」节与 `docs/manual/11-deploy.md`。

- **事件历史分级 `history_level`**：
  - `full`（默认）：48 种领域事件全记；`audit`：保留档位名，**当前实现与 `full` 完全一致全记**。
  - `activity`：**只保留** `process_`、`node_`、`incident_` 三种前缀的事件——`task_created`、`task_completed`、`message_*` 等事件**不写入**（配这档做任务待办推送会漏事件）。
  - `none`：一条事件都不写进 `wf_event_outbox`（outbox 表始终为空）。非法字符串在 `EngineConfig` 构造时直接抛 `ProcedoError`。
- **完结实例导出冷存**：`engine.history.archive_instance(instance_id)` 导出实例完整 JSON 档案（查询与导出方法，不删除运行库行）。


## 接入你的日志体系

内核日志只有一个发声通道：标准库 logging 的层级命名空间。每个 logger 名
等于所在模块的全路径（`procedo.engine.pipeline.ops`、`procedo.jobs.scheduler`、
`procedo.engine.services.job_service`、`procedo.definitions.validator_deploy`），
包根已挂 `NullHandler`——宿主不配置日志时引擎完全静默、不产生警告。
内核不做 `basicConfig`、不内置任何日志后端：「要不要出声、用什么后端」
是宿主的决定。

接管方式二选一：

```python
import logging

# 方式一：只接管 procedo（粒度最细，不影响宿主其余日志）
logging.getLogger("procedo").addHandler(my_handler)
logging.getLogger("procedo").setLevel(logging.DEBUG)

# 方式二：什么都不做——引擎日志随记录自然冒泡到 root logger，
# 与宿主应用其余日志走同一套格式与目的地
```

按子系统细粒度调级（logger 名即模块路径，无需任何开关字段）：

```python
logging.getLogger("procedo.jobs").setLevel(logging.DEBUG)      # 只看 Job 调度
logging.getLogger("procedo.engine").setLevel(logging.WARNING)  # 引擎主体静默
```

引擎输出的等级纪律（将来往内核加日志时照此办理）：

| 等级 | 语义 | 发声点 |
| --- | --- | --- |
| DEBUG | 命令追踪（成功命令耗时） | `procedo.engine.pipeline.ops` |
| WARNING | 需运维看见、但流程继续：乐观锁重试、部署校验告警、Job 失败退避重试、Job 进入 dead-letter | `procedo.engine.pipeline.ops` / `procedo.definitions.validator_deploy` / `procedo.jobs.scheduler` / `procedo.engine.services.job_service` |
| ERROR（带堆栈） | 已落库但执行的环节失败：on_fail 钩子执行失败、故障单记录失败（故障单本身照常落库，日志不吞账） | `procedo.engine.flow.fail_hooks` / `procedo.engine.pipeline.ops` |

两条边界（架构约定，不是风格建议）：

- **该是事件的走事件，该是日志的走日志。** 宿主程序要消费的事实
  （任务创建、路由决策、取消信号、死信）永远是领域事件＋留痕表，
  绝不降级成日志行——`job_dead_lettered` 事件与 dead-letter 日志并存
  就是这个分工：事件给程序，日志给运维的人。
- **日志只写引擎内部排障信息**，不携带业务载荷（变量值等）。业务
  可观测性走事件面与查询面（实例 / 已办 / 路由决策 / 变量历史），
  它们是可查询的结构化数据，与日志无关。

### 与 structlog / loguru 互通

内核经标准库 logging 发声，主流日志框架都能接管（各自官方文档有现成
配方）：

- **structlog**：`ProcessorFormatter` 桥接——structlog 渲染进 stdlib
  logging 的 handler，引擎日志与应用日志进同一结构化管线。
- **loguru**：`InterceptHandler` 拦截——把 stdlib logging 的记录转投
  loguru，引擎日志进 loguru 的 sink 体系。

不选 loguru/structlog 作为内核直发通道的原因：嵌入方会被迫背依赖、
再花力气桥回自己的体系；stdlib logging 是 Python 生态的通用适配器，
两种框架都能从它反向接管（引擎经它发声＝把选择权留给宿主）。


## 消息用法四种常见模式

对外交互只有两条消息原语（挂在 `engine.messages` 下，REST `/v2/messages` 同口径）：

- `publish_message(name, correlation_key="", payload=None, *, message_id=None, ttl_seconds=...)`：**发出去不要求当场有人在等**——如果有已打开的匹配订阅就立即关联并返回 `True`；没人在等就存进消息缓冲表（默认有 TTL 过期时间，`ttl_seconds` 可调）并返回 `False`。传了 `message_id` 时按它去重：**未消费的缓冲 ∪ 未作废的订阅**里已存在同 `message_id` 则视为重复直接返回 `False` 不入库（撤回重建产生新一轮订阅时，旧订阅变为 `superseded` 作废状态、不再占防重——所以跨撤回轮次的业务防重仍需宿主业务键保障）。
- `correlate_message(name, correlation_key="", payload=None, *, message_id=None, instance_id=None)`：**同步要结果、不留缓冲**——当场有匹配订阅就消费掉并返回签收凭证字典，没人在等就返回 `None`（不会进缓冲等以后）。传 `instance_id` 可限定只消费某个实例的订阅，适合回调接口已经知道实例 id 时防串单。关联键要求两边求值后的**字符串完全相等**。

四种典型业务场景怎么配（更细示例见 `docs/manual/08-async.md`）：

1. **同一业务单据只跑一个在途流程**：在 `start` 节点配 `start_on_message`（声明消息名与关联键，如订单号）并在 `input_mappings` 里显式映射载荷字段（**启动消息不会自动把 `payload` 整包倒进流程变量**）。第一条消息启动实例后，同关联键的在途实例还没结束期间，后续同键消息不会再启新实例。
2. **请求-回复 / 外部异步回调（带唯一关联键）**：`wait` 节点声明 `correlation_key`（如 `instance.business_key` 或每次请求的唯一 id），外部完成后用 `correlate_message(..., correlation_key=...)` 发回——多个并发实例各收各的回执，互不串单。适合给 AI 外部工具调用、支付回调、单据审批回调做回执唤醒。
3. **等回函，超时转人工**：`wait` 节点同时配 `message` 和 `timeout`，它的**直接出边**上用 `wait.result == 'matched'`（等到了）和 `wait.result == 'elapsed'`（超时了）分流——例如「等客户签署回传，三天没回就转人工跟进」。注意 `wait.result` 只在 `wait` 节点的直接出边条件里可用。
4. **纯延时（冷却期）**：`wait` 节点只配 `timeout` 不配消息——「等 N 分钟后再继续」。实例 `paused` 期间定时器冻结，恢复时剩余时间顺延。要「每小时跑一次」这类周期性重复触发，请在引擎外用 cron/调度器定时发起流程，而不是在一个实例里反复绕回同一个 `wait`。

日常排查「谁在等什么消息」：`procedo message waiting [--name X]` 命令行，或 Python `engine.messages.waiting(name=..., correlation_key=...)`。
