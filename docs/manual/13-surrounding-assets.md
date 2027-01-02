# 13 周边工程（交付、复用与定制）

> 本章讲什么：拿到 procedo 后，待办中心、流程图设计器、项目脚手架、
> 宿主契约套件各自**从哪里拿、怎么改、怎么升级**。面向要用周边工程快速搭出审批系统的宿主开发者。
> 设计拍板与完整论证见 `docs/product/surrounding-delivery-design.md`。

## 本章速览：东西在哪、进不进 wheel

一句话原则：**引擎逻辑和无头助手装进包；给人看、给人改的工程资产随源码包（sdist）走。**
因为待办页面、前端画布几乎注定要被你们团队改——装进 `site-packages` 反而改不动。

| 资产 | 在哪 | 进 wheel？ | 随 sdist？ | 获取方式 |
|---|---|---|---|---|
| 流程引擎内核（`procedo.*` 核心） | `procedo/` | 是 | 是 | `pip install procedo`（或 uv） |
| **hostkit** 无头宿主助手 | `procedo.contrib.hostkit` | **是** | 是 | 直接 `from procedo.contrib import hostkit` |
| **conformance** 可执行契约套件 | `procedo.contrib.conformance` | **是**（含 `world/` 测试夹具） | 是 | `pip install "procedo[conformance]"` 后用 CLI / pytest |
| **scaffold / assets** 脚手架与取包命令 | `procedo.contrib.scaffold` | **是**（命令代码） | 是 | 随 `procedo` CLI 自带，无需额外依赖 |
| **预置调用器** `sql_execute` / `http_request`（实现例子） | `procedo.contrib.callers` | 是 | 是 | `from procedo.contrib.callers import sql_execute, http_request`；HTTP 需要 `pip install "procedo[callers]"`（httpx） |
| Web 待办中心参考实现 | `examples/todo_center/` | 否 | **是** | `procedo assets fetch` 或 `scaffold new --with todo-center` |
| 组织目录 DB 参考实现 | `examples/org_directory/` | 否 | **是** | `procedo assets fetch` 或 `scaffold new --with org-directory`（找人只走 `EngineConfig.org` 端口，内核不受影响） |
| REST `/v2` 参考实现 | `examples/rest/` | 否 | **是** | `procedo assets fetch` 或 `scaffold new --with rest`（宿主自装 fastapi/uvicorn） |
| 设计器后端与文件草稿参考实现 | `examples/web/` | 否 | **是** | `procedo assets fetch` 或 `scaffold new --with web`（词汇加载 `procedo.contrib.vocabulary` 留 wheel） |
| MCP stdio 传输壳参考实现 | `examples/mcp/` | 否（21 工具契约核留 wheel） | **是** | `procedo assets fetch` 或 `scaffold new --with mcp`（宿主自装 mcp SDK） |
| 脚手架项目模板 | `scaffold/templates/python-fastapi/` | 否 | **是** | `procedo scaffold new --from <解包目录>` |
| 共享 UI 基座（纯 CSS + 原生 JS） | `scaffold/templates/python-fastapi/static/pui/` | 否 | **是** | 随模板生成（E 归属可快进），或从 sdist 拷四个静态文件 |
| 设计器前端源码与预构建产物 | `designer/`（含 `dist-lib/`） | 否 | **是** | 拷 `designer/` 源码改造，或直接用 `dist-lib/` 免构建产物 |
| world 夹具仓库镜像 | `conformance/` | 否（包内已有副本） | 是 | 查看对照用，内容与包内逐字节一致 |

`sdist` 已做瘦身：排除 `designer/node_modules`、`designer/dist`、`designer/.vite`、`*.tsbuildinfo`、
`__pycache__` 等构建残留，但**保留 `designer/dist-lib`**（预构建库，让不想装 Node 的宿主直接挂载）。
本地 `dist-lib/` 包含：`procedo-designer.es.js`（**免构建主产物**，react 系重写为 `./vendor/*.js` 相对路径）、
`procedo-designer.pkg.es.js`（**本地 npm 包 bundler 入口**，保留裸 `react` 外部引用、不引用 `./vendor/`）、
`procedo-designer.css`（共享样式）、`procedo-designer.es.d.ts`（单一自包含声明，外部仅引用 react 类型）与
`vendor/`（4 个固定入口 JS `react.js` / `jsx-runtime.js` / `react-dom.js` / `react-dom-client.js` 加 hash 共享 chunk，
数量随依赖浮动不写死）；体积同样不写死。挂载时**目录整体拷走**：只读嵌入零 import map；宿主 script 方式写扩展组件时加 import map 把裸名 `react` 映射到 `vendor/react.js`
（同一 URL＝同一 React 实例），一页只允许一个 React 主版本。两条消费路径：免 Node 构建（整体拷 `dist-lib/`）
或本地包 `npm install ./designer`（包名 `procedo-designer`；默认 `exports["."]` 走 `.pkg.es.js` 而非 script 产物，bundler 与宿主共享同一份 React）
（具体 `<script type="module">` 与 `<link>` 引入方式见 `examples/todo_center` 或 `mount_designer` 的 `/designer-view` 页面）。

## 一、取周边资产：`procedo assets fetch`

```bash
# 自动按当前已装的 procedo 版本取 sdist 并解包（只解包、不安装，不触发 PEP 517 构建）
procedo assets fetch --dest ./vendor/procedo-0.6.0

# 指定版本或内网 PyPI 镜像
procedo assets fetch --dest ./vendor/proc-next --version 0.6.0 --index-url https://pypi.example.com/simple
```

- 目标目录必须不存在或为空（防覆盖）；解包后剥掉单层顶层目录（`procedo-0.6.0/`），路径表直接对应 `--dest` 目录。
- **三级取包回退链**（只下载、绝不安装包到环境里）：
  1. PyPI JSON API（`.../pypi/<pkg>/<version>/json`）找 `.tar.gz` 下载；
  2. **PEP 503 simple HTML 页**解析 `<a href>` 直链下载——内网 simple 镜像大多不支持 JSON API 但都有 HTML 页，且 uv 创建的 venv 默认没有 `pip` 模块，这一级不需要 pip；
  3. `pip download --no-deps --no-binary :all:`（优先 `当前解释器 -m pip`，无则找 PATH 的 `pip3`）。
- 解包安全：用 `tarfile.extractall(..., filter="data")` 防路径穿越。
- **精确版本匹配与包内版本核验**：simple 页只匹配完整文件名 `<pkg>-<version>.tar.gz` / `.zip`（含 PEP 625 下划线包名变体），不会把 `0.4.0.post1` / `0.4.0rc1` 当成 `0.4.0`；解包后核对包内 `pyproject.toml` 的 `project.version`（缺失时回退 `PKG-INFO` 的 `Version`）等于请求版本。
- **「下载 → 安全解压 → 版本核验」整体进入各级回退**：任一级出现 `tarfile.ReadError` / `zipfile.BadZipFile` / 版本不符都会清理该级临时归档并尝试下一级（直到 `pip download`），成功结果经同目录 staging 原子就位，全部失败也不留下半成品目录。

**纪律与禁令**：

- **三条纪律**：① 拷进自己项目再改（不在业务代码里 import `examples.*` 或依赖解包路径）；② 保留参考实现文件首行的 `# procedo-reference: <名字>@<版本>` 版本戳；③ 改完跑契约套件（`procedo conformance run`）。
- **一条禁令**：不要试图用 `pip install --no-binary :all: procedo` 拿周边资产。`--no-binary` 只是强制从 sdist 构建 wheel 再安装，**装进 `site-packages` 的依然是纯净 wheel**，`examples/`、`designer/`、`scaffold/` 照样不会进包。

## 二、无头助手 `hostkit`（进包，直接 import）

`hostkit` 是给**你自己的 FastAPI/Flask/其他宿主**调用的纯 Python 无头函数库，不包含任何 HTML 页面：

| 函数 / 常量 | 作用 |
|---|---|
| `todo_list(engine, user)` / `done_list(engine, user)` | 我的待办（含候选池未认领/已认领去重）/ 我的已办（含 `withdrawable` 行级预判） |
| `may_act(task, actor, action)` / `same_person(a, b)` | 越权判定（`claim` 对候选池放行，其余核 assignee / `user:` 前缀互认）与人员等价比较 |
| `describe_actions(available, hidden=())` / `validate_hidden` / `ACTION_SPECS` | 把引擎 `available_actions` 翻成带中文标签、分组、`requires` 入参的按钮规格；`ACTION_SPECS` 与 `KNOWN_TASK_ACTIONS` 有集合守卫（新动作不加标签会红测试） |
| `http_status_for(exc)` / `problem_body(exc)` | 引擎 `ProcedoError` 家族 → HTTP 状态码与统一错误体 `{"error": {code, message, details}}`（与对外 REST `/v2` 共用 `_http_errors` 映射） |
| `evidence(engine, instance_id)` | 一次性取留档四键（`state` + `task_history` + `route_decisions` + `events`）。边界要说清：`task_history` 只有 `node` 编码与 `assignee` id（无中文环节名/姓名）；`route_decisions` 解释条件连线选路（普通节点/纯 `assign` 记录常 `edges=[]`、`selected` 只是连线名），**不记录取人公式为什么算出某人**；`events` 每行精简为仅 `name`+`at`。要解释「为什么派给他」，结合节点找人公式查 `engine.runtime.variables_of` / `variable_history` 以及 `engine.history.events`（`EventInfo` 带完整 `payload`） |

### 宿主待办面的六条契约

自己写待办页（或改造参考实现）时，这六条是「没把引擎用歪」的最小口径；契约套件的 C1–C6
逐条对应（见下一节）：

1. **待办按登录人过滤**：`list_tasks(assignee=当前用户)`；候选池用
   `list_tasks(candidate=当前用户, assignee="")`——`assignee=""` 才是「仍在池内」，
   不传会把别人已认领的任务也列出来。永远服务端过滤，前端不自行筛选。
2. **动作按钮只从 `available_actions` 渲染**——包括空集：任务被软挂起（如等咨询意见交回）
   或实例暂停、挂起时动作表为空，UI 显示「暂无可做动作」，不要自己猜。
3. **候选池任务先 `claim` 再办**。「没认领就办」让引擎的候选守卫答（409，文案指路）；
   「办别人的任务」应用层答 403。
4. **驳回理由必填**，且经 `variables` 回写（如 `reject_reason`）——重报后申请人要能看到。
5. **`actor` 取自你的登录态**，绝不收客户端裸传。
6. **办事的人 ≠ 被指派的人一律 403**——引擎按设计不做这个校验（见 `docs/integration.md`
   「部署前置条件」），你的应用必须拦。

## 三、可执行契约套件 `conformance`

自定义待办后端/前端、改造参考实现或从模板起步时，用套件验证「我的宿主没把引擎用歪」。oracle 一律查引擎真值（不采信宿主接口自述）。

### 1. 安装与配置

```bash
pip install "procedo[conformance]"   # 或 uv pip install "procedo[conformance]"
```

配置文件 `procedo-conformance.json` 顶层四段：`app` / `engine` / `world` / `waivers`。

- `app`：
  - `base_url`（默认 `http://127.0.0.1:8021`）、`auth`（四型 `query`/`header`/`bearer`/`login`：`{"type":"query","name":"as"}`；`header` 类型缺省 name 自动取 `X-Actor`；`bearer` 用 `tokens` 映射或 `template`；`login` 用 `login_route`/`body`/`token_field`）；
  - `routes`：默认已带 `todos`（`GET /api/todos`）、`act`（`POST /api/todos/{task_id}/{action}`）、`evidence`（`GET /api/evidence/{instance_id}`）三条默认映射，路径不同就改写；`done`（GET）、`withdraw`（POST）、`page`（GET HTML 页）按需补配；
  - `fields`：返回 JSON 字段名映射（`items`/`task_id`/`actions`（默认 `available_actions`）/`claimable`/`instance_id`）。
- `oracle`（也接受别名 `engine`）：`mode` 三型——`db`（`{"mode":"db","db_file":"路径"}`，自开引擎直连宿主同一个 SQLite 文件库查真值，**只用于测试库**，会 deploy `__conformance_*` 测试定义与实例，绝不指生产库）、`python`（配 `factory="pkg.module:function"` 返回已装配的 `ProcessEngine`）、`rest`（走引擎对外 REST `/v2` 面取真值）。
- `world`：`start` 为 `"engine"`（默认，套件直接在引擎发起 `world/` 夹具流程）或 `"host"`（调宿主业务发起接口：`world.host_start` 下 `route` 默认 `POST /api/claims`、`body` 默认 `{"amount":8000,"reason":"conformance"}`、`actor` 默认 `u_zhang`——默认金额 8000 在参考流里进财务复核而非一步到终态，保证 C12 撤回主链可测）。`world.dir` 默认空（用包内自带 world 夹具），也可指自己的 world 目录。
- 顶层 `hidden_actions`：宿主有意隐藏的已知动作列表（校验必须是 `KNOWN_TASK_ACTIONS` 内动作，C3 比对时剔除）。
- 顶层 `allow_withdraw`：默认 `true`（C12 启用）；若宿主明确不开撤回设 `false` 并在 `waivers` 写理由豁免 C12。
- `waivers`：键为判例 ID，值为**非空理由字符串**（空理由在加载配置时直接报错）。判例遇到「未配置可选端点 / 能力不支持」会报 `unavailable`——**默认 `unavailable` 算失败**；只有写进 `waivers` 才转为豁免（`waived` 计数增加，`report.ok=True`，渲染报告明确列出豁免项提醒）。

### 2. 13 条判例（C1–C12、C14）

| 判例 ID | 检查什么 |
|---|---|
| `todo.filter_by_user`（C1） | 待办列表 ⊆ 引擎该用户可见集（指派人 + 候选池），且已指派任务不漏 |
| `todo.pool_only_unclaimed`（C2） | 池任务被他人认领后从我的候选消失；本人认领后只出现一条 |
| `actions.from_engine`（C3） | 返回动作集合 == 引擎 `available_actions` 减去 `hidden_actions` |
| `authz.not_assignee_403`（C4） | 非办理人操作返回 403，且引擎任务状态未变 |
| `actor.not_forgeable`（C5） | 合法办理人在 body 里塞别人的 `actor`，引擎落账的 `acted_by` 仍是会话身份（防伪造） |
| `reject.reason_required`（C6） | 空理由驳回 4xx 且引擎不变；有理由驳回成功且落 comment / 变量 |
| `idempotent.late_duplicate`（C7） | 重复提交/办结后再提交 → 4xx（非 5xx），引擎只有一条已办行 |
| `errors.typed_mapping`（C8） | 未知动作 4xx、不存在任务 404、引擎领域错误不落 500 |
| `evidence.three_faces`（C9） | 证据面三列表存在且条数严格等于引擎（`events` 多报少报都判失败；已办另核首条 outcome） |
| `frozen.empty_actions`（C10） | 暂停/挂起冻结态实例的待办动作为空且不返回 500 |
| `simulated.isolated`（C11） | 模拟实例产生的任务不混入正式待办列表 |
| `withdraw.own_only_and_one_vote`（C12） | 撤回他人票/撤 reject/冻结态/终态撤回 → 4xx（409）；一票一撤；追加 `withdrawn` 行不改原 `agree` 行；源节点必须按原 activity 与本人重建、下游按重跑语义处理；各子项前置失败或未推进到 `completed` 均判 FAIL，不静默跳过 |
| `surface.same_source`（C14） | 配了 `routes.page` 时：SSR 页 HTML 中任务 id 集合 == JSON 待办面；SPA 壳页 HTML 必须引用 `routes.todos` 端点（证明页面与 JSON 同源而非两套数据） |

### 3. 运行入口与自检

```bash
procedo conformance run -c procedo-conformance.json
procedo conformance run -c procedo-conformance.json --format json -o conf-report.json
# CI 方式二（环境变量指定配置，或 cwd 下放 procedo-conformance.json）：
PROCEDO_CONFORMANCE_CONFIG=procedo-conformance.json pytest --pyargs procedo.contrib.conformance

# 自检套件不是「永远绿」的橡皮图章（BadHost 故意注入 8 种坏味道）：
procedo conformance selftest
```

BadHost 自检结果：`no_user_filter`→C1、`trust_body_actor`→C5、`no_403`→C4、`no_reject_reason`→C6、
`hardcoded_actions`→C3、`pool_includes_claimed`→C2、`no_evidence`→C9
**7 个开关精确各打红 1 条**；`everything_500`（所有错误都抛 500）精确打红 `{C8, C12}`。

## 四、脚手架 `procedo scaffold` 与锁文件

### 1. 生成项目 `new`

```bash
procedo scaffold new ./expense-app --from ./vendor/procedo-0.6.0 --with todo-center
# 不带 --from 时，内部自动调 assets fetch 从 PyPI 拉对应版本 sdist
# 需要内网/离线已有解包目录时建议显式传 --from
```

默认模板 `python-fastapi` 包含：报销示例流程 JSON（`amount > 5000` 进财务池，否则直接知会）、
`app/procedo_engine.py` 与 `app/procedo_host.py`（E 引擎接线面；后者是支持 `api_prefix` 的可挂载纯 JSON 待办路由，
不写 `app.state` 或全局异常表）、`app/main.py`（H 登录/发起/表单/详情/HTML 壳组装）、`static/todo-center/`
（H 页面壳 `index.html`/`app.js`/`todo-center.css`）与 `static/pui/`（E 共享 UI 基座）、
`conformance/` world 副本、`procedo-conformance.json` 与模板自带测试 `tests/test_conformance.py`。
默认起服务后访问 `/` 就是完整待办中心，无需再 `--with todo-center`：四个视图（我的待办 / 我的已办 /
我发起的 / 抄送我的）+ 流程证据检索；详情含横向流程进度（按令牌轨迹）、只读单据（`PUIForm`）、
路由审计表（时刻 / 来源节点 / 条件公式 / 求值 / 选中线）、会签票数进度与审批记录时间线；
按钮严格按服务端 `available_actions` 渲染，传阅件独立于待办、已读显式标记（`GET {api_prefix}/cc`、
`POST {api_prefix}/cc/{cc_id}/read`；H 另提供 `GET /api/my-instances` 与详情里的 `instance`/`tokens`/`pending`）。
移动端访问 `/m`：底部四 Tab（待办 / 已办 / 我发起 / 我的）+ 全屏详情页与底部 Sheet，控件按 44px 触摸标准放大；
与桌面端共用同一 `BOOT` 与 JSON 端点（`static/todo-center/mobile.{html,css,js}`，H 归属可自由改）。

`--with` 可重复或逗号分隔（六项可选，拷入目录均不含其 `tests/`）：
- `todo-center`：额外把 sdist 的 `examples/todo_center/` 独立参考实现拷进项目 `reference/todo_center/`（H 归属，
  含首行版本戳的 `todo_center.py`、同字节 E 模块 `procedo_host.py` 与 `static/`；锁文件记版本。供对照或单独拷改，不要再挂进主应用根路由）。
- `org-directory`：拷 `examples/org_directory/` → `reference/org_directory/`（DB 版组织目录参考实现，6 张独立 org 表）。
- `rest`：拷 `examples/rest/` → `reference/rest/`（REST `/v2` 参考实现；运行需自装 `fastapi`/`uvicorn`，内置轮询另装 `procedo[jobs]`）。
- `web`：拷 `examples/web/` → `reference/web/`（设计器后端与文件草稿参考实现；运行需自装 `fastapi`/`uvicorn`）。
- `mcp`：拷 `examples/mcp/` → `reference/mcp/`（MCP stdio 壳；运行需自装 `mcp>=1.10.1,<2`）。
- `designer`：**不拷前端源码**，只在锁文件写 `designer` 段记录来源版本并在终端打印取法（前端目录大、依赖 Node，由你显式决定从哪份源码或 `dist-lib` 接入）。

### 2. 锁文件 `.procedo/scaffold.lock.json`

结构要点（以生成器实际写盘为准）：
- `procedo`：生成时上游 procedo 版本字符串；
- `template`：`{"name": "python-fastapi", "version": "..."}` 模板名与模板版本；
- `source`：`{"kind": "sdist"|"repo", "version": ..., "index": ...}` 模板来源；
- `project`：项目名（模板中 `{{project_name}}` 占位按它替换；做上游对比时也用它重渲上游模板）；
- `files`：相对路径 → `{owner: "engine"|"host", sha256: ...}`；`manifest.json`、锁文件自身及 `exclude_from_lock` 项不进 `files`；
- `reference`（`--with todo-center` 时）：`{"name": "todo_center", "version": ..., "sha256": ..., "path": "reference/todo_center"}`；
- `references`（`--with org-directory` / `rest` / `web` / `mcp` 时）：数组，每项同为 `{name, version, sha256, path}`，可与 `reference` 同时存在；
- `designer`（仅 `--with designer` 时）：`{"source": "sdist", "version": ...}` 来源版本。

`owner: "engine"` 即 **E 文件**（引擎接线面：引擎装配、路由/动作分派壳、conformance 配置等，可以随上游升级快进）；
`owner: "host"` 即 **H 文件**（业务单据、页面文案、样式、业务接口，永远是你的，脚手架绝不自动覆盖）。

### 3. 升级检查与快进 `check` / `apply`

```bash
procedo scaffold check ./expense-app --from ./vendor/procedo-0.6.0 --format text
procedo scaffold apply ./expense-app --from ./vendor/procedo-0.6.0 --dry-run   # 先预览
procedo scaffold apply ./expense-app --from ./vendor/procedo-0.6.0             # 真快进
```

- `check` 以「锁文件 ∪ 上游文件清单」为并集：四态 `unchanged`（本地与锁一致且上游未变）/
  `upstream_changed`（上游变了本地没动）/ `local_modified`（本地改了上游没变）/ `conflict`
  （两边都改了，或本地已改但上游已删除）之外，另报两个上游增删态：`upstream_added`（上游有、
  锁里没有；若本地已存在同名同内容则归 `unchanged` 待补入锁）与 `upstream_removed`（锁里有、
  上游清单已知无此文件，且本地未改）。不传 `--from` 为离线模式：只查本地相对锁的改动，
  一律标 `upstream_unknown=True`，绝不误报上游新增/删除（上游源缺 `examples/` 时 `reference/`
  子树也按上游清单未知处理，不误判删除）。`reference/` 树的增删对拍只对已引入 todo_center
  的项目开放（锁内有 `reference/` 项）；未引入的项目不扫上游参考实现——上游无论怎么改
  `examples/todo_center` 都不影响这类项目的检查结果与模板版本推进。
- `apply` 护栏（写死在代码里）：
  1. **只快进 `owner == "engine"` 且状态为 `upstream_changed` / `upstream_added` /
     `upstream_removed` 的 E 文件**（分别对应写新内容、新建并入锁、删文件并出锁）；
     `local_modified`、`conflict` 与**全部 H 文件（含 H 的上游新增/删除）**只报告并给 diff，绝不写盘增删改；
  2. 真跑要求目录是 git 仓库且**工作区干净**（防与未提交修改混在一起；`--dry-run` 不查工作区干净）；
  3. **锁内 `template.version` 仅在 `unhandled_conflicts` 为空时推进**：有未解决冲突或未处理的 H 增删改时，
     仍写回已快进文件的哈希与增删记录，但模板版本号保持原值不虚报（CLI 会明确提示）；
  4. 执行结束提示跑 `procedo conformance run` 回归。
- 锁内版本字段来源：`procedo` 记当前引擎包版本，`source.version` 读源 `pyproject.toml` 的
  `[project].version`（缺源文件时回退引擎包版本），`designer.version` 读源 `designer/package.json`
  的 `version`（源缺该文件时如实记 `unknown` 并在提示中说明，不拿引擎版本冒充）。

## 五、流程图可视化（Mermaid / designer）

- **轻量只读图**：`procedo graph flows/x.json` 输出 Mermaid flowchart 文本（圆角起止、菱形分支、条件标签、默认边虚线），适合贴 Markdown/PR，不可回导。
- **交互设计器 `designer/`**：React Flow + Ant Design，当前有 **模型设计 | 流程设计 | 表单设计** 三种模式：
  - **模型设计是字段源头**：在模型里定义一次字段（编码/名称/类型/默认值/必填开关/字段规则），表单属于某个模型、流程挂在某个模型上（归属存在模型记录的 `flows` 数组里）。字段流向表单只有「模型 → 表单」一条；**流程定义 JSON 自洽**——流程变量在流程自己的 `variables` 里声明与编辑，挂模型只记归属，把模型字段带进流程变量要走流程设置里「从模型导入字段」的显式动作（映射规则为数值→`number`、逻辑→`boolean`、附件/子表/复选框/下拉多选→`list`、其余→`string`，系统字段不进流程变量，同名变量保留 `sample`；打开流程不再自动对账，framework 化拍板 2027-01-02）；早期中间态里的「同步回流程」按钮及 `SyncFlowButton` / `flowSync.ts` **均已删除**。
  - **表单绑定与运行时产物**：流程节点属性面板用 `FormBindingCard` 绑定表单（写进定义 `properties.form`，内核不新增表单字段类型，零改动）；表单保存/发布时用 `compileForm` 编译出运行时产物 `compiled`（`input` JSON Schema + `form_layout` v1），改模型字段的必填或默认值会在前端触发 `recompileModelForms` **级联重算该模型下所有表单并经后端表单接口落盘**。
  - **三种典型接入形态（framework 化定位）**：
    - **只读看图**：`mountProcedoDesigner(el, { apiBase, mode: 'readonly', definitionCode })`，或在实例详情配 `nodeDecorations`（用实例钉住的版本/`definition_snapshot` 取图纸，映射器参考 `examples/web/token_decorations.py`）。
    - **定义管理样例**：`<DefinitionManagerShell />` / `mountDefinitionManager`（左侧清单区分数据库草稿 `/api/definitions` 与目录文件 `/api/files`；版本历史、线上 diff、版本判定、隔离模拟与发布确认复用同一 `FlowEditorCore`）。**默认 `mode='readonly'` 安全只读兜底**，开编辑传 `mode='edit'` 或逐项 `capabilities`（平铺技术开关，无角色预设）。编辑器内发布确认直接 `adapter.publish(当前内存 spec)`（HTTP body `{spec}` 直发，不强制先落 `.drafts`）；文件来源（`source==='file'`）不提供「发布」按钮，进生产走 CI/CD `procedo deploy`。
    - **Agent 对话协同**：`<AgentCollabPanel />` / `mountAgentCollabPanel`（TS 纯函数 `createAgentSession` 等）或 Python 宿主侧 `examples/web/agent_session.py`（`AgentDraftSession` / `deploy_confirmed`）。权威 `spec + seq` 在宿主会话；Agent 交完整候选 JSON（带 `base_seq`），采用前 `diffSpecs` 展示差异；生成期间画布手改推进 `seq` 会使候选变 `stale` 并拒绝盲盖，只有人显式确认 `force=True` 才覆盖；发布只发当前权威稿且需显式确认与 `published_by` 归因。
  - **鉴权必须放后端且挂对位置**：`readonly` / 默认只读只是 UI 开关。管理员写面用带 `dependencies=[Depends(require_admin)]` 的子 `FastAPI` 实例调 `register_designer_routes(sub, engine, ...)` 再 `app.mount('/designer', sub)`——**挂在父应用再 mount 不会保护子应用路由**。可运行免构建示例页（`create_app` 指定 `designer_lib_dir` / `PROCEDO_DESIGNER_LIB` 时）：`/designer-demo`（只读）、`/designer-manager`（管理样例）、`/designer-agent`（对话协同）。
  - **左侧面板开放的控件**：内置白名单 `BASIC_PALETTE_TYPES` 只放 19 种（13 种基础控件 + 6 种布局控件，见 `designer/src/form/spec/index.ts`）；`PalettePanel` 另从插件注册表合并显示 `demoPlugins` 里 **4 个示例插件**（星级评分、金额输入、标签选择、分组说明——不在白名单里但会显示；示例分组说明不绑字段）。早期导出资产里 46 种控件中还有一批只有占位壳、运行时没实现，面板已不再提供（老表单里已有的照常加载渲染）。

  后端 API 在 `examples/web/` 的 `register_designer_routes` / `create_designer_app`（`examples/web/app.py`）。不带 `definitions_dir` 的裸 `create_app(db_file=':memory:')` 注册 **23 个 `/api` 路径（28 个 HTTP 操作）**，覆盖：`/api/forms`（含 `/{code}` 与 `/{code}/runtime`——表单 CRUD 5 个操作 + 运行时产物接口 1 个操作，无 `compiled` 时 404 提示先保存）、`/api/models`（模型 CRUD 5 个操作）、`/api/definitions`（草稿 CRUD、发布 `publish`（带 body `spec` 直发当前内存内容不落 `.drafts`、不带 body 走草稿通道，均 `?published_by=` 归因）、版本 `versions`、对比 `diff`、判定 `verdict`、试跑 `simulate` 与剧本 `scenarios/run`（**默认走独立模拟会话引擎**，`simulated` 行不落宿主库；`simulation_engine=engine` 显式恢复直连））、`/api/validate`、`/api/dry-run`、`/api/formula/preview`、`/api/node-kinds`、`/api/catalog`、`/api/handlers`、`/api/directory/summary`、`/api/runtime`、`/api/health`。传 `definitions_dir` 时额外开磁盘模板文件路由（`/api/files`、`/api/files/{file_name}` 与 `/api/definitions/{code}/scenario`，合计 **26 个路径 / 34 个操作**）。草稿是**文件**（`DraftStore` 落 `<草稿目录>/<code>.json`），不是数据库表；详见 `designer/README.md` 与 `examples/web/README.md`。
  推荐把设计器 API 挂成**独立子应用**（`app.mount('/designer', create_designer_app(engine))`）：路由 / state / 错误处理器都隔离在
  `/designer` 子树内，不覆盖宿主自己的错误映射；前端 `mountProcedoDesigner` 的 `apiBase` 传 `/api` **之前**的前缀
  （同域根路径 `''`，挂在 `/designer` 就传 `'/designer'`；误传带 `/api` 结尾的前缀会拼出重复的 `/api/api/...` 并在控制台告警）。脚手架模板的 `app/procedo_designer.py` 提供 `mount_designer`
  把子应用、`designer/dist-lib` 产物与只读页面 `/designer-view?code=<定义>` 一次挂好——**只有后端注册函数与产物目录都到位**才下发 `BOOT.designer`，详情页才出现「查看流程图 ↗」；产物目录用
  `PROCEDO_DESIGNER_LIB` 显式指定（不再按文件位置猜仓库路径，显式给了不存在的目录会直接报错）；参考实现 `examples/todo_center` 的实例详情页带「查看流程图」入口（todo_center 的 `/api/form-model` 与实例详情接口都已消费设计器 `compiled` 表单产物；脚手架模板 `app/main.py` 只有 `/api/form-model` 接了 `compiled`，实例详情接口仍用宿主默认表单字段）。
  三种接法：
  1. **拷源码改造**（推荐要改 UI 时）：`cp -r <sdist>/designer ./designer`（不带 `node_modules`，进去 `npm ci` 后 `npm run dev` 或 `npm run build:lib`）。
  2. **免 Node 直接用预构建库**：sdist 内已带 `designer/dist-lib/`（含 `procedo-designer.es.js`、`procedo-designer.css`、bundler 入口 `procedo-designer.pkg.es.js`、声明 `.es.d.ts` 和 `vendor/` 目录），直接整体拷贝静态目录或用 `mountProcedoDesigner` 挂载（script 标签只引 `.es.js` 并保留 `vendor/` 相对结构；bundler/React 工程走 `npm install ./designer` 默认入口）。
  3. **脚手架登记**：`scaffold new --with designer` 只把来源写进锁文件并打印取法，后续想升级 designer 再拷新版覆盖你自己的拷贝。

## 六、共享 UI 基座（`static/pui`，E 归属）

- **定位**：飞书 aPaaS / Semi 风的纯 CSS Token + `.pui-*` 组件层 + 原生 `form.js` 表单渲染器（`input` + `form_layout` 双层模型），
  零构建、不依赖 React/Vue，完整规格见 `docs/product/ui-system-design.md`。
- **取法**：`scaffold new` 生成的 `python-fastapi` 项目自带 `static/pui/`（`tokens.css`、`components.css`、`flow.css`、`form.js`），
  模板已挂载到 `/static/pui/` 并提供 `GET /api/form-model` 合并下发示例；不走 scaffold 时可从解包 sdist 的
  `scaffold/templates/python-fastapi/static/pui/` 直接拷出四个静态文件。
- **升级与定制**：`static/pui` 在 `manifest.json` 标为 `engine`（E），引擎升级后跑 `procedo scaffold apply` 可自动快进；
  宿主换色/调圆角请写在自己的 H 样式文件里覆写 `--pui-brand` 等变量，不要直接改 E 文件（改了会被判「本地已改」或冲突）。
- **存量项目**：已生成项目的 `app/main.py` 属 H，`apply` 不自动改盘，按 `ui-system-design.md` §7.2 手工补 `StaticFiles` 挂载即可。

## 七、当前实测边界（诚实清单）

- **已实测**：包内/CLI/pytest `--pyargs` 三入口跑 13 判例（真 uvicorn HTTP 与 TestClient 两形态）；
  BadHost 8 开关自检；本地模拟 HTTP 服务的 `assets fetch` JSON API 与 simple HTML 两路 + mock 测 `pip download` 第三路；
  `scaffold new → 真起 uvicorn → conformance run` 端到端链路（SQLite）。
  **公网 PyPI 真实安装与 `assets fetch`**：0.5.0 与 0.6.0 发布时都已在干净虚拟环境从官方 PyPI 实装对应版本、在线 `procedo assets fetch` 自动拉对应 sdist 并跑通流程验证通过（发版验收记录见 `CHANGELOG.md` 与版本发布 run）。
- **仍需在各自环境自测的边界（未逐条覆盖所有外部环境）**：
  1. **内网 / 第三方镜像与受限网络**：`--index-url` 指向内网 simple 页时，服务器是否完整提供 JSON API / HTML 链接格式、是否需要额外认证，请先在你的网络里跑一次 `assets fetch`；
  2. **PostgreSQL 高并发同库写**：PostgreSQL 下契约套件的引擎与宿主引擎同库并发写（SQLite 文件库已跑；PG 建议先在测试库跑一轮观察锁冲突率）；
  3. **Node / 跨栈（非 Python 引擎）参考实现**：拍板明确暂不处理（conformance 本身是纯 HTTP 黑盒打宿主 + db 模式 oracle，非 Python 宿主可用 HTTP 形态对接，但官方未提供 Node 模板）。
