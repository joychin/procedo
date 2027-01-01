# todo_center 可挂载化与 designer 后续集成设计（2027-01-01 拍板 A）

> 状态：**已拍板（选项 A），首批 `todo_center` 可挂载化已落地**；`designer` 子应用挂载为下一批。
> 范围归属：《本期建设边界》增补十五；周边交付总原则仍见 `surrounding-delivery-design.md`，
> 不改「周边不进 wheel、随 sdist 分发、参考实现归宿主拷改」的既定拍板，`API_VERSION` 不变。

## 1. 背景与目标

现状两处断层：

1. `examples/todo_center/todo_center.py` 是 988 行单文件演示：富页面 HTML/JS 内嵌在 Python 字符串里，
   `create_app` 自建 `ProcessEngine`，单据表在内存 dict；同时脚手架模板 `app/procedo_host.py`
   另写了一套简化版待办路由与 `<pre>` 页面。两套 E 端点逻辑各自漂移。
2. 模板 `main.py` 的 `/api/form-model` 只下发流程 `input`（仅 `amount`），但 `POST /api/claims`
   又强制要求 `reason` 非空——按默认表单下发结果提交会被 422 拒绝（conformance 显式传了 `reason`
   所以掩盖了这条 UI 路径）。
3. `designer` 的后端路由包 `register_designer_routes(app, ...)` 已模块化，但硬编码 `/api/...`、
   直接改写宿主 `app` 的 `ProcedoError` 异常处理器与 `app.state.engine`。实测把它直接挂进宿主
   FastAPI 后，宿主的 `409 {"error": ...}` 错误映射被覆盖、外层 `app.state.engine` 被替换。
   另外 `apiBase` 约定存在文档误写：`api.ts` 各 URL 自带 `/api` 前缀，因此 `apiBase` 应传 `/api`
   **之前**的前缀（如 `''` 或 `'/designer'`），而 `embed.tsx` 注释与 SKILL 曾示例 `apiBase: '/api'`。

目标：先交付「可挂载、可拷改、单一 E 路由源」的待办中心；下一批再让 `designer` 以隔离子应用
挂进同一宿主。

## 2. 边界与总体结构

三句话定边界：

- **E 路由可移植**：`app/procedo_host.py` 不 import 任何 `app.*` 或示例业务模块，只依赖 FastAPI 与
  `procedo.api` / `procedo.contrib.hostkit`，可整文件字节同步到参考实现目录而不改 import。
- **H 业务归宿主**：登录解析、业务单据表、业务校验、`input`/`form_layout` 的宿主侧拼装与持久化、
  实例详情业务字段合并、HTML 壳渲染与静态目录挂载全在 H（模板 `app/main.py` / 示例 `todo_center.py`）。
- **一个宿主引擎同源**：嵌进同一宿主时共享一个 `ProcessEngine` 实例（同一运行库）；E `build_router`
  只返回 `APIRouter`，不写 `app.state`、不注册全局异常处理器、不挂 `/`、不挂载 StaticFiles，
  因此宿主可自由决定顶层组合方式与 URL 前缀。

```text
宿主 FastAPI（H 组合根：main.py / todo_center.py）
├── 创建/注入一个 ProcessEngine（本批参考实现各自建库；宿主集成时传同一个）
├── current_user(request) 注入（演示默认 ?as= / X-Actor）
├── install_error_handlers(app)  ← E 错误映射，宿主显式调一次
├── H 路由：POST /api/claims、GET /api/form-model、PUT /api/form-layout、
│           GET /api/instance-detail/{id}、GET /（HTML 壳）
├── app.include_router(build_router(engine, auth, api_prefix="/api"))  ← E 纯 JSON 路由
│     └── {api_prefix}/todos、{api_prefix}/done、{api_prefix}/evidence/{id}、撤回（可开关）
└── app.mount("/static", StaticFiles(...))  ← H 显式挂载静态资源
```

## 3. 文件与 E/H 归属

### E 归属（`manifest.json` 标 `engine`，`scaffold apply` 可快进）

- `app/procedo_host.py`（模板权威源；`examples/todo_center/procedo_host.py` 为逐字节同步副本）：
  - `install_error_handlers(app)`
  - `build_router(engine, current_user, *, allow_withdraw=True, api_prefix="/api") -> APIRouter`
  - 默认路径与现行 `/api/todos`、`/api/todos/{id}/{action}`、`/api/done`、
    `/api/done/{id}/withdraw`、`/api/evidence/{id}` 完全一致，故 `procedo-conformance.json` 无需改路径。

### H 归属（宿主可改，`apply` 绝不自动覆盖）

- `app/main.py`（示例对应 `todo_center.py`）：业务与页面组装；`GET /`（桌面）与 `GET /m`（移动端）
  共用同一个 BOOT 与同一套 JSON 端点。
- `static/todo-center/`（在 `manifest.json` 显式标 `"host"`）：
  - `index.html`（仅 `__STATIC_PREFIX__` 与 `__BOOT_JSON__` 两个占位符；内联
    `window.TODO_CENTER_BOOT = __BOOT_JSON__` 使 HTML 本身含 `/api/todos` 路由引用，满足 C14）
  - `app.js`（从 Python 字符串外置的原生 JS，全部请求 URL 从 `BOOT.routes` 取，不写死 `/api`）
  - `todo-center.css`
  - `mobile.html` / `mobile.js` / `mobile.css`（移动端页面壳：底部四 Tab、全屏详情、底部 Sheet；
    同样只认 `BOOT.routes`，数据与桌面端同源）
  - 模板为副本源，`examples/todo_center/static/todo-center/` 持逐字节副本，测试守卫一致性。

为什么 `static/todo-center/` 标 H 而不是 E：页面壳与交互文案是宿主最常改的部分；若标 E，
`scaffold apply` 会覆盖宿主已改页面或产生冲突。E 侧改路由契约时由契约测试与 conformance 兜底。

### `--with todo-center` 的后续定位

默认脚手架模板本身现在就已内置完整待办中心页面与 E 路由。为兼容既有命令与锁文件格式，
`--with todo-center` 保留，行为仍是把独立可跑的参考实现拷到 `reference/todo_center/`（H 归属，
含 `todo_center.py`、同字节 `procedo_host.py`、`static/` 与首行版本戳），终端提示说明默认模板已内置、
reference 副本主要供对照或单独拷改参考。

## 4. `form-model` 断层修复（不改引擎 `input` 语义）

报销的 `reason` 是业务单据字段，按「变量只放判断字段」纪律不塞入引擎流程变量，也不强塞进
`flows/expense_claim.json` 的 `input.required`（`start` 边界会对合并变量全集跑 JSON Schema 校验）。
修法在 H 层：模板 `main.py` 的表单模型用宿主 `_claim_form_input()`——在流程 `input` 基础上补
`reason`（type string，标题「报销事由」）并把它加入表单 `required`；`/api/claims` 仍把 `amount`
写引擎变量、`reason` 写宿主业务表。默认 `form_layout` 仍为 `None`（未配置时前端 `PUIForm` 自动布局），
保持既有 `PUT /api/form-layout` 与 `test_pui_base` 契约不变。

## 5. 下一批 `designer` 子应用挂载方案（本批不动代码）

- 宿主新建独立子 FastAPI 实例 `designer_app`，调用现有 `register_designer_routes(designer_app, engine, ...)`，
  再 `app.mount("/designer", designer_app)`。子应用的路由、`app.state`、`ProcedoError` 处理器都在子树内，
  不污染外层宿主（已用 TestClient 实测验证：子应用 404 `{"detail":...}` 与宿主 409 `{"error":...}` 各自保留，
  外层 `app.state.engine` 不变）。
- 前端配置 `mountProcedoDesigner(el, { apiBase: '/designer', mode: 'readonly', definitionCode })`：
  配合 `api.ts` 自带的 `/api/...` 路径，实际请求正好是 `/designer/api/...`。
- `dist-lib` 静态目录由宿主组合根显式挂载（修正现在靠 `__file__.parents[2]` 猜 sdist 根目录的做法）。
- 修正 `embed.tsx` 注释与 SKILL 的 `apiBase` 误写示例，并把跨页跳转接成「todo_center 详情 → 只读设计器」
  的 URL 链接，不互相嵌 React 组件或共享前端 store。

## 6. 验收口径

- `todo_center` 既有六条契约、候选池、咨询软挂起、撤回、统一错误体测试全绿。
- 新增守卫：模板与示例 E 模块、静态壳三件套逐字节一致；`static/todo-center` 归属 H；
  `build_router` 支持自定义 `api_prefix` 且不写宿主 `app.state` / 异常表 / 根路由；
  与挂载在 `/designer` 的设计器子应用共存于同一 FastAPI 时错误映射和 state 互不污染；
  脚手架生成项目的页面表单可真正发起报销（带 `amount` + `reason`）并跑通 E/H 路由；
  `manifest.json` 模板版本推进，模板 E 改动可被 `scaffold apply` 快进。
