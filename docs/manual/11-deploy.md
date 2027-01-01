# 11 部署与三种用法

本章讲上线相关的事：数据库形态怎么选、什么时候要迁移、多副本并发怎么理解，
以及 CLI / REST / MCP 三面的概览。部署与运维的完整细节（表结构、超时调度、
运维清单）在 `docs/integration.md`，本章只给你决策需要的部分。

## 三种数据库形态

```python
ProcessEngine()                                        # 1. 内存 SQLite：测试与试验
ProcessEngine(EngineConfig(db_file="procedo.db"))      # 2. 文件 SQLite：单机持久化
ProcessEngine(EngineConfig(
    db_file="postgresql+psycopg://user:pw@host/procedo"))  # 3. PostgreSQL：生产部署
```

规则很简单：`db_file` 是完整连接串（含 `://`）就原样透传，否则当 SQLite 文件
路径包装。`db_url` 字段是等价的直接写法。环境变量 `PROCEDO_DB` 走同一个解析
规则，**REST / MCP 服务形态与 Alembic 迁移认它；设计器 web 不认（用
`PROCEDO_DESIGNER_DB`，且不连运行时库）；CLI 不认——一律显式 `--db`**
（`demo` / `demo-full` 恒为内存库，不接库参数）：

```bash
uv run procedo init --db /data/procedo.db
PROCEDO_DB=postgresql+psycopg://user:pw@host/procedo uv run uvicorn examples.rest.app:app
```

引擎构造时自动建表（`create_all`）——单机 / 嵌入式形态**完全不用管迁移**。
只有「独立部署 + 库结构要随版本演进」才需要 Alembic（安装 `procedo[migrations]` extra，`migrations/` 目录在源码/sdist 内）：
`alembic upgrade head` 与引擎自动建表同源同构，不冲突；既有 create_all 的
老库先 `alembic stamp 0001_baseline` 再 `alembic upgrade head`（0002+ 的
存在性守卫会补缺失列；直接 `stamp head` 会跳过补列）。

## 并发模型（一段话版）

**同一实例的操作靠实例行乐观锁串行化；不同实例天然并行；Job 靠 CAS 原子认领
恰一次执行。**因此部署多副本（多个 web 进程、独立 tick worker、多外部 worker）
**不需要任何分布式锁组件**。并发语义的测试证据矩阵与细节见
`docs/integration.md` 的「并发模型」节。

超时驱动记得配：单进程用 `engine.jobs.start()`（需 `procedo[jobs]`；REST 示例缺省开且缺 APScheduler 时降级告警，设 `PROCEDO_JOBS=off` 可关；设计器 web 进程缺省关，`PROCEDO_JOBS=on` 才开），
多副本部署跑一个独立 worker（`uv run procedo tick` 挂 cron / systemd）。

## CLI 速查

无代码操作与运维面（`uv run procedo <命令>`，全部认 `--db`）：

| 命令 | 干什么 |
|---|---|
| `demo` / `demo-full` | 跑示例（第 1 章用过） |
| `walkthrough <模板> [--script 剧本]` | 演练台：真实实例逐步走查，每步打印步单 |
| `validate <模板>` | 校验模板 |
| `deploy <模板>` | 部署（版本判定报告 + 幂等去重 + 破坏性清单） |
| `init` | 建表 |
| `tick` | 执行到期超时 Job（外部定时器形态） |
| `retire <code>` / `purge <code> --force` | 定义退役 / 物理删除 |
| `drift <目录>` | git 模板与库对账（未部署 / 库多余 / 库落后三张清单） |
| `instance vars / vars-set / var-history` | 实例变量读 / 写 / 血缘 |
| `task claimable <user> --org org.yaml` | 我可认领的候选待办 |
| `message waiting` | 等待中的订阅反查 |

`drift` 值得一提：模板文件放 git 管理、部署进库，「两边谁多谁少」用它对账——
CI 里跑一条，防止图纸漂移。

## REST 与 MCP：两种独立服务形态

REST 与 MCP stdio 传输面按 2026-12-31 拍板外移为**参考示例工程**（在 `examples/` 下，随源码包 sdist 分发、
不进 wheel，可拷进项目改框架与鉴权；MCP 的 21 个工具契约核仍在 wheel `procedo.contrib.mcp`）。
内核代码本身不含任何 HTTP / 协议逻辑，核心依赖也不含 FastAPI / uvicorn / mcp SDK。使用示例需先装
`pip install fastapi "uvicorn[standard]"`（REST/web）与 `pip install "mcp>=1.10.1,<2"`（MCP），并在源码或 sdist 根目录运行。
REST 独立进程内置轮询缺省开启：装 `pip install "procedo[jobs]"` 后自动跑后台调度；未装 APScheduler 时**降级为告警并跳过轮询、HTTP 照常启动**（超时任务可外部跑 `procedo tick` 或设 `PROCEDO_JOBS=off` 免告警）：

**REST `/v2`**（参考示例 `examples/rest/`）——对外集成面。两种装配：

```bash
# 形态 A：独立进程（读 PROCEDO_DB / PROCEDO_ORG 环境变量；内置轮询需 pip install "procedo[jobs]"）
uv run uvicorn examples.rest.app:app --port 8902

# 形态 B：把 examples/rest/ 拷进宿主后，挂进宿主自己的 FastAPI（宿主自带引擎与鉴权）
# from examples.rest import register_rest_routes; register_rest_routes(app, engine)
```

覆盖内核的查询与操作面：实例搜索与生命周期动作、任务办理、变量读写、
消息、Job、故障单等三十余端点（清单见 `docs/API.md` 与 spec §12）。
鉴权归宿主（`X-Procedo-Actor` 头带操作人身份）。

**MCP**（契约核在 wheel `procedo.contrib.mcp`，stdio 壳示例在 `examples/mcp/server.py`）——AI 工具面，
21 个工具让 AI 客户端驱动完整生命周期（部署、发起、办任务、暂停恢复、修故障）：

```bash
uv run python -m examples.mcp.server    # stdio 形态（源码/sdist 根目录）；PROCEDO_DB 同约定
```

工具分四域：定义域（校验 / 试跑 / 部署 / 对账）、实例域（发起 / 查询 /
信号 / 变量）、任务域（待办 / 认领 / 办结 / 驳回）、故障域（故障单 / 处置）。
写类工具的 actor 参数必填——AI 操作同样要归因。

场景回归：`procedo scenario run <定义.json> <场景.json> [--deploy] [-v]`——
退出码 0 全绿 / 1 断言失败 / 2 脚本或引擎错误（CI 直接据此判红绿）。

### 场景脚本长什么样

一份脚本走一条业务路：`steps` 按动作推进，`assertions` 只断言用户看得见的事实
（终态、已办行、变量、选中边、还停在哪）。完整示例见
`examples/04_expense_scenario.json` 与 `examples/05_timeout_scenario.json`，最小形状：

```json
{"name": "小额直通", "start_user": "u_zhang", "variables": {"amount": 20000},
 "steps": [
   {"node": "submit", "by": "u_zhang", "action": "complete"},
   {"node": "manager", "by": "u_manager", "action": "complete"}],
 "assertions": [{"type": "final_state", "equals": "completed"}]}
```

- `steps` 每步 `node` + `by` + `action`（`complete` / `reject` / …），可带 `comment` 与 `variables`；
  `{"clock": {"advance_minutes": 7200}}` 推虚拟时钟，让超时类 Job 当场兑现。
- 断言六型（`type` 决定含义，其余键是条件）：

| `type` | 写法 | 断的是什么 |
|---|---|---|
| `final_state` | `{"type": "final_state", "equals": "completed"}` | 脚本走完后实例的状态 |
| `visited` | `{"type": "visited", "contains": ["sign"]}` / `"not_contains": [...]` | 走过 / 没走过哪些节点 |
| `task` | `{"type": "task", "node": "sign", "outcome": "agree", "count": 2}` | 已办行；`node` / `outcome` / `by` / `count` 给几个按几个筛 |
| `variable` | `{"type": "variable", "name": "amount", "equals": 60000}` | 变量终值；比较写 `{"op": ">", "value": 50000}` |
| `route` | `{"type": "route", "node": "route", "selected": "route->sign"}` | 某节点选中了哪条边；边 id＝`起点->终点` |
| `pending` | `{"type": "pending", "node": "submit"}` / `{"type": "pending", "empty": true}` | 走完后还停着哪个节点的待办 / 一个待办都不剩 |

- 脚本走完时实例没到终态也算通过（「会签一人驳回」本来就停在员工的待办上），
  靠 `pending` 断言钉住；输出末行写明终态。
- 输出末尾有**覆盖照明**：哪个节点/连线没被测到会列出来，照着补脚本。
  `--deploy` 先发布再跑；`-v` 打印逐步执行表。

另有 web 内部面参考示例（`examples/web/`，流程设计器的后端）与前端设计器
（`designer/`），那是流程的审阅与模拟测试工具（发布前拿证据、运行后审计回看），
不属于运行集成面——详见 `designer/README.md`。

## 本章小结

- 三库形态一句话：内存试验、文件单机、PostgreSQL 生产（内存库为单连接，引擎在连接层串行化并发命令——多线程重负载请选文件/PG）；`PROCEDO_DB` 是
  REST / MCP 与 Alembic 的约定（设计器 web 用 `PROCEDO_DESIGNER_DB`），CLI 显式 `--db`；
  嵌入式形态不用管迁移。
- 并发模型一句话：乐观锁串行化同实例、跨实例天然并行、Job CAS 恰一次——
  多副本不需要分布式锁。
- CLI 覆盖运维与无代码体验；REST / MCP 是内核之上的插件层开放面，
  能力同构、鉴权归宿主。
