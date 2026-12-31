# 13 周边工程与移动审批（交付、复用与定制）

> 本章讲什么：拿到 procedo 后，待办中心、飞书卡片与移动审批 H5、流程图设计器、项目脚手架、
> 宿主契约套件各自**从哪里拿、怎么改、怎么升级**。面向要用周边工程快速搭出审批系统的宿主开发者。
> 设计拍板与完整论证见 `docs/product/surrounding-delivery-design.md`。

## 本章速览：东西在哪、进不进 wheel

一句话原则：**引擎逻辑和无头助手装进包；给人看、给人改的工程资产随源码包（sdist）走。**
因为待办页面、卡片样式、前端画布几乎注定要被你们团队改——装进 `site-packages` 反而改不动。

| 资产 | 在哪 | 进 wheel？ | 随 sdist？ | 获取方式 |
|---|---|---|---|---|
| 流程引擎内核（`procedo.*` 核心） | `procedo/` | 是 | 是 | `pip install procedo`（或 uv） |
| **hostkit** 无头宿主助手 | `procedo.contrib.hostkit` | **是** | 是 | 直接 `from procedo.contrib import hostkit` |
| **conformance** 可执行契约套件 | `procedo.contrib.conformance` | **是**（含 `world/` 测试夹具） | 是 | `pip install "procedo[conformance]"` 后用 CLI / pytest |
| **scaffold / assets** 脚手架与取包命令 | `procedo.contrib.scaffold` | **是**（命令代码） | 是 | 随 `procedo` CLI 自带，无需额外依赖 |
| Web 待办中心参考实现 | `examples/todo_center/` | 否 | **是** | `procedo assets fetch` 或 `scaffold new --with todo-center` |
| 飞书卡片 + 移动 H5 参考实现 | `examples/feishu_card/` | 否 | **是** | `procedo assets fetch` 后整目录拷走 |
| 脚手架项目模板 | `scaffold/templates/python-fastapi/` | 否 | **是** | `procedo scaffold new --from <解包目录>` |
| 设计器前端源码与预构建产物 | `designer/`（含 `dist-lib/`） | 否 | **是** | 拷 `designer/` 源码改造，或直接用 `dist-lib/` 免构建产物 |
| world 夹具仓库镜像 | `conformance/` | 否（包内已有副本） | 是 | 查看对照用，内容与包内逐字节一致 |

`sdist` 已做瘦身：排除 `designer/node_modules`、`designer/dist`、`designer/.vite`、`*.tsbuildinfo`、
`__pycache__` 等构建残留，但**保留 `designer/dist-lib`**（约 668KB 预构建库，让不想装 Node 的宿主直接挂载）。

## 一、取周边资产：`procedo assets fetch`

```bash
# 自动按当前已装的 procedo 版本取 sdist 并解包（只解包、不安装，不触发 PEP 517 构建）
procedo assets fetch --dest ./vendor/procedo-0.4.0

# 指定版本或内网 PyPI 镜像
procedo assets fetch --dest ./vendor/proc-next --version 0.5.0 --index-url https://pypi.example.com/simple
```

- 目标目录必须不存在或为空（防覆盖）；解包后剥掉单层顶层目录（`procedo-0.4.0/`），路径表直接对应 `--dest` 目录。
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
| `card_receipt(outcome, denied=False)` | 卡片/移动端统一回执：`ok` / `already_handled` / `forbidden` / `retry` |
| `http_status_for(exc)` / `problem_body(exc)` | 引擎 `ProcedoError` 家族 → HTTP 状态码与统一错误体 `{"error": {code, message, details}}`（与对外 REST `/v2` 共用 `_http_errors` 映射） |
| `evidence(engine, instance_id)` | 一次性取审计三面：`task_history` / `route_decisions` / `events` |

## 三、可执行契约套件 `conformance`

自定义待办后端/前端、改造参考实现或从模板起步时，用套件验证「我的宿主没把引擎用歪」。oracle 一律查引擎真值（不采信宿主接口自述）。

### 1. 安装与配置

```bash
pip install "procedo[conformance]"   # 或 uv pip install "procedo[conformance]"
```

配置文件 `procedo-conformance.json` 顶层四段：`app` / `engine` / `world` / `waivers`。

- `app`：
  - `base_url`（默认 `http://127.0.0.1:8021`）、`auth`（四型 `query`/`header`/`bearer`/`login`：`{"type":"query","name":"as"}`；`header` 类型缺省 name 自动取 `X-Actor`；`bearer` 用 `tokens` 映射或 `template`；`login` 用 `login_route`/`body`/`token_field`）；
  - `routes`：默认已带 `todos`（`GET /api/todos`）、`act`（`POST /api/todos/{task_id}/{action}`）、`evidence`（`GET /api/evidence/{instance_id}`）三条默认映射，路径不同就改写；`done`（GET）、`withdraw`（POST）、`page`（GET HTML 页）、`card`（POST 卡片回调）按需补配；
  - `fields`：返回 JSON 字段名映射（`items`/`task_id`/`actions`（默认 `available_actions`）/`claimable`/`instance_id`）；
  - `card`：`value_task_id_key`（默认 `task_id`）、`value_action_key`（默认 `action`）、`action`（默认 `complete`）、`id_map`（引擎 user id → IM open_id 映射，默认恒等）、`attach_auth`（默认 false，C13 默认不带宿主登录态模拟真实 IM 回调）。
- `oracle`（也接受别名 `engine`）：`mode` 三型——`db`（`{"mode":"db","db_file":"路径"}`，自开引擎直连宿主同一个 SQLite 文件库查真值，**只用于测试库**，会 deploy `__conformance_*` 测试定义与实例，绝不指生产库）、`python`（配 `factory="pkg.module:function"` 返回已装配的 `ProcessEngine`）、`rest`（走引擎对外 REST `/v2` 面取真值）。
- `world`：`start` 为 `"engine"`（默认，套件直接在引擎发起 `world/` 夹具流程）或 `"host"`（调宿主业务发起接口：`world.host_start` 下 `route` 默认 `POST /api/claims`、`body` 默认 `{"amount":8000,"reason":"conformance"}`、`actor` 默认 `u_zhang`——默认金额 8000 在参考流里进财务复核而非一步到终态，保证 C12 撤回主链可测）。`world.dir` 默认空（用包内自带 world 夹具），也可指自己的 world 目录。
- 顶层 `hidden_actions`：宿主有意隐藏的已知动作列表（校验必须是 `KNOWN_TASK_ACTIONS` 内动作，C3 比对时剔除）。
- 顶层 `allow_withdraw`：默认 `true`（C12 启用）；若宿主明确不开撤回设 `false` 并在 `waivers` 写理由豁免 C12。
- `waivers`：键为判例 ID，值为**非空理由字符串**（空理由在加载配置时直接报错）。判例遇到「未配置可选端点 / 能力不支持」会报 `unavailable`——**默认 `unavailable` 算失败**；只有写进 `waivers` 才转为豁免（`waived` 计数增加，`report.ok=True`，渲染报告明确列出豁免项提醒）。

### 2. 14 条判例（C1–C14）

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
| `card.callback_safety`（C13） | 配了 `routes.card` 时按真实飞书 v2 `schema="2.0"`（`card.action.trigger`）回调：越权点击不办事、本人点击成功且 `acted_by` 正确、迟到点击与并发双击（双线程同时发）幂等不重复落票，且每次回调响应 **< 3 秒** |
| `surface.same_source`（C14） | 配了 `routes.page` 时：SSR 页 HTML 中任务 id 集合 == JSON 待办面；SPA 壳页 HTML 必须引用 `routes.todos` 端点（证明页面与 JSON 同源而非两套数据） |

### 3. 运行入口与自检

```bash
procedo conformance run -c procedo-conformance.json
procedo conformance run -c procedo-conformance.json --format json -o conf-report.json
# CI 方式二（环境变量指定配置，或 cwd 下放 procedo-conformance.json）：
PROCEDO_CONFORMANCE_CONFIG=procedo-conformance.json pytest --pyargs procedo.contrib.conformance

# 自检套件不是「永远绿」的橡皮图章（BadHost 故意注入 9 种坏味道）：
procedo conformance selftest
```

BadHost 自检结果：`no_user_filter`→C1、`trust_body_actor`→C5、`no_403`→C4、`no_reject_reason`→C6、
`hardcoded_actions`→C3、`pool_includes_claimed`→C2、`no_evidence`→C9、`card_no_authz`→C13
**8 个开关精确各打红 1 条**；`everything_500`（所有错误都抛 500）精确打红 `{C8, C12}`。

## 四、脚手架 `procedo scaffold` 与锁文件

### 1. 生成项目 `new`

```bash
procedo scaffold new ./expense-app --from ./vendor/procedo-0.4.0 --with todo-center
# 不带 --from 时，内部自动调 assets fetch 从 PyPI 拉对应版本 sdist
# 需要内网/离线已有解包目录时建议显式传 --from
```

默认模板 `python-fastapi` 包含：报销示例流程 JSON（`amount > 5000` 进财务池，否则直接知会）、
`app/procedo_engine.py` 与 `app/procedo_host.py`（E 引擎接线面）、业务单据模型与表结构（H 宿主面）、
`conformance/` world 副本、`procedo-conformance.json`（默认对 C13 写了显式豁免并注明：挂上
`examples/feishu_card` 后移除豁免即可跑满 14 条）与模板自带测试 `tests/test_conformance.py`。

`--with` 可重复传：
- `todo-center`：把 sdist 的 `examples/todo_center/` 拷进项目 `reference/todo_center/`（首行版本戳原样保留，锁文件也记版本）。
- `designer`：**不拷前端源码**，只在锁文件写 `designer` 段记录来源版本并在终端打印取法（前端目录大、依赖 Node，由你显式决定从哪份源码或 `dist-lib` 接入）。

### 2. 锁文件 `.procedo/scaffold.lock.json`

结构要点（以生成器实际写盘为准）：
- `procedo`：生成时上游 procedo 版本字符串；
- `template`：`{"name": "python-fastapi", "version": "..."}` 模板名与模板版本；
- `source`：`{"kind": "sdist"|"repo", "version": ..., "index": ...}` 模板来源；
- `project`：项目名（模板中 `{{project_name}}` 占位按它替换；做上游对比时也用它重渲上游模板）；
- `files`：相对路径 → `{owner: "engine"|"host", sha256: ...}`；`manifest.json`、锁文件自身及 `exclude_from_lock` 项不进 `files`；
- `reference`（`--with todo-center` 时）：参考实现拷贝位置 `path`、版本 `version` 与 `sha256`；
- `designer`（仅 `--with designer` 时）：`{"source": "sdist", "version": ...}` 来源版本。

`owner: "engine"` 即 **E 文件**（引擎接线面：引擎装配、路由/动作分派壳、conformance 配置等，可以随上游升级快进）；
`owner: "host"` 即 **H 文件**（业务单据、页面文案、样式、业务接口，永远是你的，脚手架绝不自动覆盖）。

### 3. 升级检查与快进 `check` / `apply`

```bash
procedo scaffold check ./expense-app --from ./vendor/procedo-0.5.0 --format text
procedo scaffold apply ./expense-app --from ./vendor/procedo-0.5.0 --dry-run   # 先预览
procedo scaffold apply ./expense-app --from ./vendor/procedo-0.5.0             # 真快进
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

## 五、飞书卡片 + 移动审批 H5 参考实现

位置：`examples/feishu_card/`（7 个 Python 文件 + `README.md`，首行均带版本戳，随 sdist 分发）。

> 安全默认值（2026-12-31 Review 修复）：`create_app()` 默认要求非空 `encrypt_key`（验签 + ±5 分钟时间窗），
> 可选 `verification_token` 校验 `header.token`/`body.token`；默认 `allow_unmapped_passthrough=False`。
> 本地无密钥联调须显式传 `demo_mode=True`（不含无密钥验签保护，严禁暴露到生产/公网）。

| 文件 | 职责 |
|---|---|
| `card_render.py` | 飞书 interactive 卡片 JSON 构造、`verify_lark_signature`（sha256 拼接 hex 与 HMAC-SHA256 hex 双兼容）、`TokenBudget`（30 分钟窗口最多 2 次） |
| `card_security.py` | 回调 v2（`event.*`）/ v1 平铺统一解析（`update_token` 仅取 `event.token`，应用 Verification Token 单列 `app_token`）、签名 + timestamp 时间窗 + `verification_token` 校验、更新后卡片 JSON |
| `card_store.py` | `DeliveryStore`：独立 SQLite（或内存）按 `(task_id, recipient)` 持久发卡去重并保存 `msg_id → sent_at`，不改内核 schema |
| `adapter.py` | `FeishuCardAdapter`：`OutboxConsumer + IdempotentSink` 消费 `task_created` 推卡（按 `(task_id, recipient)` 持久去重、池任务 `pool_recipients` 展开、按钮为 `claim`、直派为 `complete`）；`handle_callback` 完成鉴权、challenge、`open_id` 映射、14 天有效期、轻动作裁决与 `card_receipt`（`claim` 成功文案「已认领，待办理」），频控 key 取 v2 `event.token`（v1 回退 `msg_id`），返回 `defer` 供响应后更新 |
| `h5_pages.py` | 移动待办页与审批详情页（`viewport` 响应式、48px 触控按钮）；按钮与参数输入按 `describe_actions` 的 `requires`/`policy` 渲染（如 `to`/`users`），提交完整参数 |
| `h5_api.py` | H5 JSON 视图逻辑：实例状态按实例 id 精确查（任务行删除时经 `TaskHistory` 反查，查不到返回 `"unknown"` 而非 `"finished"`），动作参数校验透传 `dispatch_task_action` |
| `feishu_card.py` | FastAPI 宿主示例：挂 `/api/cards/callback`（`defer` 与 `adapter.pump()` 都放进 `BackgroundTasks` 在响应发出后执行，落实**先回执、后更新**），并提供完整 JSON 三面、已办/撤回、证据与 `POST /api/claims` |

跑起来与接真租户步骤直接看 `examples/feishu_card/README.md`。这里强调两条经验：

1. **卡片只做轻动作**：`complete` 和 `claim` 直接在卡片办；`reject` 需要理由，卡片点驳回只回「请到 H5 处理」并附 `/task/{task_id}` 链接，不在卡片里硬塞输入框。
2. **3 秒预算余量充足，但仍要「先回执后更新」**：本地 SQLite 单事务 p95 远低于 3 秒；真正会吃爆 3 秒的是同步去调飞书外呼接口或慢推卡泵，所以卡片更新 `defer` 与回调推卡泵 `adapter.pump()` 都必须放到 `BackgroundTasks` 并受 `TokenBudget` 保护。

## 六、流程图可视化（Mermaid / designer）

- **轻量只读图**：`procedo graph flows/x.json` 输出 Mermaid flowchart 文本（圆角起止、菱形分支、条件标签、默认边虚线），适合贴 Markdown/PR，不可回导。
- **交互设计器 `designer/`**：React Flow 前端 + `procedo.contrib.web` 的 `register_designer_routes` 后端 API。
  三种接法：
  1. **拷源码改造**（推荐要改 UI 时）：`cp -r <sdist>/designer ./designer`（不带 `node_modules`，进去 `npm install && npm run dev` 或 `npm run build:lib`）。
  2. **免 Node 直接用预构建库**：sdist 内已带 `designer/dist-lib/`（含 `procedo-designer.es.js` 等 2 个产物），直接拷贝静态文件或用 `mountProcedoDesigner` 挂载。
  3. **脚手架登记**：`scaffold new --with designer` 只把来源写进锁文件并打印取法，后续想升级 designer 再拷新版覆盖你自己的拷贝。

## 七、当前实测边界（诚实清单）

- **已实测**：包内/CLI/pytest `--pyargs` 三入口跑 14 判例（真 uvicorn HTTP 与 TestClient 两形态）；
  BadHost 9 开关自检；本地模拟 HTTP 服务的 `assets fetch` JSON API 与 simple HTML 两路 + mock 测 `pip download` 第三路；
  `scaffold new → 真起 uvicorn → conformance run` 端到端链路（SQLite）；飞书参考应用 14/14 零豁免与卡片全场景单测。
- **未实测（接入前请在你环境验证）**：
  1. **公网 PyPI 真实 `procedo assets fetch`**（沙箱用本地 HTTP 服务模拟同源响应测试；离线/内网环境建议先跑通镜像 `--index-url`）；
  2. **PostgreSQL 下套件引擎与宿主引擎同库并发写**（SQLite 文件库已跑；PG 建议先在测试库跑一轮观察锁冲突率）；
  3. **真实飞书租户公网收发卡片**（沙箱无飞书应用凭证；本地测了卡片 JSON 结构、验签算法与回调裁决链，`sender=None` 时记录本地台账）；
  4. **Node / 跨栈（非 Python 引擎）参考实现**：拍板明确暂不处理（conformance 本身是纯 HTTP 黑盒打宿主 + db 模式 oracle，非 Python 宿主可用 HTTP 形态对接，但官方未提供 Node 模板）。
