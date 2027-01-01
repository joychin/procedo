# procedo Designer(模型 + 流程 + 表单设计器)

React + TypeScript 实现的 procedo 设计界面,**模型 / 流程 / 表单三模式**(统一外壳,一个页面一支品牌;
模式条按 模型设计 → 流程设计 → 表单设计 排——模型是底座):

- **模型设计**(2027-01-01 第五批)——业务对象 + 字段定义:字段在模型上定义一次(编码/名称/类型/
  默认值/必填/校验规则,系统字段不可删);表单属于模型(数据项面板列模型字段、控件绑模型字段编码、
  画布新拖的字段保存时写回模型);流程挂在模型上(模型字段可同步成流程变量)。
  对齐飞书 aPaaS 的数据表与procedo的业务模型;落 `/api/models`(`<definitions_dir>/models/`)。

- **流程设计**(React Flow)——定位(2026-10-16 拍板)＝**流程的信任面**:
  ① **可视化检视**——AI 能审,人看一眼仍不可替代;② **调整编辑**——不是主战场,保留全套能力;
  ③ **模拟测试**——发布前拿证据(路由预演/整图模拟,补全计划见 `docs/product/designer-simulation-plan.md`)。
  画布仍是 **Spec(模板 JSON)的编辑视图**,与 CLI / API / AI 写路径等价。
- **表单设计**(2027-01-01 自 procedo 表单设计器 React 重写版整体迁移,见
  `docs/product/designer-form-integration.md`)——基础控件 + 布局控件、嵌套布局(容器/标签页/子表)、
  属性面板、显示/必填/只读/校验规则、可交互预览、自定义 CSS、控件插件、表单 DSL(发布物)。
  控件面板只开放真正实现的基础控件(见「表单设计器」节);原版里只有占位壳子的控件不开放,
  旧表单里已有的照常渲染/编辑。表单文档不是引擎语义:引擎三边界只认 `definition.input`
  (ui-system-design §6 表单双层模型), 表单经节点扩展字段 `properties.form` 被流程引用,
  文档落 `/api/forms`。

两模式共享同一品牌条与运行形态;双面板都保持挂载、切走时隐藏——流程画布的缩放/撤销
历史与表单草稿互不干扰。只读审计嵌入(readonly)没有表单模式。

## 架构原则

```
┌──────────────┐  PUT/POST(JSON)   ┌───────────────────┐   四服务    ┌────────────┐
│  designer/   │ ────────────────→ │ examples/web      │ ─────────→ │  引擎内核   │
│  React Flow  │ ←──────────────── │ (薄 FastAPI 传输层)│            │ repository  │
│  纯视图+编辑  │  JSON(Spec/Issues)│ 无业务逻辑         │            │ validate…   │
└──────────────┘                   └───────────────────┘            └────────────┘
```

- **Spec 唯一事实源**:画布、属性表单、Spec JSON Tab 全部读写同一份定义;布局坐标与
  语义内容分离存储(草稿表独立 layout 列,发布内容仍携带画布坐标)
- **schema 驱动表单**:属性面板由各 `*Spec` 的 pydantic JSON Schema(`/api/node-kinds`)递归生成;引擎新增字段/节点类型,前端零代码跟进。取人与动作字段
  挂 datalist 建议(handler 名录/目录用户与组引用,`/api/handlers` + `/api/directory/summary`)。
- **registry 驱动调色板**:节点类型元数据(name/icon/category/palette)来自 `NodeRegistry.register(..., ui={...})`。
- **出错连线与出错处理(2026-12-30)**:连线表单可把一条线标成「出错连线」(`trigger: error`,红色虚线——只在源节点出错并被接住时走,条件位词汇切到 `error.*`);服务任务/子流程的「出错处理」分组配 `on_error` 与 `error_mappings`;场景脚本的 `controls.stubs` 支持 `{"$error": {...}}` 故障注入(与选路断言配合验兜底分支;Python `simulate` 报告列 `errors_handled`)。
- **校验闭环**:编辑后防抖调用 `POST /api/validate`(引擎侧 `repository.validate`),错误定位到节点/连线,ERROR 级问题阻塞发布。
- **生命周期**:草稿(可变)→ 发布(不可变,`assert_valid` 强制校验);运行中实例绑版本,编辑已发布定义自动产生新草稿版本。

## 启动(开发模式)

```bash
# 1. 后端 API(仓库根目录;不连任何用户数据库——见下)
PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app --port 8901

# 2. 前端(本目录)
npm install
npm run dev        # http://localhost:5173,/api 代理到 8901
```

### 自定义扩展(取人函数/handler/节点类型)带进设计器进程

设计器是**独立进程**。宿主的扩展全住在宿主 Python 代码里——不带进来,用了自定义
取人函数的流程连模拟都跑不起来(求值报未声明函数)。原则:**扩展跟着引擎走,
不跟着面走**。

**宿主挂载(推荐,零配置)**——自己装配好引擎,挂上独立子应用,函数/handler/自定义节点
全跟引擎来,且设计器的路由 / `app.state` / `ProcedoError` 处理器都隔离在 `/designer`
子树内,不覆盖宿主自己的错误映射与 state:

```python
# 设计器后端为示例工程（不在 wheel），拷入宿主后按实际包路径导入
from examples.web.app import create_designer_app

designer_app = create_designer_app(engine, definitions_dir=...)  # 独立子 FastAPI
app.mount('/designer', designer_app)                             # 前端 apiBase 传 '/designer'
```

注意:模拟实例会写传入引擎的库(simulated 隔离);CORS/鉴权/生命周期归宿主。
`readonly` 只是前端的 UI 模式——设计器 API 的写端点零鉴权，凭据与拦截归宿主网关。

**独立进程**——`PROCEDO_SETUP=模块` 一次配齐四钩子(全可选):

```python
# myapp/designer_setup.py
def nodes(registry): ...        # registry.register(kind, spec, ui=...) 自定义节点
def vocabulary(org): ...        # 返回 ExpressionFunctions(取人/谓词函数)
def handlers(engine): ...       # engine.register_handler(name, fn)
```

```bash
PROCEDO_SETUP=myapp.designer_setup PROCEDO_ORG=./examples/org.yaml \
  PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app
```

词汇优先级:显式参数 > `setup.vocabulary` > `PROCEDO_VOCABULARY`(便捷子集,仅函数)

跨域（默认不挂 CORS——开发走 vite 代理、lib 嵌入同源；需要跨域的宿主显式给
`PROCEDO_CORS_ORIGINS=逗号清单`，'*' 恢复旧行为但注意文件写面暴露）
> 配了组织目录时 `contrib.cel_vocabulary`。REST 独立进程(`contrib/rest`)同走
同一装配——`PROCEDO_SETUP` 对 /v2 面同样生效。

**目录自动下发**:装配的表达式函数从签名推导目录条目(`/api/catalog`),连线条件
编辑器的点选列表自动出现宿主函数(带中文标签与签名)——编辑器与校验器看同一个
世界;位点按返回类型推导(取人族→取人位,谓词→条件/出口位,值类型→任意位)。

**当前进程认识哪些函数**在首页与 `/api/runtime` 的 `vocabulary_functions` 里直接列出来——
没装配时会明确说「用了 manager_of 等取人词汇的流程跑不起来」,不会让人对着
「取人公式求值失败」自己猜。设计器不会偷偷补一套标准词汇:生产没注册的函数在这里也不装,
否则会出现「设计器绿、线上挂」。

模拟时可指定**发起人**(`start_user`):`initiator` 是取人公式最常用的输入,
缺省 `simulator` 不在组织目录里,`manager_of(initiator)` 会解析空——那时指定真实用户才能验通。

### 设计器不碰用户数据库

设计器自己的引擎是一份**进程内临时库**(内存 SQLite),只装本次会话的模拟/场景执行痕迹,
进程退出即消失。`PROCEDO_DB`(宿主的运行时库)被**有意忽略**——设了会在启动时打一行提示。
需要留存会话痕迹时才用 `PROCEDO_DESIGNER_DB` 指向一个与生产库**物理分开**的专用临时库。

定义的事实源有两种:

| | 无 `PROCEDO_DEFINITIONS_DIR` | 有 `PROCEDO_DEFINITIONS_DIR` |
|---|---|---|
| 打开对话框列什么 | 本会话打开过的定义 | 目录里的 `*.json` |
| 保存写到哪 | 会话临时库(关掉即失) | **写回那个 JSON 文件**(git 立刻可见) |
| 发布按钮 | 有(写会话库,不影响生产) | **没有**——进生产是 CI/CD 的 `procedo deploy` |
| 适用 | 临时试画一份图 | 日常开发 |

文件形态的三条纪律:写入前过装载与设计期校验(带病不落盘);同一 `code` 只能有一份文件;
落盘内容剥掉 `major/revision/status/version`(版本号由 deploy 判定,写进文件只是 git diff 噪音)。

### 只有一个页面:设计器

没有独立的定义列表页——设计器常驻,未打开流程时画布区是空态,「打开流程」按钮弹出选择框
(列目录文件/会话内定义 + 新建 + 打开本地文件)。列表页在开发态只是把 IDE 已有的文件树再列一遍,
不回答任何判断性问题;打开动作收进设计器后,首屏就是干活的地方。

**打开本地文件**不落库也不进目录,适合 review 别人提的图纸;该会话保存即下载(没有其他落盘通道)。
三条打开路径按环境选:文件选择器(独立浏览器)、**整页拖入**(把 .json 拖到空态区)、
**粘贴 JSON 文本**(对话框内)。后两条是为嵌入型 webview 准备的——这类环境会屏蔽系统文件选择器,
点击选择文件既不开窗也无回调,用户只看到宿主报「无法加载」。

## 画布交互

- **加节点**:把左侧调色板项**拖进画布**(以光标为中心落下,画布出现可放置光晕),或直接点击(放在图最右侧)
- **插节点到线中间**:把左侧调色板的节点**拖到连线上**(视觉上落在线上即可,悬停时该线高亮),松手拆线重连(原线一分为二,条件/默认标记随前段走)。仅面板拖入支持 —— 画布节点拖动是纯移动,不会改写拓扑
- **拖拽聚焦**:拖动节点时其余元素自动压暗,只突出被拖节点与它的连线,落点一目了然(节点拖动不触发画布自动平移,需平移用滚轮/空格拖)
- **连线**(两种等价方式):从节点右侧**出线口拖到**目标节点(**拖到节点身上即可**,无需瞄准端口;连接线为品牌色流动虚线);或先点出线口、再点目标节点;**Esc 取消**拉线。**拖线中所有节点显示虚线环**提示可放置
- **快捷新建**:从出线口**拖线到空白处松手**,弹出节点类型菜单,点选即在该处建节点并自动连线(n8n/Dify 模式);Esc 或点空白取消
- **连线容错**:非法连接实时禁止(end 不可出线 / start 不可入线 / 自环),重复连线给出提示而非静默
- **边改道**:点选连线后**直接抓线身拖到目标节点松手**即改接箭头端(要改起点用起点侧拖点;重复/非法目标被拦截,Esc 取消,落在空白处会提示取消)。两端也有「起点/终点」大拖点,多条线连入/连出同一节点时自动上下错开;拖动悬停到候选节点会**绿色描边**,一眼看清落点
- **调整位置**:直接拖动节点(拖拽期间自动校验不会使节点回弹);**接近其他节点的中心/边缘时自动磁吸对齐并显示红色参考线**(Figma 模式);一次拖动 = 一条撤销记录,拖乱 Ctrl+Z 即可找回;**长链点「⌗ 整理布局」自动蛇形折行成二维网格**(一维生长的解药);拖节点/连线甩出画布会自动折返,不会丢失操作
- **保存**:手动保存(顶栏「● 保存」按钮 / Ctrl+S / Cmd+S);有未保存变更时按钮点亮,关页前会拦截提示
- **编辑**:点节点/连线在右侧面板编辑(属性由 Spec 的 JSON Schema 生成);点连线选中后出现 ✕ 删除按钮;**右键节点**=拉线/复制/编辑/删除,**右键连线**=编辑/默认边/删除
- **画布徽章**:等待节点显示等什么/等多久(✉ 消息名 · ⏱ 分钟 · ⚡ 竞速),子流程显示被调定义,服务任务显示动作——不必点开就能读图
- **撤销/重做**:顶栏按钮或 Ctrl+Z / Ctrl+Shift+Z;**删除**:选中后 Delete
- 校验编辑后自动运行;「校验」页可点击问题条目定位元素;ERROR 级问题阻塞发布

## API 一览(均与 RepositoryService 一一映射)

| 方法 | 路径 | 说明 |
|---|---|---|
| GET  | `/api/health` | 健康检查 |
| GET  | `/api/runtime` | 运行形态(`db`/`files`)+ 会话库是否临时 + **已装配的表达式函数名**(自定义取人函数可见性) |
| GET  | `/api/node-kinds` | 节点类型元数据 + 各 Spec 的 JSON Schema(含 setup 注册的自定义节点) |
| GET  | `/api/files` | **文件清单**(仅 `--definitions-dir` 形态;含每份文件的装载结论,坏文件/重复 code 如实报错) |
| GET  | `/api/files/{file_name}` | 读取目录里的定义 JSON(装载失败 → 422,不进画布) |
| PUT  | `/api/files/{file_name}` | 保存到目录里的 JSON(校验不过不落盘;剥 `major/revision/status/version`;原子写) |
| GET  | `/api/definitions` | 定义汇总(草稿/已发布版本号) |
| GET  | `/api/definitions/{code}` | 定义详情(含最新草稿 Spec;`?source=published` 取已发布版——导出去 git 的正确来源) |
| PUT  | `/api/definitions/{code}` | 保存草稿(就地更新或新建草稿版本) |
| POST | `/api/definitions/{code}/publish` | 发布(校验失败 → 422 + issues;响应含版本判定全貌 triggered_rules/identical_to) |
| POST | `/api/definitions/{code}/verdict` | **版本判定预演**(只判定不落库:下一版号/破坏性规则/幂等去重;编辑期看后果) |
| POST | `/api/validate` | 设计时校验(不落库;`?deploy=true` 追加部署期校验预演) |
| POST | `/api/dry-run` | 路由预演(样例变量走一遍图;等待节点支持假设:消息到达/超时/两面都试) |
| POST | `/api/formula/preview` | CEL 公式试算(样例值) |
| GET  | `/api/catalog` | 表达式词汇目录(保留词/函数,含位点;条件编辑器点选数据源) |
| POST | `/api/definitions/{code}/diff` | 语义 diff(草稿 vs 最新发布) |
| POST | `/api/definitions/{code}/simulate` | **整图模拟**(body 可带 spec/variables/controls/`start_user`;`?major=&revision=` 模拟已发布版本;零副作用) |
| GET  | `/api/definitions/{code}/versions` | 已发布版本列表(新→旧) |
| GET  | `/api/definitions/{code}/versions/{major}` | 按版本取已发布 spec(`?revision=`;只读模式的数据前提) |
| GET  | `/api/handlers` | 已注册 handler 名录(服务任务动作下拉数据源) |
| GET  | `/api/directory/summary` | 组织目录只读摘要(`PROCEDO_ORG=org.yaml` 装配;未配置降级) |
| GET  | `/api/definitions/{code}/scenario` | 读场景文件（`<code>.scenario.json`，与定义同目录；没有则 404） |
| PUT  | `/api/definitions/{code}/scenario` | 写场景文件（校验脚本形状后原子落盘，进 git） |
| DELETE | `/api/definitions/{code}/scenario` | 删除场景文件 |
| POST | `/api/definitions/{code}/scenarios/run` | 直跑脚本（`{script, spec?}`，零副作用；CI/临时验证口） |
| GET  | `/api/forms` | **表单清单**（`<forms_dir>/*.json`；坏文件如实列出 valid=false） |
| GET  | `/api/forms/{code}` | 表单文档全量记录（草稿 + 已发布 + 版本历史 + 数据项 + 运行时产物 compiled） |
| GET  | `/api/forms/{code}/runtime` | **运行时表单产物**（`compiled.input` + `compiled.form_layout` + 诊断；宿主把 input/form_layout 交给 PUIForm 渲染；无 compiled → 404 提示先保存） |
| GET  | `/api/models` | **业务模型清单**（`<models_dir>/*.json`；字段数/流程数/坏文件如实列出） |
| GET  | `/api/models/{code}` | 模型记录（名称/说明/字段 fields/挂靠流程 flows） |
| PUT  | `/api/models/{code}` | 保存模型（字段编码合法标识符且模型内唯一；code 一致；原子写） |
| DELETE | `/api/models/{code}` | 删除模型 |
| PUT  | `/api/forms/{code}` | 保存表单（新建/覆盖同一操作；code 与文件名一致性 + 文档形状检查；原子写） |
| DELETE | `/api/forms/{code}` | 删除表单 |

表单目录解析（`resolve_forms_dir`）与草稿同构：显式 `forms_dir` > `<definitions_dir>/forms/` >
文件库同级 `.forms` > 每实例临时目录。

## 表单设计器（form/ 子树）

迁移自 procedo 表单设计器 React 重写版（纯前端版→服务端持久化版），能力清单：

- **基础控件 + 布局控件**（控件面板白名单，`spec/index.ts::BASIC_PALETTE_TYPES`）：
  - 基础控件：单行文本、长文本、日期、数值、单选框、复选框、下拉单选框、逻辑、附件、
    超链接、下拉多选框、电话、时间；
  - 布局控件：分组标题、子表、描述说明、分割线、容器、标签页；
  - 4 个示例插件（扩展控件机制见 `src/form/features/form-designer/plugins/`）；
    控件可拖进容器、标签页各页、子表列。
  原版导出的 46 种控件里，地图定位/图片/手写签名/选人/关联表单/计算公式/关联查询/单据号/
  按钮/OCR/电子签章/AI/系统字段/网页嵌入等只有占位壳子、运行时没实现，面板不再提供；
  `spec/form-palette.json` 保持导出资产原样，旧表单里已有的这些控件仍按原逻辑渲染/编辑。
- **属性面板**由导出的描述符驱动（`src/form/spec/`，来自原版资产，勿手改）；
  显示/必填/只读/校验沿用原版条件字符串（`[数据项] 操作符 值`,`&&`/`||` 连接）。
- **数据项面板合并绑定流程的变量**：表单绑定流程后（新建时选,或经流程节点
  `properties.form` 引用),左侧数据项列出该流程 `variables` 的映射(文本/数字/是否/多选),
  标「流程变量」只读;拖入即成绑定控件——**表单字段与流程变量同名**,连线条件/取人公式
  直接引用。控件画出来但还没保存的数据项按 pending 顶上来,保存表单时一并落盘。
- **表单 DSL**:工具栏「查看 DSL」导出/导入(诊断式,往返字节等价有单测);「发布」把草稿
  编译成 DSL 存版本记录(`compileSheet`,发布物是声明不是代码)。
- **自定义 CSS**:表单级/控件级各一段,选择器自动改写到该表单作用域(`scopeCss`)。
- **可交互预览**:预览与发布走同一条编译路径(`roundTripDoc`),看到的即发布的。
- **运行时产物**(`runtime/compileForm.ts`,纯函数):表单文档 → `input`(JSON Schema)+
  `form_layout` v1(ui-system-design §6,PUIForm 渲染)。保存/发布时随记录落盘
  `compiled` 字段;无对应 widget 的控件(多选/关联表单…)不进产物并产诊断——
  「查看 DSL → 运行时产物」页签可实时看编译结果与诊断。宿主经
  `GET /api/forms/{code}/runtime` 取用(参考实现 `examples/todo_center` 的
  `/api/form-model` 已接:绑定本流程的表单有产物就用它,没有回退硬编码表单)。
- **字段写回流程变量**(`SyncFlowButton` + `runtime/flowSync.ts`):表单里新加的业务字段
  (流程 `variables` 里还没有的)在头部出现「同步 N 字段 → 流程变量」;确认后写回流程定义
  (文件模式 PUT `/api/files`、托管模式 PUT `/api/definitions`),类型由 Schema 推
  (string/number/boolean/list/object),写完即变只读「流程变量」。
- **版本历史**(`VersionsDrawer`):每次「发布」追加的快照列表——只读预览(走 `roundTripDoc`
  + `RuntimeForm`,和发布物同一条编译路径)与「恢复为草稿」(历史行不动,恢复后还能撤销)。
  「发布」改为确认弹窗,可填版本备注(≤100 字),备注随快照落进 `history[].remarks` 并在
  版本历史列表显示。

持久化(替代原 IndexedDB):`src/form/data/workspaceStore.ts` 以 `/api/forms` 为事实源,
对组件暴露与原版相同的 Workspace 接口;绑定流程的变量经 `fetchFlowSpec` 取(文件模式
`/api/files`、托管模式 `/api/definitions` 双形态自适应)。

流程侧入口:节点属性面板的「发起表单 / 任务表单」卡(`FormBindingCard`)——绑定存进
节点 `properties.form`(FlowNode 扩展字段,引擎零改动),「设计表单」按钮直接跳到表单模式
打开该表单,返回后流程画布原样保留。

## 源码嵌入(`@procedo/designer`)

设计器可构建为可嵌入包(`npm run build:lib` → `dist-lib/`):ESM 单文件 + CSS,
宿主三行代码嵌入只读审计视图——

```html
<link rel="stylesheet" href="/designer-lib/procedo-designer.css">
<div id="audit" style="height:100vh"></div>
<script type="module">
  import { mountProcedoDesigner } from '/designer-lib/procedo-designer.es.js'
  mountProcedoDesigner('#audit', { apiBase: '', mode: 'readonly', definitionCode: 'leave' })
</script>
```

- 配置面:`apiBase` / `mode: 'edit' | 'readonly'`(缺省 readonly:
  画布不可编辑、调色板/属性面板/保存/发布隐藏,保留试运行与场景) /
  `definitionCode`(深链直开)。
  **`apiBase` 是 `/api` 之前的前缀**——`api.ts` 里每个请求 URL 自带 `/api/...`：
  同域根路径留空 `''`；宿主把设计器 API 挂在子路径（或 `app.mount('/designer', designer_app)`）
  时传 `'/designer'`（实际请求 `/designer/api/...`）。传 `'/api'` 会拼成 `/api/api/...`，
  `configureDesigner` 会对这种误写打 console.warn。每次配置都从缺省值复位，不沿用上次挂载的配置。
- 宿主子应用挂载（不污染宿主 state / 错误映射 / 路由）：

  ```python
  from fastapi import FastAPI
  from examples.web.app import create_designer_app   # 或 register_designer_routes(designer_app, engine, ...)

  designer_app: FastAPI = create_designer_app(engine, definitions_dir=...)  # 独立子 FastAPI
  app.mount('/designer', designer_app)                                       # 设计器 API → /designer/api/...
  app.mount('/designer-lib', StaticFiles(directory=lib_dir))                 # 前端产物目录显式传入
  # 页面：mountProcedoDesigner(el, { apiBase: '/designer', mode: 'readonly', definitionCode })
  ```

  `readonly` 是 UI 模式，不是鉴权——设计器 API 的写端点由宿主网关注入凭证与拦截。
- 单进程 demo：`PROCEDO_DESIGNER_LIB=./designer/dist-lib` 时 `examples.web.app:create_app`
  显式挂载该目录到 `/designer-lib` 并提供 `/designer-demo?code=xxx` 嵌入示例页（不设则自动跳过，
  不猜路径）。
- 契约纪律:扩展消费的 `/api` 面由 `tests/test_web_api_surface.py` 冻结(增删=显式动作)。

## 目录

```
designer/
├── src/
│   ├── api.ts               # fetch 封装(request 导出给表单子树复用)
│   ├── store.ts             # zustand:Spec 状态 + 历史(undo/redo)+ 手动保存(dirty 标记)/校验防抖
│   ├── shellStore.ts        # 统一外壳:流程/表单双模式切换(无 router,双面板常驻隐藏)
│   ├── FormMode.tsx         # 表单模式:表单列表(FormHome)+ 设计器挂载点 + 新建(可绑流程)
│   ├── adapter.ts           # Spec → React Flow 元素派生(带内容签名缓存,未变元素不重渲染) + 条件摘要
│   ├── edgeInsert.ts        # 「节点插入连线中间」几何判定(smoothstep 路径采样找最近线)
│   ├── types.ts             # 与 pydantic 模型同构的类型
│   ├── App.tsx              # 统一外壳入口(模式条 + 双面板;readonly 只出流程面板)
│   ├── main.tsx / index.css # 入口与样式(流程侧;外壳样式同文件尾部)
│   ├── components/          # 流程设计器组件(见下)
│   │   ├── EmptyState.tsx          # 空态:打开/拖入入口
│   │   ├── OpenDialog.tsx          # 打开流程:目录/库里的定义 + 新建 + 本地文件(拖入/粘贴)
│   │   ├── Canvas.tsx              # 画布(受控渲染)
│   │   ├── FlowNodes.tsx           # 自定义节点(矩形/圆/菱形)+ 连线(点击连线/条件标签)
│   │   ├── Palette.tsx             # registry 驱动调色板
│   │   ├── RightPanel.tsx          # 属性 / Spec JSON / 校验 三 Tab
│   │   ├── FormBindingCard.tsx     # start/user_task 的表单绑定卡(properties.form)
│   │   ├── SchemaForm.tsx          # JSON Schema 递归表单
│   │   ├── Topbar.tsx              # 生命周期状态 + 发布入口
│   │   ├── PublishDialog.tsx       # 发布确认(错误拦截/警告提示)
│   │   ├── DryRunDialog.tsx        # 试运行:路由预演 + 完整模拟(控制面四键)
│   │   ├── ScenarioDialog.tsx      # 场景回归:只读运行(<code>.scenario.json)
│   │   ├── ConnectMenu.tsx         # 拖线到空白处的快捷新建菜单
│   │   └── DevErrorBoundary.tsx    # 开发期错误边界
│   └── form/                # 表单设计器子树(自 procedo 重写版迁移;'@' 别名指向这里)
│       ├── app/             # i18n(zh-CN)+ 外壳文案
│       ├── assets/          # 图标字体(aufontAll)
│       ├── spec/            # 控件注册表/属性描述符/调色板/枚举(导出资产,勿手改)
│       ├── ui/              # 属性面板引擎(描述符 → 输入组件,弹窗宿主)
│       ├── data/            # api(/api/forms 客户端 + fetchFlowSpec)+ workspaceStore(服务端事实源)
│       ├── dataItems/       # 数据项属性弹窗(流程变量项只读)
│       └── features/
│           ├── history.ts   # immer patches 撤销重做
│           └── form-designer/
│               ├── model/   # store、布局操作、条件解析、规则求值、主题、controlMeta
│               ├── canvas/  # 栅格、拖放、控件设计态、容器;runtime/ 可交互预览
│               ├── editors/ # 属性弹窗编辑器(选项集/条件/公式/正则/单据号/页签)
│               ├── panels/  # 左侧控件面板、右侧属性面板
│               ├── runtime/ # 运行时产物 compileForm + 字段写回 flowSync
│               ├── dsl/     # DSL 导出/导入/迁移/发布物编译(published)
│               ├── styles/  # 自定义 CSS 作用域改写(scopeCss)+ 样式面板
│               └── plugins/ # 控件插件注册表 + 4 个示例插件
```
