# procedo Designer（可嵌入流程编辑器核心 + 样例壳 / 独立参考外壳）

designer 定位是**引擎 + 框架下的可嵌入流程编辑器框架**（可拷改、可经本地 npm 包引入、可 script 标签免构建挂载）：
核心组件 `<FlowEditor />` / `mountProcedoDesigner` 承载流程编辑（节点/连线/条件/属性面板/扩展点/模拟与发布确认），宿主可注入自己的 `adapter`、`capabilities`（平铺技术开关，不做角色预设）、`extensions`、`fieldOverrides` 与 `nodeDecorations`；独立 dev 启动页只是这套核心上的参考外壳。

> **独立外壳当前可见模式（2027-01-02）**：**模型设计 ｜ 流程设计**。表单设计器方案还没定，先隐藏整个表单设计模式
> （入口与面板都不显示），代码保留不删。开关是 `src/config.ts` 里的 `FORM_DESIGN_ENABLED = false`，改回 `true` 即恢复三种模式全部入口。
> 隐藏范围：顶部「表单设计」页签、表单模式面板、模型页里的关联表单区与表单计数、流程节点的任务表单绑定卡（`nodePanel` 槽）。
> 后端 `/api/forms` 接口与 `src/form/` 子树原样保留。本文件下面关于表单设计的章节保留作实现说明。
> 宿主嵌入 `<FlowEditor />` 时只使用流程编辑器核心，不绑模型页/表单页/会话。

- **模型设计**：先定义「业务对象有哪些字段」（比如请假单的 `days` 数值、`reason` 文本），字段编码、名称、类型、默认值、必填规则都记在模型里，外加 4 个不可删的系统字段（`isSystem`）。流程和表单都挂在这个模型上。
- **流程设计**（React Flow 画布）：画流程节点和连线、配条件公式、配表单绑定、看校验结果、做路由预演 / 整图模拟 / 场景回归。它定位是「让人和 AI 都能看懂并检查流程、能改图也能改 JSON 的地方」。
- **表单设计**（当前隐藏）：拖控件画表单（基础输入控件、布局容器、字段规则、条件显隐/必填、预览、自定义 CSS、发布版本管理），并把表单**编译成引擎前端能直接渲染的运行时产物**（`input` JSON Schema + `form_layout`）。

**流程定义 JSON 自洽：流程变量在流程自己的 `variables` 里声明与编辑，不依赖模型文件也能读懂一份流程。** 模型仍是表单/流程的归属底座：绑模型只记归属关系；要把模型字段带进流程变量，走流程设置里「从模型导入字段」的显式动作（覆盖现有流程变量，可撤销）。字段不做表单往流程里反向写的功能。

可见模式的面板始终同时挂载、切走时只隐藏不销毁（表单设计隐藏时不挂载表单面板）——流程画布的缩放、撤销栈和表单草稿互不丢失。刷新浏览器会恢复上次打开的模式和打开的对象（`src/sessionMemory.ts` 存 localStorage；带 `?code=` 深链或只读嵌入时不参与自动恢复；表单模式隐藏时上次停在表单的恢复值落回流程）。只读模式（`readonly`）只保留流程查看，不显示模型和表单。

## 一、怎么跑起来

### 开发模式（两个终端）

```bash
# 终端 1：设计器后端（仓库根目录执行；不在仓库根生成任何数据库文件）
PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
  uv run uvicorn examples.web.app:app --port 8901
# 若直接跑 ./.venv/bin/python 环境，等价命令：
# PROCEDO_DEFINITIONS_DIR=./examples PROCEDO_ORG=./examples/org.yaml \
#   .venv/bin/uvicorn examples.web.app:app --port 8901

# 终端 2：设计器前端（designer/ 目录）
npm ci
npm run dev        # 打开 http://localhost:5173（vite 只监听 ::1，用 localhost 别用 127.0.0.1；/api 自动代理到 8901）
```

### 测试与构建命令

```bash
npm run test        # vitest 单元测试（jsdom 环境，覆盖 src/ 下所有 *.test.ts/tsx）
npm run build       # tsc 类型检查 + vite 应用打包
npm run build:lib   # 构建可嵌入产物到 dist-lib/（免构建主 ES 包 + 本地包 pkg ES 入口 + CSS + 单一自包含 .es.d.ts + vendor/，末尾自动跑 vendor 引用自检与宿主 React 冒烟）
```

`dist-lib/` 不进 git；打 sdist 时仓库的 `hatch_sdist_hook` 会现场执行 `build:lib` 把产物塞进 sdist（守卫测试 `tests/test_sdist_contents.py`）。宿主在线取用 `dist-lib` 或从源码 `npm run build:lib` 构建均可。

## 二、三种模式的职责和互相关系

### 1. 模型设计（`src/ModelMode.tsx`）

- 左边是模型列表，右边是模型详情（字段表 + 挂靠流程列表；表单设计隐藏时关联表单列表与表单计数一并隐藏）。
- 新建模型自动带 4 个系统字段；业务字段可新增/编辑编码、名称、类型、默认值、必填（字段表上有「必填」一键 Switch，系统字段不给开关）、校验规则。
- **模型字段改必填/规则后，会自动重算这个模型名下所有表单的运行时产物（`recompileModelForms`）并写回磁盘**——不会出现「模型上改了必填，别的表单没重新保存就不生效」。
- 详情页点「新建流程（属于此模型）」会：建一份最简流程 JSON → 把流程 code 加进模型记录的 `flows` 数组 → 切到流程设计打开它（字段进流程变量走流程设置里「从模型导入字段」显式动作）。
- 模型保存接口 `PUT /api/models/{code}` 校验：字段编码是合法 Python 标识符、模型内不重复、`code` 与路径一致；数据落盘在 `<models_dir>/<code>.json`（默认 `<definitions_dir>/models/`）。

### 2. 流程设计（React Flow）

- **流程变量自洽 + 模型显式导入**（framework 化拍板 2027-01-02）：流程设置里的变量表恒可直接手写；右侧「所属模型」选完后只是记录归属，点**「从模型导入字段」**才把模型字段覆盖进流程变量（`form/data/modelVars.ts::variablesFromModelFields` 的类型映射：数值 → `number`，逻辑 → `boolean`，附件 / 子表 / 复选框 / 下拉多选 → `list`，其余 → `string`；系统字段不进流程变量，同名变量的 `sample` 值保留；一条撤销记录可回）。打开流程不再自动对账模型字段。
  - 流程挂在哪个模型下，记在**模型记录的 `flows` 数组**里（流程定义本身 `extra="forbid"`，根上不加自定义字段）。
- **绑定表单**（独立外壳在 `FORM_DESIGN_ENABLED=false` 时不显示）：`start` / `user_task` 节点右侧有「表单」卡片（`FormBindingCard`，由外壳经 `shell.nodePanel` 槽注入），把表单编码写进节点 `properties.form`（引擎内核不认这个字段、也不用改内核代码，是给待办中心/宿主取表单用的约定）。可下拉选已有表单、一键新建（自动归到当前流程的模型）、或点「设计表单」跳到表单模式。宿主嵌入 `<FlowEditor />` 时可自行决定是否注入该槽或换成自己的表单面板。
- 画布编辑细节（插节点到线中间、拖线到空白快捷建节点、改接连线端点、自动磁吸对齐、蛇形整理布局、撤销重做、右键菜单、出错连线 `trigger: error`）见源码 `src/core/components/` 与 `src/core/editorStore.ts`（实例级 store 工厂，每挂载一份、支持受控 spec 往返）。出错处理 `on_error` 仅服务任务与子流程支持，`retry`（当场重试）仅服务任务支持。
- **试跑与模拟**：
  - 路由预演（dry-run）、整图模拟（simulate）和场景回归（scenario）可以选发起人 `start_user`——**强烈建议选一个组织目录里真实存在的用户**（默认 `simulator` 不在组织目录里，条件或取人公式里写 `manager_of(initiator)` 会取不到人）。
  - 模拟在服务任务上是「桩」（默认按配置返回结果，不执行你注册的真实 Python handler），可以注入错误测 `on_error` 分支。

### 3. 表单设计（`src/form/` 子树，当前隐藏）

> 方案未定，入口与面板已通过 `FORM_DESIGN_ENABLED = false` 隐藏；以下为实现现状说明，恢复开关后生效。

- **字段面板**：页签顺序是「控件」在前、「字段」在后。绑定模型的表单，「字段」页列出所属模型的字段；没放过的字段**单击一下就加到画布末尾**，已经放过的字段单击是选中画布上的控件（也可拖拽摆放）。
- **控件面板白名单**（`designer/src/form/spec/index.ts` 的 `BASIC_PALETTE_TYPES`）：只放 **19 个真正实现的内置控件**——
  - 基础控件（13）：单行文本、长文本、日期、数值、单选框、复选框、下拉单选框、逻辑、附件、超链接、下拉多选框、电话、时间；
  - 布局控件（6）：分组标题、子表、描述说明、分割线、容器、标签页。
  - 原版导出的另外 27 种（地图定位/图片/手写签名/选人/关联表单/计算公式/关联查询/单据号/按钮/OCR/电子签章/AI/系统字段/网页嵌入等）只有占位壳、运行时渲染不了，所以不再出现在面板里。`spec/form-palette.json` 原始资产保持不动；旧表单里已经放了这些控件的，打开后照常显示和编辑。
  - 另外面板会追加展示通过插件注册表注册的 **4 个示例插件控件**（星级评分、金额输入、标签多选、说明文本块，见 `src/form/features/form-designer/plugins/demo/index.tsx`），用来演示扩展控件怎么写。
- **术语**：界面文案统一叫「字段」（原来叫「数据项」，属性面板标签由 `ui/property/terminology.ts` 的 `relabel` 统一替换显示文案，底层 spec 资产不动）。
- **运行时产物编译**（`runtime/compileForm.ts` 的纯函数 `compileForm(doc, schemaFields?)`）：
  - 输出 `input`（JSON Schema）和 `form_layout`（v1，交给 PUIForm 渲染）。保存/发布表单时写进表单记录的 `compiled` 字段。
  - **映射注意**：`单选框` 和 `下拉单选框` 都编译成 `select`（PUIForm 词表虽有 `radio`，但渲染器没有 radio 分支，落 `radio` 会显示成纯文本）；没有对应 widget 的控件不进产物并生成诊断说明；条件必填只给告警、不写进 `input.required`；模型字段的静态必填和控件必填合并进 `input.required`；默认值控件优先、模型字段默认值兜底；`span` 取控件 `options.span`，没设置用 PUIForm 默认 span；分组标题把表单切成 sections。
  - 「查看 DSL」抽屉里有一个「运行时产物」页签，实时显示编译结果和诊断信息。
- **版本管理**：点「发布」弹确认框，可填 ≤100 字的版本备注（存进 `history[].remarks`）。头部「版本历史」抽屉（`VersionsDrawer`）能列出历次发布快照、只读预览任意一版、以及「恢复为草稿」（把那一版复制回当前草稿并重算 `compiled`，原来的历史发布记录不动）。
- 持久化全部走后端 `/api/forms` 接口（文件 JSON），不用浏览器 IndexedDB。

## 三、样式与主题：两条铁律（改坏了用户肉眼立刻可见）

1. **`index.css` 必须最先 import**：`src/main.tsx` 和 `src/embed.tsx` 里 `import './index.css'` 都写在 `import App ...` **之前**。因为 CSS 后加载的同优先级规则会覆盖先加载的——如果把 `index.css` 挪到 App 后面，里面的全局样式会盖掉 `form-designer.css` 的 `.fd-item` 内边距等表单样式。仓库的 CSS 作用域守卫只扫 `index.css` 文本，管不到 import 顺序，改入口文件时务必手动检查。
2. **通配 margin/padding 归零只限流程画布子树**：`index.css` 里 `margin: 0; padding: 0` 的选择器必须是 `.procedo-designer.designer, .procedo-designer.designer *`（流程画布根同时挂 `designer` 和 `procedo-designer` 两个类）。**不要加回 `.procedo-designer *`**——那会用更高优先级把 antd 的按钮内边距、表格行高（antd v5 用低优先级 `:where()` 选择器）压坏，列表和按钮看起来就会错位变形。`box-sizing` 可以全局设。
3. 主题 token 对齐 PUI（`src/App.tsx` 的 antd `ConfigProvider` theme）：品牌主色 `#1456f0`（hover `#0f49d1`、active `#0c3da8`），成功/警告/失败 `#2ea121` / `#ff8800` / `#f54a45`，字号 13px，圆角 6px，控件高 32px，表格表头底色 `#f8f9fa`；按钮设 `autoInsertSpace: false`（防止「刷新」被渲染成「刷 新」）。

## 四、后端数据存哪、不碰用户什么

设计器后端是参考工程 `examples/web`（随 sdist 分发，不在 pip wheel 里）。**设计器有自己的会话引擎，不连宿主的业务生产库**：

- 会话引擎默认是**进程内内存 SQLite**，`PROCEDO_DB` 环境变量被**故意忽略**（设了只会启动时打一行 warning）。需要把设计器会话库落盘留存时，设 `PROCEDO_DESIGNER_DB=/独立路径.sqlite`。
- 会话引擎里保存的是「发布到设计器会话库的版本」和带 `simulated=True` 的模拟实例记录（日常任务查询默认排除模拟实例）。它们**不会出现在用户的业务库里**。

**草稿、定义、表单、模型怎么存：**

| 数据 | 存哪 | 落盘位置与规则 |
|---|---|---|
| 流程草稿（未发布编辑稿） | `DraftStore`（`examples/web/drafts.py`）写的 **JSON 文件**（`<code>.json`，内含 `spec` + `layout` + `seq`），**不是数据库表** | 目录优先级：显式 `drafts_dir` > `<definitions_dir>/.drafts` > 会话库同目录 `.drafts` > 独立临时目录。发布到设计器会话库成功后草稿文件删除，下次草稿 `seq` 从 1 重算 |
| 流程定义文件（文件模式） | `<definitions_dir>/*.json` | 保存前先过引擎装载和设计期校验（带病不落盘）；原子写入；保存时剥掉 `major` / `revision` / `status` / `version`（版本号由 `deploy` 判定，写回文件只会制造 git diff 噪音）。文件模式下前端**不显示「发布到库」按钮**——进生产走 CI/CD 的 `procedo deploy` |
| 表单记录 | `<forms_dir>/<code>.json` | 含草稿、发布历史 `history`、`model_code`、`flow_code`（兼容旧表单）与编译产物 `compiled`；目录解析：显式 `forms_dir` > `<definitions_dir>/forms/` > 库同级 `.forms` > 独立临时目录 |
| 业务模型记录 | `<models_dir>/<code>.json` | 目录解析同构（显式 `models_dir` > `<definitions_dir>/models/` > 库同级 `.models` > 独立临时目录） |

打开本地 JSON 文件（从选择框选、拖进画布、粘贴 JSON 文本）只在前端内存里看，不落盘不进目录，适合临时评审别人的流程图；后两种方式兼容屏蔽系统文件选择器的嵌入式 webview。

## 五、把自定义函数、handler、组织目录带进设计器

如果你的流程公式里写了 `manager_of(initiator)` 或调了自定义取人函数，设计器进程必须也认识这些函数，否则校验/预演/模拟会报「未声明函数」。

**方式 A：挂进你自己的 FastAPI（推荐）**——你自己 `ProcessEngine` 上注册好的函数、handler、组织目录直接生效，且子应用的路由、`app.state`、异常处理完全隔离在 `/designer` 下，不会覆盖宿主自己的错误处理：

```python
from examples.web.app import create_designer_app, register_designer_routes

# 挂法 1：独立子应用（推荐，路由和异常处理器隔离）
designer_app = create_designer_app(
    engine, definitions_dir="./flows", forms_dir="./flows/forms", models_dir="./flows/models"
)
app.mount("/designer", designer_app)   # 前端 mountProcedoDesigner 的 apiBase 就传 "/designer"

# 挂法 2：直接挂到现有 app 上
# register_designer_routes(app, engine, definitions_dir="./flows")
# 函数签名（两者一致）：(app 或首个参数, engine, *, definitions_dir=None, vocabulary_source=None,
#   drafts_dir=None, forms_dir=None, models_dir=None)
```

挂载形态下两个默认行为（2027-01-02 起）：

- **模拟默认隔离**：`simulate` / `scenarios/run` 走独立模拟会话引擎（独立内存库，共享宿主注册表/词汇/目录/handler 名录），`simulated=True` 行不落宿主库；显式传 `simulation_engine=engine` 恢复直连（模拟行写传入引擎的库）。装配辅助：`examples/web/simulation_engine.py::create_simulation_engine(engine, db_file=...)`。
- **发布可直发**：`POST /api/definitions/{code}/publish` 带 body `{"spec": ...}` 时直接发布当前内存内容（不读不写 `.drafts`，`?published_by=` 归因）；不带 body 走草稿文件通道（旧行为）。

**方式 B：独立进程用环境变量装配**：

```bash
PROCEDO_SETUP=myapp.designer_setup \
PROCEDO_ORG=./examples/org.yaml \
PROCEDO_DEFINITIONS_DIR=./examples \
PROCEDO_VOCABULARY=myapp.extra:build_extra \
PROCEDO_CORS_ORIGINS=http://localhost:5173 \
  uv run uvicorn examples.web.app:app --port 8901
```

- `PROCEDO_SETUP=模块路径` 指向一个 Python 模块，里面按需定义 4 个函数：`nodes(registry)`（注册自定义节点）、`org()`（返回组织目录对象）、`vocabulary(org)`（返回 `ExpressionFunctions` 取人/谓词函数集）、`handlers(engine)`（注册 service_task 的 handler）。
- 表达式词汇优先级：代码显式传入 `vocabulary` > `PROCEDO_SETUP` 的 `vocabulary` 钩子 > `PROCEDO_VOCABULARY`（格式 `模块:工厂`，只补函数）> 配了 `PROCEDO_ORG` 时的默认组织目录词汇（`procedo.contrib.cel_vocabulary`）。
- `PROCEDO_CORS_ORIGINS`：逗号分隔允许的跨域来源；默认**不挂 CORS**（本地开发走 vite 代理、嵌入产物同源部署都用不到；填 `*` 会放开所有来源，生产慎用）。
- 自定义表达式函数会自动出现在「公式编辑器」的点选列表里（`/api/catalog` 从函数签名推导位点），当前已装配的函数名列表可以在 `/api/runtime` 和首页看到——**设计器不会偷偷帮你补一套假函数假装能跑**，避免「设计器里预演绿、上线就挂」。

## 六、`/api` 接口清单（有契约冻结守卫）

端点清单由 `examples/web/tests/test_web_api_surface.py` 冻结：基础 23 个路径 / 28 个 HTTP 操作始终存在；**只有显式配置了 `definitions_dir`（文件模式）才会额外注册 3 个路径 / 6 个操作**（`/api/files*` 和场景文件读写），合计 26 个路径 / 34 个操作。增删路径或方法都会让守卫测试变红。

| 方法 | 路径 | 说明 | 可用条件 |
|---|---|---|---|
| GET | `/api/health` | 健康检查 | 始终 |
| GET | `/api/runtime` | 当前存储形态（文件/库）、会话库是否临时、已装配表达式函数名列表 | 始终 |
| GET | `/api/node-kinds` | 全部已注册节点类型元数据与各 Spec 的 JSON Schema（含自定义节点） | 始终 |
| GET | `/api/definitions` | 定义汇总（合并草稿 `.drafts/` 与已发布版本） | 始终 |
| GET | `/api/definitions/{code}` | 定义详情（含草稿 Spec；`?source=published` 取已发布版本） | 始终 |
| PUT | `/api/definitions/{code}` | 保存草稿到 `.drafts/<code>.json` 文件 | 始终 |
| POST | `/api/definitions/{code}/publish` | 发布到设计器会话库（校验失败 422 + issues）；可选 body `{"spec": ...}` 直发当前 spec 不落 `.drafts`，无 body 发草稿 | 始终 |
| POST | `/api/definitions/{code}/verdict` | 版本号/破坏性判定预演（只判定不落库） | 始终 |
| POST | `/api/validate` | 设计时校验；`?deploy=true` 追加部署期规则预演 | 始终 |
| POST | `/api/dry-run` | 路由预演（给定样例变量跑一遍条件走向；wait 节点可假设消息到达或超时） | 始终 |
| POST | `/api/formula/preview` | 用样例数据试算一段 CEL 表达式 | 始终 |
| GET | `/api/catalog` | 表达式词汇目录（保留标识符、可用函数与各自位点） | 始终 |
| POST | `/api/definitions/{code}/diff` | 草稿与最新已发布版的语义差异对比 | 始终 |
| POST | `/api/definitions/{code}/simulate` | 整图模拟（在模拟实例上执行，**不跑真实 service handler、不发真实消息、不建真实 Job**；会在会话库落 `simulated=True` 记录） | 始终 |
| GET | `/api/definitions/{code}/versions` | 已发布版本列表（从新到旧，读设计器会话库） | 始终 |
| GET | `/api/definitions/{code}/versions/{major}` | 取指定已发布版本 Spec（支持 `?revision=`） | 始终 |
| POST | `/api/definitions/{code}/scenarios/run` | 按传入的场景脚本在模拟实例上跑一遍，返回步骤结果 | 始终 |
| GET | `/api/handlers` | 当前已注册 service_task handler 名录 | 始终 |
| GET | `/api/directory/summary` | 组织目录只读摘要（配了 `PROCEDO_ORG` 时可用） | 始终 |
| GET / PUT / DELETE | `/api/forms`、`/api/forms/{code}` | 表单列表 / 读取 / 保存（PUT 新建或覆盖）/ 删除 | 始终 |
| GET | `/api/forms/{code}/runtime` | 取编译产物 `input` + `form_layout`（没有 `compiled` 返回 404 提示先保存） | 始终 |
| GET / PUT / DELETE | `/api/models`、`/api/models/{code}` | 模型列表 / 读取 / 保存 / 删除。后端 `PUT` 只校验并保存模型 JSON；前端 `workspaceStore` 保存模型后调 `recompileModelForms` 把该模型下其它表单的 `compiled` 逐一重算并重新落盘 | 始终 |
| GET | `/api/files` | 文件模式下的 JSON 定义文件清单（含坏文件与重复 code 标注） | 仅配置 `definitions_dir` |
| GET / PUT | `/api/files/{file_name}` | 读 / 写目录下的定义 JSON 文件（写入前校验，剥版本字段） | 仅配置 `definitions_dir` |
| GET / PUT / DELETE | `/api/definitions/{code}/scenario` | 读写删除同目录场景文件 `<code>.scenario.json` | 仅配置 `definitions_dir` |

> 注意：`/api/definitions` 管的是设计器**草稿文件（`.drafts/`）**和**设计器会话库里的已发布版本**；`/api/files` 管的是**磁盘上的流程模板 JSON 文件**（日常 git 管理的 `examples/01_simple_approval.json` 这类文件）。两套文件用途不同，别混。

## 七、前端嵌入包（`dist-lib`）与子应用挂载

产物清单（`npm run build:lib` 构建自检 + 宿主 React 渲染冒烟通过；hash chunk 文件名随依赖变化，不写死文件数）：

- `procedo-designer.es.js`（**免构建 script 标签主产物**，文件名不变；react 系已重写为 `./vendor/*.js` 相对路径）
- `procedo-designer.pkg.es.js`（**本地 npm 包 bundler 入口**：`react` / `react-dom` 保留裸外部引用，不引用 `./vendor/`，由 bundler 与宿主共用同一份 React）
- `procedo-designer.css`（两个入口共用的样式文件）
- `procedo-designer.es.d.ts`（单一自包含声明文件，从 `src/public-api.ts` 生成；外部仅引用 react 类型）
- `vendor/`（React 运行时分块：`react.js` / `jsx-runtime.js` / `react-dom.js` / `react-dom-client.js` + 共享 chunk——react 与 jsx-runtime 共享同一内部模块，杜绝双 React）

**两条消费路径（产物入口不同，切勿混用）**：

1. **免 Node 构建（推荐给静态页/任意后端）**：把 `dist-lib/` 目录**整体**拷进宿主静态目录（`vendor/` 必须一起拷，HTML 或静态挂载目录须能访问 `./vendor/*.js`）。只读嵌入**零 import map**——`<script type="module"> import { mountProcedoDesigner } from '/designer-lib/procedo-designer.es.js'` 直开即可。
2. **React/TS 本地包（推荐给要写扩展组件的 React 宿主）**：`npm install ./designer`（或 `file:` / workspace，包名 `procedo-designer`）——默认入口 `procedo-designer` 解析到 `procedo-designer.pkg.es.js`（裸 react external，**不是** script 标签那份 `./vendor` 产物），`import { FlowEditor } from 'procedo-designer'` 并 `import 'procedo-designer/style.css'`；只读 script 产物也可显式从 `procedo-designer/standalone` 引入。类型入口 `procedo-designer.es.d.ts`。当前不发布公共 npm registry，是否首发另立项拍板。

包入口与免构建主产物共同提供下列组件/挂载函数（TS 类型见 `.es.d.ts`）：流程编辑器 `<FlowEditor />` / `mountProcedoDesigner`；定义管理样例壳 `<DefinitionManagerShell />` / `mountDefinitionManager`；Agent 对话协同面板 `<AgentCollabPanel />` / `mountAgentCollabPanel` 与纯函数状态机 `createAgentSession` / `submitAgentCandidate` / `applyCanvasEdit` / `evaluateCandidate` / `adoptCandidate` / `discardCandidate`；候选结构对比 `diffSpecs` 与能力表辅助函数。

**宿主写扩展组件时共享同一 React**：页面加 import map 把裸名映射到 vendor（最终 URL 与主产物相对路径解析一致即同一模块记录，天然无双 React）：

```html
<script type="importmap">
  { "imports": {
      "react": "/designer-lib/vendor/react.js",
      "react/jsx-runtime": "/designer-lib/vendor/jsx-runtime.js",
      "react-dom": "/designer-lib/vendor/react-dom.js",
      "react-dom/client": "/designer-lib/vendor/react-dom-client.js" } }
</script>
```

一个页面只允许一个 React 主版本（import map 全局共享）。TS 宿主对 `procedo-designer.es.js` 的类型解析走同目录 `.es.d.ts`。

**实例级扩展点（批 3）**：`extensions` + `fieldOverrides` 挂载参数——

```jsx
import { mountProcedoDesigner } from './procedo-designer.es.js'

function DataPermissionPanel({ node, readOnly, updateProperties }) {
  const saved = (node.properties ?? {}).acme_data_permission
  return (
    <div className="field">
      <div className="field-label"><span>数据权限</span>
        <span className="opt">随流程版本快照，只对该版本新发起的实例生效</span></div>
      <select
        disabled={readOnly}
        value={saved?.level ?? ''}
        onChange={(e) => updateProperties({ acme_data_permission: e.target.value ? { level: e.target.value } : undefined })}
      >
        <option value="">未设置</option>
        <option value="dept">部门级</option>
        <option value="company">公司级</option>
      </select>
    </div>
  )
}

mountProcedoDesigner('#app', {
  apiBase: '/designer', mode: 'edit',
  extensions: [{ id: 'acme.data-permission', title: '数据权限',
                 nodeKinds: ['user_task'], component: DataPermissionPanel }],
  fieldOverrides: { /* 覆盖内置字段控件：键为字段路径（顶层如 'reject_target'，嵌套点路径如 'timeout.action'、数组项 'deadlines[].rule'）*/ },
})
```

- 扩展以组件类型声明（核心按 `key = "${id}:${node.code}"` 渲染，独立 hooks 边界、切节点不残留状态）；`nodeKinds` / `when` 过滤可见性，`placement: 'beforeBuiltin'` 插到内置表单之前（缺省之后）。
- `updateProperties(patch)` 对节点 `properties` 做一层浅合并（值严格为 `undefined` 删键），一条撤销记录可回；`updateNode(patch)` 改节点其余字段。约定一个扩展只拥有 `properties` 下一个命名空间子键。
- **双轨存储**：写 `node.properties.*` 属版本快照轨道（随新版本只对新实例生效）；要立即作用于在跑任务的配置（如数据权限策略）应写宿主自己的外部策略接口（扩展组件经闭包捕获宿主 client 自行读写），核心只提供面板容器。
- `id` 重复直接抛错；Record 形式键与 `id` 同时给出且不一致也直接抛错（不允许静默覆盖）。`fieldOverrides` 按键覆盖内置控件（顶层 `process_code` / `reject_target` 等，以及 `basePath` 下嵌套点路径字段），支持到对象子表单与数组项子表单层级。
- 扩展的自定义校验在自己的 `adapter.validate` 包装里返回 `ValidateIssue[]` 即并入现有校验 UI（`level: 'error'` 会阻断发布确认按钮）。

### 最简嵌入

```html
<link rel="stylesheet" href="/designer-lib/procedo-designer.css">
<div id="audit" style="height:100vh"></div>
<script type="module">
  import { mountProcedoDesigner } from '/designer-lib/procedo-designer.es.js'
  mountProcedoDesigner('#audit', { apiBase: '', mode: 'readonly', definitionCode: 'leave' })
</script>
```

- **挂载容器必须有高度**（如上例 `style="height:100vh"` 或宿主给定高度），否则画布塌成 0 高。独立 dev 页已在 `index.html` 设好 `html, body, #root { height: 100% }`；嵌入宿主页面时由宿主容器负责高度，antd `App` 包裹层通过 `.procedo-designer-host` 传递高度。
- 配置项：
  - `apiBase`：**`/api` 之前的那截前缀**！前端代码里每个请求路径自己带 `/api/...`。同源根路径传 `''`（实际请求 `/api/...`）；挂在上面的 `app.mount('/designer', designer_app)` 下就传 `'/designer'`（实际请求 `/designer/api/...`）。**千万别传 `'/api'`**（会拼出 `/api/api/...`，`configureDesigner` 会打 console.warn 提醒）。每次调用 `configureDesigner` 都从默认值重新复位，不会粘滞上一次挂载的配置。
  - `mode`：`'readonly'`（默认，隐藏左侧调色板、右侧编辑属性、保存/发布，保留查看与试运行）或 `'edit'`。
  - `definitionCode`：打开页面直接定位到某个流程编码（深链）。
  - **spec 直入（框架化用法，2027-01-02 起）**：`spec` + `onSpecChange`（受控：权威 JSON 在宿主，画布每次修改吐回，同引用回传被回声抑制不会重放撤销栈）或 `defaultSpec`（非受控，`DesignerHandle.setSpec` 整份替换）。两者二选一，同时传直接抛错。此时界面按编辑态默认全开（拍板：不传 `mode` 的旧嵌入仍落只读）。
  - `adapter`：实现 `DesignerAdapter` 契约注入引擎/传输能力（缺省按 `apiBase` 构造 HTTP adapter；`spec` 直入且未给 `apiBase` 时＝纯内存模式，引擎能力如实缺席置灰）。方法全部可选——缺哪个界面说明哪个，不假绿。
  - `capabilities`：平铺技术开关逐项覆盖（`editTopology` / `editNodeProperties` / `editEdgeConditions` / `editVariables` / `editFlowSettings` / `editRawJson` / `saveDraft` / `publish` / `simulate` / `viewVersions` / `viewDiff`）；`paletteKinds` 只过滤调色板展示的节点 kind。能力表只管 UI，真实安全由宿主后端保证。
  - `extensions`：实例级节点面板扩展（组件类型声明，详见上方「实例级扩展点」）；`fieldOverrides`：SchemaForm 字段控件覆盖（同字段名覆盖内置）。
  - `DesignerHandle`：`getSpec() / setSpec(next) / focusNode(code) / unmount()`——`setSpec` 是外部整份替换（重置撤销基线、不回吐）。
  - React 宿主可直接用组件形态：`import { FlowEditor } from 'procedo-designer'`（默认入口保留裸 react 外部引用，与宿主共用同一份 React；样式 `import 'procedo-designer/style.css'`）。props 同上，另可传 `shell` 注入节点面板扩展/流程面板扩展/键盘门卫。挂载后 `defaultSpec` / `spec` 直入会自动补齐 `memory` 来源的编辑器元信息（顶栏/校验/导出/发布均可用）；受控 `onSpecChange` 把每次画布改动吐给宿主，内存预览态保存按钮只提示已同步，不触发浏览器下载文件。发布确认直接把当前内存 `spec` 发给 `adapter.publish(spec)`，不再强制先存草稿。
  - **安全提醒**：`readonly` 只是把界面上的编辑按钮藏起来，**后端 `/api` 写接口本身不做登录和权限校验**。嵌入生产后台时请把设计器 API 放在需要权限的内网/网关后面，或在网关层拦截非只读请求。
- 一键挂载「子应用 + 静态产物 + 只读看图页」：脚手架模板 `app/procedo_designer.py`（与 `examples/todo_center/procedo_designer.py` 逐字节一致）提供了 `mount_designer(app, engine, ...)`，挂好后可通过 `/designer-view?code=<流程编码>` 打开只读流程图，待办中心详情页在 `BOOT.designer` 就位时会自动显示「查看流程图 ↗」入口。
- 本地直接预览嵌入页：启动后端时设 `PROCEDO_DESIGNER_LIB=./designer/dist-lib`（或 `create_app(..., designer_lib_dir=...)`），`examples/web` 会把该目录挂到 `/designer-lib` 并提供一个演示页 `/designer-demo?code=...`（不设置就不会自动猜仓库路径）。

## 八、三种典型接入场景（对应定位拍板）

designer 首先是**给引擎 + 框架宿主拿去嵌入的流程编辑器框架**，独立 dev 页的模型/流程/表单三模式外壳只是参考外壳之一。三种已落地的典型用法：

### 场景 1：只读看图（实例详情 / 审计页）

- 页面嵌只读流程图：`mountProcedoDesigner(el, { apiBase: '/designer', mode: 'readonly', definitionCode })`（脚手架 `mount_designer` 已备好 `/designer-view`）。
- 配在跑实例的进度高亮：用实例发起时钉住的版本或 `definition_snapshot` 取图纸，再传 `nodeDecorations`（映射器参考 `examples/web/token_decorations.py`）；**不要拿最新发布版冒充在跑实例的图纸**。

### 场景 2：定义管理样例（管理员维护流程草稿与定义）

组件直接复用 `<FlowEditor />` 核心，左侧是流程清单（数据库草稿/已发布定义 `/api/definitions` 与目录 JSON 文件 `/api/files` 严格分开显示），支持新建、打开、校验、与线上版本 diff、版本判定预演、版本历史预览/复制回画布、预演/隔离模拟（对话框可填真实组织里的 `start_user`）、发布确认与导出 JSON。

```tsx
// React 宿主（npm install ./designer 或 file: 本地包）
import { DefinitionManagerShell } from 'procedo-designer'
import 'procedo-designer/style.css'

<DefinitionManagerShell apiBase="/designer" mode="edit" height={720} />
```

```js
// 免 React 构建页面（script 标签 + 整体拷贝 dist-lib 含 vendor/）
import { mountDefinitionManager } from '/designer-lib/procedo-designer.es.js'
const handle = mountDefinitionManager('#admin', { apiBase: '/designer', mode: 'edit' })
```

- **默认安全只读兜底**：不传 `mode`（或传 `'readonly'`）时写类能力（编辑拓扑/属性/变量/JSON、保存、发布、模拟）全部关闭，只开放查看、版本列表与线上 diff 查看；也可传 `capabilities` 逐项平铺覆盖（没有 admin/developer 角色预设）。开启编辑用 `mode="edit"` 或逐项 `capabilities={{ editTopology: true, ... }}`。
- **默认受控边界**：编辑器里点「发布」弹确认框后**直接把当前内存 `spec`** 交给 `adapter.publish(spec)`（HTTP 下即 `POST /api/definitions/{code}/publish` body `{spec}`），不再强制先落 `.drafts`；文件来源（`source === 'file'`）不显示「发布」按钮（文件进生产走你们 CI/CD 的 `procedo deploy`）。
- **真安全在后端，不在前端开关**：`capabilities` 只控制界面按钮与前端 store 守卫，后端 `/api` 本身不做登录鉴权。生产挂载**必须**把鉴权依赖挂在承载设计器路由的那个子 `FastAPI` 上：

```python
from fastapi import Depends, FastAPI, Header, HTTPException
from examples.web.app import register_designer_routes


def require_admin(x_actor: str | None = Header(default=None)) -> str:
    if x_actor != "u_admin":  # 换成宿主真实登录态/角色校验
        raise HTTPException(status_code=403, detail="需要流程管理员权限")
    return x_actor


sub = FastAPI(dependencies=[Depends(require_admin)])  # 挂在这个承载路由的子应用实例上
register_designer_routes(sub, engine, drafts_dir="./.drafts")
app.mount("/designer", sub)
```

> **常见坑**：在**父** `FastAPI(dependencies=[...])` 上挂依赖、再 `app.mount('/designer', 子应用)` 不会保护子应用路由（Starlette Mount 不走父路由器依赖），照那样写会裸奔。请按上例挂在 `sub` 上；前端 `apiBase` 传 `'/designer'`（`/api` 之前的前缀）。
> 在 `examples/web` 的 `create_app` 里设了 `PROCEDO_DESIGNER_LIB`（或 `designer_lib_dir`）时，可直接打开 `/designer-manager`（加 `?mode=readonly` 预览只读兜底）看效果。

### 场景 3：Agent 对话协同（边聊边看图确认、改完再验收）

宿主对话层持有权威 `{ spec, seq }`，Agent 输出完整流程 JSON 作为候选提交；面板先 `diffSpecs` 展示差异，人决定采用或放弃；生成候选期间画布被手改（`seq` 前进）时，候选自动判过期并**拒绝盲盖**，只有人明确勾选确认后才允许强制覆盖；发布对象是**当前权威稿**而非未采用候选，且需勾选确认（话术：「已经在办的老单子照旧办完，新提的单走新流程」），也可导出 JSON 走 CI/CD。

```tsx
import { AgentCollabPanel } from 'procedo-designer'
import 'procedo-designer/style.css'

<AgentCollabPanel initialSpec={starterSpec} apiBase="/designer" publishedBy="u_admin" />
```

- **纯函数自己组装对话壳**：`createAgentSession` / `submitAgentCandidate` / `applyCanvasEdit` / `evaluateCandidate` / `adoptCandidate` / `discardCandidate` 都是零 React 依赖的纯函数，配合 `<FlowEditor spec={s.spec} onSpecChange={(next) => setS(applyCanvasEdit(s, next))} />` 即可接入你们自己的对话 UI（回调生成时把发起时的 seq 传进候选逻辑核对）。Python 宿主侧同构实现见 `examples/web/agent_session.py` 的 `AgentDraftSession` 与 `deploy_confirmed`。
- **三条边界不变**：预览/采用只改内存会话，不等于已发布；隔离模拟默认走独立模拟会话引擎（不污染业务库，发起人填真实组织存在的 `start_user` 以免组织函数找不到人误判）；最终发布仍走与 `procedo deploy` 相同的校验与版本判定管线。确认图形预览后，流程若用组织函数，验收仍按 SKILL 挂 `org` 的引擎重跑 `run_scenario`。
- **窄栏布局适配**：面板外层自带 `procedo-designer procedo-agent-collab` 复合类（仍满足全容器 `.procedo-designer` 作用域铁律）——左会话栏（380px）旁同时挂完整编辑器调色板+属性栏会挤压画布，因此该示例布局默认隐藏内部拖拽调色板、右属性栏收窄到 276px，画布 `min-width: 120px` 兜底；需要完整调色板或自定义双栏比例时，用上面的纯函数自己组合 `<FlowEditor />`。
- 在 `examples/web` 的 `create_app` 下配置 `PROCEDO_DESIGNER_LIB` 后可直接打开 `/designer-agent` 体验完整交互。

## 九、目录结构速览

```
designer/
├── index.html / package.json / vite.config.ts / tsconfig.json
└── src/
    ├── main.tsx / embed.tsx    # 独立页入口与嵌入包入口（index.css 必须最先 import）
    ├── App.tsx                 # 三模式外壳（模型/流程/表单）、ConfigProvider PUI token、快捷键分发
    ├── shellStore.ts           # 当前模式状态（model / flow / form），不用 react-router，避免嵌包路由冲突
    ├── sessionMemory.ts        # localStorage 记录刷新后要恢复的模式和打开对象
    ├── ModelMode.tsx           # 模型模式页面（模型列表/详情/字段编辑/新建关联流程）
    ├── FormMode.tsx            # 表单模式页面（表单列表、所属模型、挂载表单设计器）
    ├── core/                   # 流程编辑器核心（拍板 1/2）：editorStore.ts 实例级 store 工厂 + EditorProvider
    │                           # 上下文 + contract.ts 公开契约（Adapter/Capabilities/扩展点）+ httpAdapter.ts +
    │                           # extensions.ts（propertySections/fieldOverrides 装配）+ agentSession.ts（seq 会话状态机）+
    │                           # public-api.ts 公开类型入口 +
    │                           # FlowEditorCore.tsx + components/（画布、节点、右侧 SchemaForm、发布/预演/场景弹窗）
    ├── FlowEditor.tsx          # 公开 React 组件（受控/非受控 spec + DesignerHandle）
    ├── pkg-entry.ts            # 本地 npm 包 bundler 入口（vite.pkg.config.ts 构建，裸 react external）
    ├── shells/                 # 定义管理样例壳 DefinitionManagerShell + Agent 对话协同面板 AgentCollabPanel
    ├── vendor-src/             # React 运行时 vendor 包装入口（显式具名导出；scripts/build-vendor.mjs 消费）
    ├── scripts/                # build-vendor.mjs（esbuild splitting + 导出面自检）
    ├── tsconfig.dts.json       # d.ts 生成专用最小工程（只进 public-api.ts 的图）
    ├── api.ts / config.ts      # 外壳直连请求封装与 apiBase 配置（configureDesigner）
    ├── components/             # 外壳侧组件（FormBindingCard、ModelSection——模型绑定与显式导入字段）
    └── form/                   # 表单设计器子树（vite 和 tsconfig 的 '@' 别名指向 src/form）
        ├── spec/               # 控件枚举、属性描述符、BASIC_PALETTE_TYPES 白名单（paletteGroups 只出两组共 19 项）
        ├── data/               # /api/forms、/api/models 请求与 workspaceStore、modelVars.ts（模型字段→流程变量类型映射）
        ├── ui/                 # 描述符驱动的属性面板渲染与术语替换（terminology.ts）
        └── features/form-designer/
            ├── model/          # 表单画布 store、规则求值、条件解析
            ├── canvas/         # 栅格拖放画布、控件设计态与画布组件
            ├── model/          # 表单画布 store、规则求值、条件解析与可交互预览逻辑
            ├── panels/         # PalettePanel（控件+字段面板，合并示例插件）与属性面板
            ├── runtime/        # compileForm.ts（编译出 input + form_layout，无 flowSync.ts——已删）
            ├── dsl/            # 表单 DSL 导入导出与发布快照编译
            └── plugins/        # 扩展控件注册表 + 4 个演示插件
```

依赖只使用 React、React Flow、zustand、antd / `@ant-design/icons`、`@dnd-kit`、immer、i18next、dayjs 等——**刻意不引入** react-router、idb-keyval、html-to-image，降低嵌入宿主时的冲突面。
