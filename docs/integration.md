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

嵌入使用：`pip install -e .` 后 `from procedo.api import ProcessEngine`（唯一公开门面——直接 import 内部深路径不受稳定契约保护）。核心安装只带 7 个纯引擎依赖；APScheduler 后台轮询装 `procedo[jobs]`、生产 Alembic 迁移装 `procedo[migrations]`；FastAPI/uvicorn/MCP SDK 由选用对应示例传输面的宿主自装。

## 改名切换说明（flowork → procedo，v0.3.0）

v0.3.0 起产品由 flowork 改名 procedo（拉丁语「我推进」，process 的词根祖先），
全量零兼容硬切、无过渡期。宿主升级即换名，对照表：

| 面 | 旧（≤0.2.0） | 新（≥0.3.0） |
|---|---|---|
| Python 包 | `import flowork` / `from flowork.api import …` | `import procedo` / `from procedo.api import …` |
| 异常基类 | `FloworkError` | `ProcedoError` |
| CLI 命令 | `flowork …` | `procedo …` |
| 环境变量（13 个） | `FLOWORK_DB` / `FLOWORK_ORG` / `FLOWORK_SETUP` … | `PROCEDO_DB` / `PROCEDO_ORG` / `PROCEDO_SETUP` …（前缀整体更换，语义不变） |
| REST actor 头 | `X-Flowork-Actor` | `X-Procedo-Actor` |
| 日志根命名空间 | `logging.getLogger("flowork")` | `logging.getLogger("procedo")` |
| MCP server 名 | `flowork` | `procedo` |
| 默认库文件名 | `flowork.db` | `procedo.db` |
| 扩展包兼容常量 | `REQUIRES_FLOWORK_API` | `REQUIRES_PROCEDO_API` |
| designer 嵌入 | `mountFloworkDesigner` / `flowork-designer.es.js` | `mountProcedoDesigner` / `procedo-designer.es.js` |

- **数据库零迁移**：表名（`wf_*`/`org_*`）与 schema 全部未动，存量 `flowork.db`
  手动以 `PROCEDO_DB=/路径/flowork.db`（或 `--db`）指向即可沿用。
- **CloudEvents source 按事实记录**：新事件 `source=procedo://{engine_id}`，历史行
  保留 `flowork://` 旧值不回填；消费方如按 source 前缀过滤，两者都需识别。
- **日志接入**：宿主 handler 的挂载名从 `"flowork"` 改为 `"procedo"`（配方见下节）。

## 表结构（SQLite，可平迁 PostgreSQL）

内核执行面（`procedo/persistence/orm.py`）：

| 表 | 内容 |
|---|---|
| wf_process_definition | 定义（code+major+revision、content_hash、发布后不可变） |
| wf_process_instance | 实例（definition_snapshot 快照；version 乐观锁；deadline_at；simulated=模拟隔离；parent_index=MI 迭代序；independent=独立子实例（不参与父级联，创建时定格）——actor_context 在 wf_task_history 非本表） |
| wf_token | 令牌（三计数：item/approve/disapprove；reject_flag） |
| wf_task / wf_task_history | 待办（活表）/ 已办（append-only，驳回复活不删不改历史） |
| wf_cc_task | 传阅件（含已读） |
| wf_identity_link | 候选关联（claim） |
| wf_event_outbox | 领域事件（消息/UI/MCP 统一消费入口，CloudEvents 信封） |
| wf_job / wf_incident | 超时与外部执行任务（重试/死信/租约）/ 流程异常 |

v2 扩展面（表定义在 `procedo/persistence/tables/`，统一经 `procedo/persistence/orm.py` 再导出）：

| 表 | 内容 |
|---|---|
| wf_message_buffer / wf_message_subscription | 消息缓冲（TTL）/ 等待节点订阅 |
| wf_variable_index | 变量检索（searchable 值索引） |
| wf_variable_history | 变量血缘（全写方留痕：改前/改后+归因；`source` 取值含 engine/task_output/task_reject/external_update 与节点写方 node_assign〔赋值节点〕/node_error_mapping〔出错处置映射〕） |
| wf_route_decision | 路由决策审计（逐条件边 result、selected、求值快照；出错处置另落一行 `mode=on_error`，`snapshot.error` 带错误码/消息/处置方式——模拟报告 `errors_handled` 的数据源） |

目录表（6 张 org_*：org_unit / org_user / org_role / org_role_assignment / org_delegation /
org_directory_audit）已外移至参考实现 `examples/org_directory/`（独立 `Base`，`open_directory(url)`
装配；不进 wheel、不随内核 `create_schema` 建表）。内核建表只含上表 15 张 `wf_*`；宿主接自有组织库
时直接实现 `EngineConfig.org` 端口（`OrgDirectoryLike`）。示例目录读面带进程内缓存（写操作全清失效）；
`admins`＝org_role 的 admin 档持有人（to_admins 兜底名单同源）。

## 库迁移（Alembic）

基线迁移与引擎启动建表（`create_schema` 的 `create_all`）同源同构——两条路
殊途同归；增量变更走 Alembic（spec §14 尾注）：

```bash
PROCEDO_DB=/path/prod.db uv run alembic upgrade head    # 空库/增量升级（建全表）
PROCEDO_DB=/path/legacy.db uv run alembic stamp 0001_baseline  # 旧库先对齐基线
PROCEDO_DB=/path/legacy.db uv run alembic upgrade head          # 0002+ 增量迁移补缺失列/索引
PROCEDO_DB=/path/prod.db uv run alembic revision -m "..."  # 新增量迁移（autogenerate 对照共享元数据）
```

> 不要直接 `stamp head`：那会把版本标记跳到最新，0002 及以后各增量迁移的存在性守卫被整体
> 跳过——早于 simulated/activity_code 等列的旧库可能永久缺列。

**常规从 PyPI 0.4.0 升级**：`0005` 是 0.4.0 迁移 head（`0010_instance_result`）的祖先节点，
正常执行过 0.4.0 迁移的库只在 `alembic_version` 记录 `0010_instance_result`，直接
`PROCEDO_DB=/path/prod.db uv run alembic upgrade head` 即可沿 `0010 → 0011 → 0012 → 0013` 升级（到 `0012` 实测通过）。
`0013_instance_independent`（0.6.0，加 `wf_process_instance.independent` NOT NULL）带幂等守卫（基线 create_all 已含则跳过）、
不加 `server_default`、不回填：表里已有实例行时 SQLite / PostgreSQL 都会拒绝无默认值的 NOT NULL 加列——按「开发早期、
无老数据」前提处理，带实例数据的旧开发库请重建。
三点说明：
1. **旧 `org_*` 目录表原样保留**：0.4.0 库里的 6 张 `org_*` 表结构与新示例 `examples.org_directory`
   完全一致；继续用示例的 `DirectoryStore(engine.session_factory)` 装配即可保留原有目录数据，内核不再读写它们。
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

连接串解析：alembic 配置显式指定（测试注入）> `PROCEDO_DB` > 缺省
`procedo.db`；`PROCEDO_DB` 的值含 `://` 视为完整数据库 URL，否则按 SQLite
文件路径（同一规则实现于 `persistence.db.url_from_value`，引擎 `db_file` /
CLI `--db` / web `PROCEDO_DB` 三处共用）。引擎启动建表保持幂等 create_all
（开发/测试零配置），生产升级走 alembic；两者并存不冲突（同一共享元数据）。

**PostgreSQL（spec §14 支持矩阵：生产一等）**：连接串直接可用，不改代码：

```bash
# alembic 命令来自 migrations extra（pip install "procedo[migrations]"；本仓库 dev 组已含）
PROCEDO_DB=postgresql+psycopg://user:pw@host:5432/procedo uv run alembic upgrade head
uv run procedo tick --db "postgresql+psycopg://user:pw@host:5432/procedo"   # CLI 不读 PROCEDO_DB
PROCEDO_DB=postgresql+psycopg://user:pw@host:5432/procedo uv run uvicorn examples.rest.app:app
```

> **设计器后端示例（`examples/web`）不连运行时库**：它的引擎是一份进程内临时库，只装本次会话的
> 模拟/场景执行痕迹（`PROCEDO_DB` 被有意忽略，设了会在启动时提示）。定义的事实源是
> `PROCEDO_DEFINITIONS_DIR` 指向的 JSON 目录或浏览器里打开的本地文件。要留存会话痕迹，
> 用 `PROCEDO_DESIGNER_DB` 指向一个**与生产库分开**的专用临时库。
>
> 宿主也可挂载设计器面到自己的 FastAPI（`register_designer_routes(app, engine)`，
> 与 REST 对称）：扩展（函数/handler/自定义节点）全跟引擎走、零额外配置。注意
> 模拟实例会写传入引擎的库（simulated 隔离）；自定义扩展走独立进程时用
> `PROCEDO_SETUP=模块`（四钩子：nodes/org/vocabulary/handlers，见 designer/README）。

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

一句话声明：**同实例串行化靠实例行乐观锁；跨实例天然并行；Job 恰一次靠 CAS 认领。**
部署多副本（多个 web 进程 / 独立 tick worker / 多外部 worker）无需额外分布式锁组件。

- **同实例串行化**：每个写命令单事务执行，且统一触碰实例行（`CommandContext.touch`
  → `version` 乐观锁）。同实例的两个并发命令，后提交者在版本冲突时自动重试
  `EngineConfig.lock_retries`（默认 3）次，仍冲突则抛 `LockConflictError` 明确拒绝
  ——**绝不静默覆盖**。汇聚可达性判定与路由决策在同一事务内完成（读的是本事务
  一致性视图），不存在计数错位的窗口。
- **跨实例并行**：不同实例互不触碰对方行，天然并行；部署新版本经
  `definition_snapshot` 快照钉版，在途实例与并发部署零交互。
- **Job 恰一次**：内部调度 tick 逐 Job CAS 认领（条件 UPDATE 原子抢占），多副本
  同时 tick 同一 Job 只有一个副本执行；外部 worker 走租约协议
  （`activate_jobs` / `complete_job` / `fail_job`，同样是 CAS 认领 + 租约易主）。
- **启动幂等**：同 `idempotency_key` 并发到达，按 `reuse` 策略
  （reject / return_existing / allow_duplicate）收敛，数据库唯一索引兜底。
- **等待竞速**（wait 节点，spec §7.2）：消息命中与定时到时是两条独立命令，
  各自 touch 实例行——并发到达时乐观锁串行化，**先落者赢、后到者查订阅已
  终态/令牌已完结即跳过**（不重试不死信），零专用仲裁代码。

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

## 与后续系统对接（二期入口已预留）

- **HTTP 服务（REST /v2，参考示例工程）**：`examples/rest/`（原 `procedo/contrib/rest`，批 2 外移随 sdist 分发、需自装 `fastapi`/`uvicorn`）——对外集成参考面，
  spec §12 全量（七搜索面游标分页/实例与任务动作/变量三端点/anticipate/messages/jobs 长轮询）
  + 发起端点 `POST /v2/instances`（spec 缺口补齐）。四服务方法即路由一一映射；错误体
  `{"error":{code,message,details}}`；actor 走 `X-Procedo-Actor` 头（鉴权归宿主）。
  任务动作含全集 `claim/unclaim/complete/reject/transfer/assist/complete_assist/
  consult/complete_consult/add_countersigner/withdraw`；已办查询 `POST /v2/tasks/
  history/search`（待办面 state 词表仅 `ready|null`——任务终态行即删入历史表）；
  实例详情 `GET /v2/instances/{id}`（2026-10-24 对打修复批补齐）。
  同步调用（2026-12-30）：`POST /v2/instances` 带 `"sync": true`——纯自动流程当次
  返回 200 与结果信封（定义顶层 `response` 声明返回什么），含人工任务/等待返回 202
  （`result: null`，用 `GET /v2/instances/{id}/result` 轮询）；对任何流程都照常发起。
  运维面（2026-12-28 收尾）：`POST /v2/definitions/validate` 只校验不发布
  （设计时 + 部署期 L3/L4，返回 `{ok, issues}`）；deploy 响应带 `warnings`；
  `POST /v2/incidents/{id}/resolve` 处置故障单（五动作）；`claim/unclaim`
  认领人优先级与全站一致：`body.actor` > `X-Procedo-Actor` 头 > `body.user`（兼容字段；全缺 422）。

  > **部署前置条件（对打实证，2026-10-24）**：/v2 任务动作**不校验 actor 与
  > assignee 的对应关系**——任意 actor 头可办理/驳回任何人的任务（会签可被
  > 单人冒名操纵，历史行如实记 `assignee`+`acted_by` 但不拦截）。鉴权归宿主
  > 是既定裁定，裸面直接对外＝全员互办；**上生产前必须由宿主网关（或
  > `register_rest_routes` 前的中间件）完成 actor 身份认证与人岗校验**。

  ```bash
  PROCEDO_DB=/path/prod.db uv run uvicorn examples.rest.app:app   # 独立进程（源码/sdist 根目录）
  # 或把 examples/rest/ 拷入宿主后挂进自己的 FastAPI：from examples.rest import register_rest_routes; register_rest_routes(app, engine)
  ```

  独立进程的自定义扩展（取人函数/handler/节点类型）经 `PROCEDO_SETUP=模块` 带进
  进程（四钩子 `nodes/org/vocabulary/handlers`，与设计器同一装配单源
  `procedo/contrib/assembly.py`）；宿主挂载形态不需要——扩展跟着引擎走。

- **AI（MCP）**：工具契约核 `procedo/contrib/mcp` 留 wheel（零 SDK 依赖）——21 工具（清单=kernel-v2 spec §13），
  全 typed、幂等键、行动提示式返回；AI 与人共用同一待办/办理面（引擎不区分主体类型）。stdio 传输壳为参考示例
  `examples/mcp/server.py`（需自装 `mcp>=1.10.1,<2`）：

  ```bash
  PROCEDO_DB=/path/prod.db uv run python -m examples.mcp.server   # stdio（源码/sdist 根目录）
  ```

- **设计器面**：参考示例 `examples/web/`（原 `procedo/contrib/web`）——定义草稿（文件型 `DraftStore`）/校验/发布/试算，前缀 `/api`
  ——设计器内部契约，与对外 `/v2` 面分属两个接入面、各自冻结。
- **消息推送**：订阅 `wf_event_outbox`（CloudEvents 信封，按 id 幂等；
  `from procedo.api import OutboxConsumer, IdempotentSink, DomainEvent` 为官方帮手；投递序＝`(occurred_at, id)` 事件全序（2026-10-13 事件面修复批）；
  事件表默认即审计历史（`purge_delivered` 缺省不清理）；事件即内核原生通知面，无独立 notifier 端口）。
- **UI 设计器**：`designer/`（React Flow）已可用——Spec 唯一事实源、schema 驱动表单、
  校验闭环；任务页/Console 随产品 v1 M-C。
- **组织系统**：替换 `EngineConfig.org`（实现目录查询协议 `OrgDirectoryLike` 或适配现有库；
  持久化目录参考实现见 `examples/org_directory/`（`open_directory` 装配，已外移出 wheel）。引擎**直接消费四个方法**：
  `is_member`（候选组归属判定——认领/候选查询的内核路径）/ `snapshot`（身份定格）/
  `delegation_of`（委托）/ `admins`（无参与者兜底）——**不含任何组织模型语义**
  （「上级」由图纸表达式给出，见 `escalate_to`）；`manager_of` 是 contrib 词汇的
  数据源（引擎自身不再调用）、`subjects_in` 供宿主词汇/候选组展开（取人语义归
  宿主，spec §5.5）。只实现三方法会漏 `is_member`，候选组认领会 `AttributeError`。

## 运维要点

- 实例异常自动挂起（`suspended`）并落 `wf_incident`；修复数据后 `resolve_incident`
  五动作择一：`resume` 恢复 / `cancel` 取消 / `retry` 重派该实例 dead-letter Job /
  `skip` 跳过故障节点推进 / `fail` 判失败。
- 死信 Job 人工重派：`engine.jobs.requeue(job_id)`（重置 scheduled、清零重试计数）。
- 死循环防护：单节点完成次数上限 `EngineConfig.max_node_loops`（默认 50）。
- 乐观锁（实例行 version）：所有写命令统一触碰实例行（`CommandContext.touch`），
  同实例并发写在提交时串行化；冲突自动重试 `lock_retries`（默认 3）次。
- 时间戳统一 naive UTC（`procedo.clock.utc_now`）：多副本时钟可比，
  各机器以 NTP 对齐；注入测试时钟走 `EngineConfig.now`。

### 墙钟逃逸清单（FakeClock 管不到的三处）

引擎命令与 Job 调度全走 `EngineConfig.now`，但宿主直调以下路径仍是墙钟
（2026-10-21 盘点成文）：

- `OutboxConsumer.poll` 的 `delivered_at` 与 `purge_delivered` 截止时刻
  （`procedo/events/consumer.py`）；
- `DirectoryStore` 的委托窗口/撤销读取（示例目录 `examples/org_directory/delegation.py`——
  引擎内 `delegation_of` 已穿 `config.now`，仅宿主绕过引擎直调分叉）；
- 全部 ORM 列级 `default=_now`（created_at 等行内时间戳——审计展示用，
  不参与语义判定；已办行 `archive_task` 的 cost_seconds 除外，其用 config.now）。

设计器/独立进程环境变量：`PROCEDO_SETUP`（宿主四钩子 nodes/org/vocabulary/
handlers，web/rest/mcp 三面统一经 `contrib.assembly`）、`PROCEDO_VOCABULARY`
（仅函数子集）、`PROCEDO_CORS_ORIGINS`（web 跨域白名单，缺省不挂 CORS）、
`PROCEDO_DEFINITIONS_DIR`（文件事实源目录）。
- 历史分级 `history_level`：`none`（不落事件）/ `activity`（仅流程与节点）/
  `full`（默认；`audit` 为保留档，当前实现同 full 全记）。
- 完结实例归档：`history.archive_instance(id)` 导出 JSON 冷存。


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


## 消息用法四模式（spec §7 等待与唤醒的应用手册）

以「外部系统与流程交互」视角组织，引擎侧原语只有两个：`publish_message`（发后不管，可缓冲）与 `correlate_message`（同步要回执，不缓冲）。

1. **单实例**（同一业务键至多一个在途实例）：`start_on_message` 声明 + 发布侧带业务关联键。第一条消息启动实例，同键在途期间后续消息不再启新实例（定格防重并集）。适合「一个订单/一张单一个流程」。
2. **请求-回复（唯一关联键）**：等待节点声明 `correlation_key`，键里带每次交互的唯一标识（如 `instance.id` 或调用方生成的请求 ID）——并发实例互不串单。**Zeebe 官方对 AI agent 异步工具回调的推荐做法**；发布方需要回执时用 `correlate_message`，同步拿到被哪个实例消费。
3. **等回函或超时**（二元竞速，全行业主形态）：wait 节点同时声明 `message` 与 `timeout`，出边挂 `wait.result == 'matched' | 'elapsed'` 条件分流——「等签署回调，三天没回转人工」一类场景的标准写法。
4. **纯延时**：只声明 `timeout`（「等 N 分钟后继续」）——冷却期/延后处理；暂停冻结、恢复顺延。**周期性触发**（每小时跑一次）不属于等待节点，那是定时启动流程的调度域。

运维：`procedo message waiting [--name X --key Y]` 反查谁在等什么；`engine.messages.waiting(...)` 同款编程面。
