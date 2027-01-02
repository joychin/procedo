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
| `instance start <code> --user <u> [--sync] [--vars '<json>']` / `instance result <iid>` | 发起实例（`--sync` 适合纯自动流程）/ 查状态与 `result` 信封（未完成为 `null`） |
| `instance vars <iid> / vars-set / var-history` | 实例变量读 / 外部受控合并写（带白名单、类型、终态/`paused` 拦截）/ 血缘查询（均带 `--db`，默认 `./procedo.db`） |
| `task claimable <user> --org org.yaml` / `task list [--assignee ...] [--flow-code ...] [--priority ...] [--due-before <ISO>]` | 我可认领的候选待办 / 按办理人、流程编码、优先级、到期上限查待办 |
| `message waiting` | 等待中的消息订阅反查 |

说明：上表各查库/写库命令都认 `--db`（默认当前工作目录 `procedo.db`，**不读 `PROCEDO_DB`**）；但 `validate`、`graph`、
`demo`、`demo-full` 这类纯本地/内存命令不接 `--db`。跑 `procedo <命令> --help` 以 Typer 实际打印的参数为准。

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
消息、Job、故障单等共 **40 个路径模板（41 个 HTTP 操作）**（逐条清单见 `docs/API.md` 第 13 节，实时接口文档见服务的 `/docs`）。
鉴权归宿主（`X-Procedo-Actor` 头带操作人身份；引擎和 REST 示例本身不校验「这个人是不是 assignee」，上生产前必须由宿主鉴权拦截）。

**MCP**（契约核在 wheel `procedo.contrib.mcp`，stdio 壳示例在 `examples/mcp/server.py`）——AI 工具面，
21 个工具让 AI 客户端驱动完整生命周期（校验/部署、发起与查询、办理与驳回、消息与故障处置）：

```bash
uv run python -m examples.mcp.server    # stdio 形态（源码/sdist 根目录）；读 PROCEDO_DB（缺省 ./procedo.db）与 PROCEDO_ORG
```

工具分域覆盖：定义（校验 / 模拟试跑 / 部署）、实例（发起 / 查询 / 变量）、任务（待办 / 认领 / 办结 / 驳回 / 撤回等）、
消息与故障处置。写类工具的 actor 参数必填——AI 操作同样要归因。

场景回归：`procedo scenario run <定义.json> <场景.json> [--deploy] [-v]`——
退出码 0 全绿 / 非 0 失败（断言不过或脚本/引擎报错，CI 直接据此判红绿）。

**重要前提：这条 CLI 跑的是不挂组织目录和词汇的裸引擎。** 读 `procedo/cli/scenario.py` 源码可见，
它内部固定执行 `engine = ProcessEngine(EngineConfig(db_file=db))`——`--db` / `--deploy` / `--verbose` 之外没有挂
`org` 或 `expression_functions` 的参数，运行前的预检也只拦 ERROR（`IssueLevel.ERROR`），因此 `manager_of`、
`users_with_role` 这类函数报出的 `expression.function.unknown` **警告会被放行进运行**，随后在派工那一步抛
`undeclared reference to 'manager_of'` 并停在失败步（退出码 1）。

- **纯固定人名的定义、或假人演示流程**：直接用上面 CLI 最方便。
- **正式流程（按组织规则找人）**：在项目里写一个小验收脚本，用配好组织与词汇的引擎调 `run_scenario`
  （底层走 `start_simulation` 模拟实例，日常待办查询默认排除，不污染业务待办；传 `spec=` 字典时可直接跑未发布草稿，不依赖 `--deploy`）：

  ```python
  import json
  from pathlib import Path
  from procedo.api import run_scenario

  spec = json.loads(Path("flows/expense.json").read_text(encoding="utf-8"))
  script = json.loads(Path("flows/expense.scenario.json").read_text(encoding="utf-8"))
  # engine 须已按 EngineConfig(org=org, expression_functions=cel_vocabulary(org)) 装配
  report = run_scenario(engine, spec["code"], script, spec=spec)
  assert report.ok, (report.final_state, report.assertions)
  ```

  剧本顶层务必显式写 `"start_user"`（组织里存在的真实发起人 id；省略时默认发起人不在组织里，按上级找人也会失败）。
  `steps` 里的 `by` 直接写按规则预期应派到的人——剧本定位待办会按 `by` 匹配办理人/候选人，派错人剧本即红。

### 场景脚本长什么样

一份脚本走一条业务路：`steps` 按动作推进，`assertions` 只断言用户看得见的事实
（终态、已办行、变量、选中边、还停在哪）。完整示例见
`examples/04_expense_scenario.json` 与 `examples/05_timeout_scenario.json`（两者配套 `04_expense_claim.json`，里面有
`{"clock": {"advance_minutes": 2880}}` 虚拟推钟、`task` / `variable` / `visited` / `pending` 多种断言的真实写法）。
除了任务步，步里也可以写等待假设 `{"wait": "<等待节点编码>", "result": "matched", "payload": {...}}`。
注意场景脚本顶层不要从 `simulate` 照抄 `controls.decisions` 或 `controls.clock`——场景解析器会**显式报错**拒绝这两个键，
任务决策写在 `steps` 的任务步里、推钟写进 `{"clock": ...}` 步里即可。
下面这个最小例子已用 `procedo scenario run examples/01_simple_approval.json ... --deploy` 实测全绿
（`01` 里只有 `manager`、`finance` 两个办理节点，两个都办完才到终态）：

```json
{
  "name": "最小串行审批场景",
  "start_user": "u_zhang",
  "variables": {},
  "steps": [
    {"node": "manager", "by": "u_manager", "action": "complete"},
    {"node": "finance", "by": "u_finance", "action": "complete"}
  ],
  "assertions": [
    {"type": "final_state", "equals": "completed"},
    {"type": "pending", "empty": true}
  ]
}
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
（`designer/`）：可独立运行做图纸编辑 / 审阅 / 试跑，也可作为**定义管理或只读看图
组件嵌入宿主**（`create_designer_app(engine, ...)`；模拟默认走独立会话引擎，
`validate`/`publish` 作用于传入的主引擎——写哪个库由宿主装配的路由目标决定）。
详见 `designer/README.md`。

## 本章小结

- 三库形态一句话：内存试验、文件单机、PostgreSQL 生产（内存库为单连接，引擎在连接层串行化并发命令——多线程重负载请选文件/PG）；`PROCEDO_DB` 是
  REST / MCP 与 Alembic 的约定（设计器 web 用 `PROCEDO_DESIGNER_DB`），CLI 显式 `--db`；
  嵌入式形态不用管迁移。
- 并发模型一句话：乐观锁串行化同实例、跨实例天然并行、Job CAS 恰一次——
  多副本不需要分布式锁。
- CLI 覆盖运维与无代码体验；REST / MCP 是内核之上的插件层开放面，
  能力同构、鉴权归宿主。
