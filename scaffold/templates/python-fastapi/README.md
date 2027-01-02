# {{project_name}}

这是用 `procedo scaffold new` 生成的宿主审批应用骨架（模板名 `python-fastapi`，当前模板版本 **7**）。
它不是「只有一个空引擎」——**默认生成后就已经自带了一个可跑的报销审批示例（含待办中心桌面页、手机端页面、业务单据表、场景脚本和契约测试）**，你可以直接在上面改成自己的业务。

## 1. 装依赖、起服务、跑验收

```bash
pip install "procedo[conformance]" "uvicorn[standard]"
# 如需后台超时定时轮询，再装：pip install "procedo[jobs]"

# 起服务（默认端口 8000；若启动时找不到命令行 `app` 属性，见下方「应用对象怎么加载」）
uvicorn app.main:app --port 8000
```

**应用对象怎么加载**：`app/main.py` 用了惰性属性 `__getattr__("app")`（`import app.main` 本身不建库、不建引擎；只有访问 `app.main.app` 或 uvicorn 解析到它时才首次调 `create_app()`）。实测 uvicorn 支持 `app.main:app`；如果你的 uvicorn 版本对惰性 `__getattr__` 不兼容，也可以用工厂方式启动：

```bash
uvicorn --factory app.main:create_app --port 8000
```

启动后浏览器打开：

- `http://localhost:8000/`：**桌面待办中心**（待办 / 已办 / 我发起的 / 抄送我的四个视图 + 详情时间线、流程步骤条、路由决策表、审批操作按钮、发起报销表单）。
- `http://localhost:8000/m`：**手机移动端 H5 页面**（底部四个 Tab、待办筛选、全屏详情、底部动作弹层和发起表单）。
- 演示登录方式：这两个页面和接口通过 URL 参数 `?as=<用户id>` 或请求头 `X-Actor` 指定当前用户（`app/main.py` 里的 `_current_user` 占位假登录，用户必须在 `conformance/org.yaml` 里存在，比如 `u_zhang`、`u_bob`、`u_fin1`、`u_ceo`）。**接你的真实系统时请把 `_current_user`（或通过 `create_app(current_user=...)` 注入的函数）换成你的真实登录认证，永远不要直接信任请求体里的 `actor` 字段。**

跑契约与测试（验证生成出来的项目符合宿主六条契约）：

```bash
# 方式一：直接跑配置好的契约（会在测试库上执行；建议在副本/测试环境跑）
procedo conformance run -c procedo-conformance.json

# 方式二：跑 pytest 版契约测试（测试自己开临时库，不碰你的库）
pytest tests/test_conformance.py
```

在 `procedo-conformance.json` 里可以配置被测服务地址、鉴权头和**判例豁免**项。契约套件当前共 **13 个判例**（`C1`–`C12` 和 `C14`，例如待办按人过滤、认领池规则、动作从引擎下发、非办理人不能越权、actor 防伪造、驳回必须填理由、幂等处理迟到重复请求、错误分类映射、三类流程证据、冻结态无可用动作、模拟实例隔离、撤回仅限本人、多端同一数据源）。本项目配置文件里**没有 `card`（传阅卡）段**——传阅卡判例早已移除。

## 2. 目录结构和「哪些文件你能随便改」

文件归属由模板 `manifest.json` 的 `owners` 表声明，写在 `.procedo/scaffold.lock.json` 里，`procedo scaffold check` / `apply` 按它决定上游升级时能不能自动快进：

| 路径 | 归属 | 说明（升级策略） |
|---|---|---|
| `app/procedo_host.py` | `engine`（上游跟随） | **纯 JSON 待办路由**：`build_router(engine, auth, allow_withdraw=..., api_prefix="/api")` 返回待办、已办、抄送、证据等 JSON `APIRouter`；`install_error_handlers` 和 `CurrentUser` 也在里面。它本身不挂载页面壳、不写宿主 `app.state` |
| `app/procedo_engine.py` | `engine`（上游跟随） | 引擎构造与流程部署辅助（读 `flows/expense_claim.json` 部署、装配组织目录 `conformance/org.yaml` 等，详见该文件） |
| `app/procedo_designer.py` | `engine`（上游跟随） | `mount_designer` 设计器挂载助手（子应用 + 静态产物 + `/designer-view` 只读页） |
| `static/pui` | `engine`（上游跟随） | 纯 CSS 组件库与 JS 运行时样式基座（无框架依赖） |
| `conformance/`、`tests/test_conformance.py`、`procedo-conformance.json` | `engine`（上游跟随） | 契约样例流程与组织数据、测试入口和判例豁免配置 |
| `app/main.py`、`app/business.py`、`app/schema.sql` | `host`（你随便改） | **你的业务主文件**：登录占位、发起报销 `/api/claims`（把 `reason` 存业务表、流程变量只存金额与 `reject_reason` 等语义字段）、详情 `/api/instance-detail/{id}`、我发起的 `/api/my-instances`、表单模型 `/api/form-model`、页面壳 `/` 与 `/m` |
| `static/todo-center/` | `host`（你随便改） | 外置页面文件（`index.html`/`app.js` 等桌面端与 `mobile.html`/`mobile.css`/`mobile.js` 移动端，加上 CSS）。注意它和 `examples/todo_center/static/todo-center/` 在仓库里有逐字节同步守卫 |
| `static/designer/` | `host`（你随便改） | `/designer-view` 页面壳 HTML（`view.html`） |
| `flows/`、`scenarios/` | `host`（你随便改） | 流程模板 JSON（默认 `flows/expense_claim.json`）和场景回归脚本（默认 `scenarios/expense_smoke.json`） |

上游升级时 E 文件未改过则自动快进，本地改过的 E 文件不会硬覆盖，而是列出冲突 diff 让你合并；H 文件不动。

## 3. 待办路由、表单模型与业务流程怎么接

### 纯 JSON 路由与宿主页面路由

`app/main.py` 里 `create_app` 做了这几件事：

1. 构造/接收引擎 `active_engine` 和当前用户函数 `auth`；
2. 调用 `install_error_handlers(app)` 注册统一错误响应，再 `app.include_router(build_router(..., api_prefix=api_prefix))` 挂上标准待办 JSON 接口（默认前缀 `/api`）：
   - `GET {api_prefix}/todos`、`POST {api_prefix}/todos/{task_id}/{action}`
   - `GET {api_prefix}/done`、`GET {api_prefix}/cc`、`POST {api_prefix}/cc/{cc_id}/read`
   - `GET {api_prefix}/evidence/{instance_id}`
   - 开启撤回时另有 `POST {api_prefix}/done/{task_id}/withdraw`
3. 宿主自己在 `app/main.py` 里补业务相关接口：
   - `GET /api/form-model`（发起/任务表单 JSON Schema + 布局，见下）；
   - `PUT /api/form-layout`（保存宿主自定义布局）；
   - `POST /api/claims`（业务单据 + 发起流程：演示金额与事由存业务表，不塞进流程变量）；
   - `GET /api/instance-detail/{instance_id}`（返回 `input`/`form_layout`/`value`、实例摘要 `instance`、令牌轨迹 `tokens` 和未完结待办 `pending`）；
   - `GET /api/my-instances`（按当前登录人过滤「我发起的」）；
   - `GET /` 与 `GET /m`（渲染桌面和手机页面，注入同一个 `BOOT` 配置；前端 JS 只从 `BOOT.routes` 等字段取接口 URL，不写死 `/api/...`，所以改 `api_prefix` 也能用）。

### 表单模型 `/api/form-model?node=` 怎么选表单

模板默认流程编码是 `FLOW_CODE = "expense_claim"`，从 `flows/expense_claim.json` 读流程定义：

- 不带 `node` 参数：取发起表单——先看 `start` 节点 `properties.form` 有没有绑定设计器表单编码；有绑定且表单目录下对应记录带 `compiled` 产物（`input` + `form_layout`），就返回设计器编译产物。没有精确绑定产物时，再按 `flow_code == expense_claim` 找 `updated_at` 最新的一张带 `compiled` 表单兜底；都没有则回退模板内置表单契约（从流程 `input` 加业务字段 `reason`）。
- 带 `?node=<节点code>`：取该节点的任务表单——**只认该节点 `properties.form` 精确绑定**的表单产物，查不到就回退宿主默认表单契约（**不做模糊兜底**）。
- 设计器表单文件从哪找：优先找项目下 **`flows/forms/` 目录**（相当于把设计器的 `definitions_dir` 配成 `./flows`），其次找数据库文件旁的 **`.forms/` 目录**（内存库无库文件路径时不查库旁目录）。
- `/api/instance-detail/{instance_id}` 在模板里默认用 `_detail_form_input()`（含 `reject_reason`「上次驳回理由」字段）和 `form_layout_store`；如果你的宿主希望详情页也直接吃设计器表单产物，可在 `main.py` 的 `instance_detail` 里复用 `_designer_compiled_form(None, active_db)` 的结果并合并业务字段（`examples/todo_center/todo_center.py` 已演示这种消费方式）。

## 4. 可选：启用只读流程图查看（设计器挂载）

`app/main.py` 的 `create_app` **已经内置调用了 `mount_designer`**，但要真正显示「查看流程图」入口，需要把「设计器后端注册函数」和「前端静态产物目录」**两样都给齐**（缺一样就只挂那一部分，详情页不会出现入口链接）：

```python
# 假设你已把 examples/web 拷入项目（或能从 sdist 解包目录 import），并装好了 fastapi
from functools import partial
from examples.web.app import register_designer_routes
from app.main import create_app

app = create_app(
    designer_register=partial(register_designer_routes, definitions_dir="./flows"),
    designer_lib_dir="./procedo-designer-dist-lib",   # 里面是 procedo-designer.es.js + .css
)
```

也可以不改代码，用环境变量指定前端产物目录（后端注册函数仍需在代码里通过 `designer_register=` 传入）：

```bash
PROCEDO_DESIGNER_LIB=/绝对路径/designer/dist-lib uvicorn app.main:app --port 8000
```

- 前端产物获取：用 `procedo assets fetch --dest ./procedo-src` 下载源码包后，里面可能带有预构建的 `designer/dist-lib`（或进入 `procedo-src/designer` 执行 `npm ci && npm run build:lib` 生成）。`mount_designer` 只会从**显式参数 `lib_dir` > 环境变量 `PROCEDO_DESIGNER_LIB`** 找目录；如果传了路径但目录不存在会直接抛 `ValueError` 报错，不会静默跳过。
- 挂载完成后：设计器 API 子应用挂在 `/designer` 下（实际请求 `/designer/api/...`，由 `api_prefix` 参数控制），静态资源挂在 `/designer-lib` 下，只读看图页是 `/designer-view?code=<流程code>`。待办中心详情页发现 `BOOT.designer` 存在时会自动显示「查看流程图 ↗」入口。
- 默认演示 `create_app()` 不传 `designer_register` 和产物目录时，只保证模板本身跑通，**不挂载设计器 API 和静态页**。

## 5. 生成时 `--with` 选项说明

在 `procedo scaffold new ./myapp [--from <sdist根目录>] --with <选项>` 中，`--with` 可重复指定，合法值共 **6 个**：

| `--with` 值 | 实际行为 |
|---|---|
| `todo-center` | 把 `examples/todo_center` 拷到 `reference/todo_center/` 作参考对照（归属 H）。**注意默认 `/` 和 `/m` 已内置完整待办页**，拷这份只是为了对照代码，不需要挂载它 |
| `designer` | **只**在锁文件 `.procedo/scaffold.lock.json` 里记下 designer 版本号并输出获取指引，不会主动联网拉源码；需你自行从 sdist 或 GitHub/Gitee 镜像（`https://gitee.com/teemo/procedo`）获取 `designer/` 源码或构建 `dist-lib` |
| `org-directory` | 把 `examples/org_directory/` 拷到 `reference/org_directory/`（不含 `tests/`） |
| `rest` | 把 `examples/rest/` 拷到 `reference/rest/`（不含 `tests/`） |
| `web` | 把 `examples/web/` 拷到 `reference/web/`（不含 `tests/`）。启用上面第 4 节的只读设计器时，可以把 `reference/web` 作为 `register_designer_routes` 的导入源 |
| `mcp` | 把 `examples/mcp/` 拷到 `reference/mcp/`（不含 `tests/`） |

所有拷进 `reference/` 的内容都标记为宿主（`host`）归属——那是给你随便改的参考副本，不会跟着 `scaffold apply` 被上游强推覆盖。
