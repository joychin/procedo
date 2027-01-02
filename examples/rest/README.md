# REST `/v2` 接口参考示例（examples/rest）

对外 HTTP REST 接口面参考实现（FastAPI），随源码包（sdist）分发、**不在 pip 安装的 wheel 包里**。引擎内核本身不含任何 HTTP 框架代码，全部 HTTP 路由、参数映射、游标分页、错误码转换都写在这个目录里，方便你：

- 直接当独立 HTTP 服务跑起来用；或
- 拷进自己的 FastAPI 项目改鉴权、改路径前缀（需要自己在 `include_router` 或网关层加前缀）、换响应格式。

## 快速启动与依赖

先装 Web 依赖（不在核心依赖里）：

```bash
pip install procedo fastapi "uvicorn[standard]"
# 想让后台定时轮询超时任务（timeout Job），再装 jobs extra（APScheduler）：
pip install "procedo[jobs]"
```

### 方式一：独立进程启动（在仓库根目录或 sdist 根目录）

```bash
PROCEDO_DB=/tmp/rest-demo.db uv run uvicorn examples.rest.app:app --port 8000
# 有 .venv 时也可：PROCEDO_DB=/tmp/rest-demo.db .venv/bin/uvicorn examples.rest.app:app --port 8000
```

启动后：

- OpenAPI 文档与接口调试页：浏览器打开 `http://127.0.0.1:8000/docs`。
- 所有业务接口都在 **`/v2`** 前缀下。完整 **40 个路径模板（41 个 HTTP 操作）**逐条清单见仓库 [docs/API.md](../../docs/API.md) 第 13 节。

### 方式二：挂进你已有的 FastAPI 应用

```python
from fastapi import FastAPI
from procedo.api import ProcessEngine, EngineConfig
from examples.rest import register_rest_routes, create_app

app = FastAPI()
engine = ProcessEngine(EngineConfig(db_file="./app.db"))
register_rest_routes(
    app, engine
)  # 参数只有 (app, engine) 两个；路由固定挂 /v2 前缀，无 prefix 参数

# 如果想让 create_app 帮你建好独立引擎再直接 uvicorn 跑，也可以：
# standalone_app = create_app(db_file="./app.db")   # create_app(db_file=None) 只收这一个参数
```

拷进自己项目时：包内相互 import 全用的相对路径，`register_rest_routes` 只依赖 `procedo.api`（错误状态码映射借用 wheel 内 `procedo.contrib._http_errors`），因此可以把 `rest/` 目录拷到你包里任意位置改包名。

## 环境变量（仅独立进程装配生效）

通过 `procedo.contrib.assembly.assemble_engine` 装配引擎时读取：

| 环境变量 | 含义 | 默认值与说明 |
|---|---|---|
| `PROCEDO_DB` | 引擎连接串（SQLite 路径或 SQLAlchemy URL） | 不设时用 `./procedo.db`（SQLite 文件） |
| `PROCEDO_ORG` | 组织目录 YAML 路径（配了自动装组织取人词汇） | 不设则无组织目录 |
| `PROCEDO_SETUP` | 自定义装配模块名（定义 `nodes` / `org` / `vocabulary` / `handlers` 四个可选钩子） | 不设 |
| `PROCEDO_VOCABULARY` | 额外表达式函数工厂，格式 `模块:函数名` | 不设 |
| `PROCEDO_JOBS` | 是否启动后台超时 Job 轮询器 | **`on`（默认开启）**；设为 `off` 关闭。未装 `procedo[jobs]` 时只打一条告警、跳过轮询，HTTP 接口照常服务（可手动 `procedo tick` 触发到期处理） |
| `PROCEDO_JOB_INTERVAL` | 后台轮询间隔秒数 | 默认 `30`（秒） |

> 若是用 `register_rest_routes(app, engine)` 挂到你自己的应用上，引擎是你自己构造的，上面环境变量不会自动作用于你的引擎——handler、组织目录、超时调度都按你自己的 `ProcessEngine` 配置来。

## 接口使用要点

### 1. 同步发起与异步发起

- 普通发起：`POST /v2/instances`，请求体 `{"flow_code": "simple_approval", "variables": {...}, "start_user": "..."}`（精确字段名以 `/docs` 或 OpenAPI 为准）——立即创建实例返回 id，流程碰到人工任务就停在待办里。
- 同步等待结果：请求体里加 **`"sync": true`**——引擎在一次请求里把能自动跑的步骤全跑完：
  - 流程已完结返回 `200` 和结果信封（`result` 由流程定义的顶层 `response` 字段决定返回哪些变量）；
  - 中途遇到人工待办或 `wait` 节点返回 `202`（`result` 为 `null`），流程继续挂着等人工/消息，客户端之后调 `GET /v2/instances/{instance_id}/result` 轮询最终结果。
- 实例列表用游标分页（`cursor` 翻页），任务动作接口支持 `claim` / `unclaim` / `complete` / `reject` / `transfer` / `assist` / `complete_assist` / `consult` / `complete_consult` / `add_countersigner` / `withdraw` / `anticipate` 等（完整路由表见 `docs/API.md` 第 13 节）。

### 2. 操作人身份怎么传

REST 层读操作人（actor）的优先顺序：

**请求体里的 `body.actor` > HTTP 头 `X-Procedo-Actor` > 请求体里的兼容字段 `body.user`**，三个都没有时返回 `422`。

所有写操作都会把最终确定的 `actor` 记进已办记录和审计事件的 `acted_by`。

### 3. 错误响应格式

非 2xx 响应统一形如（源码 `procedo/contrib/_http_errors.py::error_payload`）：

```json
{"error": {"code": "TaskNotAvailableError", "message": "任务当前不可办理或不存在", "details": {}}}
```

- `code` 是**引擎抛出的 Python 异常类名**（如 `NotFoundError` 404、`TaskNotAvailableError` / `DuplicateStartError` / `JobStateError` 409、`InvalidDefinition` 422 且 `details.issues` 附逐条校验问题、`ConditionError` / `DefinitionError` 422 等），前端或调用方可以按类名分支判断；
- 未识别的普通 `ProcedoError` 默认映射为 HTTP 500。

## ⚠️ 安全前置条件（上生产前必读）

**这套参考 REST 接口只负责「把 actor 传进引擎」，不校验「这个 actor 是不是该任务的当前办理人」，也不验证 `X-Procedo-Actor` 请求头是不是真的。**

也就是说：如果不加保护直接暴露到网络，任何人只要在请求头里写一个别人的名字，就能替别人认领、同意、驳回任务。

引擎设计如此：**鉴权与权限拦截是宿主的职责，不在内核里**。生产接入时你必须做到至少一条：

1. 在 `register_rest_routes` 之前加一个 FastAPI 中间件/依赖注入：校验登录凭证（Session / JWT / 网关 Header），由服务端确定当前真实用户，并覆盖或拒绝客户端自报的 `X-Procedo-Actor` / `body.actor`；同时
2. 在执行 complete/reject/claim 等动作前校验「当前用户是这张任务的 assignee 或在候选名单内」（或直接查询宿主待办后只让本人调宿主自己的接口）；
3. 不要把这个 `/v2` 服务未加网关直接暴露到不可信网络。

## 跑本示例测试

```bash
.venv/bin/pytest examples/rest/tests      # 或 uv run pytest examples/rest/tests
```
