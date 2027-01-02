# 设计器后端参考示例（examples/web）

给 `designer/` 前端（可嵌入流程编辑器核心 `<FlowEditor />`、独立外壳（当前模型设计 | 流程设计可见，表单设计由 `FORM_DESIGN_ENABLED=false` 隐藏、代码与 `/api/forms` 保留）、定义管理样例 `DefinitionManagerShell`、Agent 对话协同面板 `AgentCollabPanel`）配套的后端 FastAPI 参考工程。随源码包（sdist）分发、**不在 pip wheel 里**，定位是「可以拷进宿主改改的参考工程」——路由、文件目录解析、鉴权方式都可按你的项目定制。

前端组件用法、设计器职责、完整接口表与样式铁律见 [designer/README.md](../../designer/README.md)。

## 1. 启动与挂载方式

依赖：`pip install procedo fastapi "uvicorn[standard]"`（独立跑后台超时轮询再装 `procedo[jobs]`）。

### 方式一：独立进程跑（最省事，适合本地画流程）

```bash
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
  uv run uvicorn examples.web.app:app --port 8901
```

然后前端开发模式（`cd designer && npm run dev`，页面在 `http://localhost:5173`）会自动把 `/api` 代理到 8901。`uvicorn` 导入的 `app` 对象是惰性创建的（`examples/web/app.py` 里的 `__getattr__`），import 模块本身不会立刻建库文件。

### 方式二：挂进你自己的 FastAPI 应用（推荐用独立子应用）

```python
from examples.web.app import create_app, create_designer_app, register_designer_routes

# 方式 A：独立子应用挂载（推荐）——路由、app.state、异常处理器都隔离在 /designer 子树内，
# 不会覆盖宿主自己的错误处理或 state。
designer_app = create_designer_app(
    engine,
    definitions_dir="./flows",
    forms_dir="./flows/forms",
    models_dir="./flows/models",
)
app.mount("/designer", designer_app)
# 前端嵌入 mountProcedoDesigner(el, { apiBase: '/designer', ... })

# 方式 B：直接挂到宿主 app 上（共用 app.state 和异常处理表）
register_designer_routes(app, engine, definitions_dir="./flows")
```

精确函数签名（均已按源码核对）：

- `create_app(db_file=None, *, definitions_dir=None, vocabulary=None, drafts_dir=None, forms_dir=None, models_dir=None, designer_lib_dir=None) -> FastAPI`：建一套完整独立 FastAPI（内部自建引擎，参数 `db_file` 是设计器会话库路径，不传默认内存 SQLite）。
- `create_designer_app(engine, *, definitions_dir=None, vocabulary_source=None, drafts_dir=None, forms_dir=None, models_dir=None) -> FastAPI`：用传入的 `engine` 建独立子 FastAPI（注意参数名是 `vocabulary_source: str | None`，不是 `vocabulary`）。
- `register_designer_routes(app, engine, *, definitions_dir=None, vocabulary_source=None, drafts_dir=None, forms_dir=None, models_dir=None) -> None`：把路由直接注册到给定的 FastAPI 上。

前端 `apiBase` 记住是 **`/api` 之前的前缀**：独立跑同源填 `''`；挂在 `/designer` 下就传 `'/designer'`（前端会请求 `/designer/api/...`，**不要传 `/api`**）。

## 2. 数据库边界：故意不碰宿主生产库

- 设计器自己有一个会话引擎，默认是**进程内内存 SQLite**，里面只存发布到设计器会话库的流程版本和 `simulated=True` 的模拟实例记录，进程重启即消失。
- **宿主挂载形态下模拟默认隔离（2027-01-02 起）**：`create_designer_app(engine, ...)` / `register_designer_routes(app, engine, ...)` 不传 `simulation_engine` 时，`simulate` 与 `scenarios/run` 自动走**独立模拟会话引擎**（独立内存库，共享宿主的节点注册表 / 词汇端口 / 组织目录 / handler 名录）——模拟实例行**不再落宿主生产库**。旧行为可显式传 `simulation_engine=engine` 复现（模拟行写传入引擎的库，文档此前描述的就是这个形态）；`validate` 与 `publish` 恒走主引擎（部署期校验需要宿主真实 handler 与目录实体）。辅助装配见 `examples/web/simulation_engine.py::create_simulation_engine`。
- **`PROCEDO_DB` 环境变量被本模块故意忽略**——设了也只会在启动时打一行 warning 提示，不会连上去写。这样设计是为了防止设计器的试跑/发布把用户的生产库搞乱。
- 想保留设计器会话库数据用于排查时，显式设 **`PROCEDO_DESIGNER_DB=/独立路径.sqlite`** 指向一个与生产库分开的文件。

## 3. 流程草稿、定义文件、表单、模型都存哪

`examples/web` **不在内核数据库里建草稿表**，草稿和各类文档全部存磁盘 JSON 文件：

| 数据 | 存哪 | 目录解析优先级 |
|---|---|---|
| 流程草稿 | `<drafts_root>/<code>.json`（`DraftStore` 写 `spec` + `layout` + `seq` 文件；发布到设计器会话库成功后删除该文件，下次新建草稿 `seq` 从 1 开始） | 显式 `drafts_dir` 参数 > `<definitions_dir>/.drafts` > 会话 SQLite 文件旁的 `.drafts` > 独立临时目录 |
| 流程定义模板 JSON（文件模式） | `<definitions_dir>/*.json`（通过 `/api/files` 读写） | 由显式 `definitions_dir` 参数或环境变量 `PROCEDO_DEFINITIONS_DIR` 指定。保存前做装载与设计期校验（有 ERROR 不落盘）；原子写入；自动剥掉 `major` / `revision` / `status` / `version`（版本号交给 `procedo deploy` 判定） |
| 表单记录（含编译产物 `compiled`） | `<forms_dir>/<code>.json` | 显式 `forms_dir` > `<definitions_dir>/forms/` > 会话库旁 `.forms` > 独立临时目录 |
| 业务模型记录 | `<models_dir>/<code>.json` | 显式 `models_dir` > `<definitions_dir>/models/` > 会话库旁 `.models` > 独立临时目录 |

> `POST /api/definitions/{code}/publish` 支持两种入口（2027-01-02 起）：带 body `{"spec": <定义 JSON>}` 时**直发当前内存内容**（不读也不写 `.drafts`，`?published_by=` 做归因）；不带 body 走旧行为（读草稿发布、成功删草稿文件）。校验失败一律 422 且不留任何痕迹。

> **只有配置了 `definitions_dir` 才会挂载 `/api/files*` 和场景文件接口**。没配 `definitions_dir` 时 `/api/files` 返回 404（并不是服务坏了），前端「打开流程」对话框走 `/api/definitions` 读写会话草稿和会话库。

## 4. 环境变量一览

| 环境变量 | 作用 | 默认行为 |
|---|---|---|
| `PROCEDO_DEFINITIONS_DIR` | 定义模板 JSON 所在目录（启用文件模式，额外挂出 `/api/files*` 与场景文件接口） | 不设置（非文件模式） |
| `PROCEDO_ORG` | 组织目录 YAML 文件路径（装配组织目录与默认组织取人函数） | 不设置则无组织目录 |
| `PROCEDO_SETUP` | 自定义扩展模块路径（可含 `nodes` / `org` / `vocabulary` / `handlers` 钩子） | 不设置 |
| `PROCEDO_VOCABULARY` | 追加表达式函数工厂 `模块:工厂函数` | 不设置；优先级低于显式 `vocabulary` / `PROCEDO_SETUP` 的 `vocabulary` 钩子 |
| `PROCEDO_CORS_ORIGINS` | 允许的跨域来源逗号清单（如 `http://localhost:5173`） | **不挂 CORS 中间件**（同源或 vite 代理不需要） |
| `PROCEDO_JOBS` | 是否开启后台超时 Job 轮询 | **`off`（默认关闭）**；设为 `on` 开启（仍需装 `procedo[jobs]`） |
| `PROCEDO_DESIGNER_DB` | 设计器会话库落盘路径 | 不设则内存 SQLite |
| `PROCEDO_DB` | —— | **被忽略**（启动打 warning），防止误写宿主生产库 |
| `PROCEDO_DESIGNER_LIB` | 前端嵌入产物目录（指向 `npm run build:lib` 生成的 `designer/dist-lib` 或 sdist 预构建目录） | 不设则不挂 `/designer-lib` 与 `/designer-demo`、`/designer-manager`、`/designer-agent` 演示页；目录不存在直接报错（不会静默猜路径） |

独立进程内置 `/api` 路由前缀都是 `/api`；`/designer-lib`、`/designer-demo`（只读嵌入）、`/designer-manager`（定义管理样例，`?mode=readonly` 看默认只读）、`/designer-agent`（Agent 对话协同演示）只有在提供了 `designer_lib_dir` 或 `PROCEDO_DESIGNER_LIB` 时才挂载（它们是非 `/api` 宿主便利页，不进 23/28 接口契约冻结）。用 `create_app` / `create_designer_app` / `register_designer_routes` 自己传参时，目录参数优先于对应环境变量（演示页只在 `create_app` 挂载）。

## 5. `/api` 接口面与测试

- `/api` 路径清单由 `examples/web/tests/test_web_api_surface.py` 冻结：**基础 23 个路径（28 个 HTTP 操作）**，在配置 `definitions_dir` 时再加 **3 个路径（6 个操作）**（`/api/files`、`/api/files/{file_name}`、`/api/definitions/{code}/scenario`）。完整表格见 [designer/README.md](../../designer/README.md) 第六节。
- 部署期扩展的 `procedo` API 兼容声明：本包在 `__init__.py` 里声明了 `REQUIRES_PROCEDO_API = "3.0"`，引擎 `API_VERSION` 升主版本时需同步。

## ⚠️ 安全提醒

设计器 API **没有登录和写权限校验**：只要能访问这些接口的人就能保存/删除流程文件、表单和模型，也能调用发布/模拟接口。`readonly` 或 `DefinitionManagerShell` 默认只读只是前端隐藏编辑按钮的界面模式，后端写端点照样开放。

管理员写面正确挂法（依赖挂在承载路由的子 `FastAPI` 实例上，再 `mount` 到宿主）：

```python
from fastapi import Depends, FastAPI, Header, HTTPException
from examples.web.app import register_designer_routes


def require_admin(x_actor: str | None = Header(default=None)) -> str:
    if x_actor != "u_admin":  # 换成宿主真实登录态与角色校验
        raise HTTPException(status_code=403, detail="需要流程管理员权限")
    return x_actor


sub = FastAPI(dependencies=[Depends(require_admin)])
register_designer_routes(sub, engine, drafts_dir="./.drafts")
app.mount("/designer", sub)
```

> 注意：把 `dependencies` 挂在**父** `FastAPI(dependencies=[...])` 再 `mount` 子应用不会拦住子应用路由，必须挂在承载路由的这个 `sub` 上（回归测试 `tests/test_agent_session.py` 已钉住）。

## 5.1 Agent 对话协同会话辅助（`agent_session.py`）

给宿主后端的对话/Agent 循环用的纯逻辑参考实现（不依赖前端 React，也不自带 HTTP 路由）：

- `AgentDraftSession(initial_spec)`：持有权威 `spec` 与单调 `seq`；`submit_candidate(spec, base_seq=...)` 提交 Agent 完整流程 JSON（保留最近 50 版底稿快照，晚到回调的 `base_seq` 落后也会立即判 `stale`）；`edit_from_canvas(spec)` 把画布手改回写并 `seq+1`。
- `adopt_candidate(force=False)`：过期候选默认抛 `StaleCandidateError` 拒绝盲盖；只有人明确确认后才传 `force=True` 覆盖并推进 `seq`。前端可配 `<AgentCollabPanel />` 或 TS 纯函数 `createAgentSession` 等同构状态机。
- `deploy_confirmed(engine, spec, published_by=..., confirm=True)`：只有 `confirm=True` 且 `published_by` 非空才走 `engine.repository.deploy`（与 `/publish` body `spec`、`procedo deploy` 同一条校验与版本判定管线）；`published_by` 在生产中应由服务端会话身份提供，不要轻信前端自报。

## 跑本示例测试

```bash
.venv/bin/pytest examples/web/tests      # 或 uv run pytest examples/web/tests
```
