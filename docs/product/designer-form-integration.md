# 表单设计器并入流程设计器（设计稿与落地实录）

> **阅读说明（2027-01-02 对照代码补注）**：本文按批次实录了从「双模式」一路改到「三模式、模型驱动」的过程，
> **中间批次的结论常被后面的批次推翻**（例如第三批改的「表单同步字段回流程 `SyncFlowButton` / `flowSync.ts`」
> 在第八批「模型驱动层级修正」中已**删除**，按钮、模块和测试都已不在仓库里）。读本文请先看下面这张最终状态表，
> 再按需回看各批的决策理由；正文保留原始记录，不逐段涂改历史。

### 当前最终状态速览（对照 2027-01-02 代码）

| 方面 | 现行代码事实 |
|---|---|
| 设计器模式与顺序 | **模型设计 ｜ 流程设计 ｜ 表单设计** 三模式（顶部模式条切换，不是早期双模式；README 或早期小节里写「双模式」指当时的中间态） |
| 模型与字段流向 | 模型（业务对象）是字段定义源头；表单属于模型（新建表单必选模型）、流程挂模型（归属存模型记录 `flows` 数组）。字段只从**模型 → 表单和流程**单向流：挂模型即同步流程字段（只读 chips + 打开自动对账），流程设置里无手写变量编辑器（未挂模型的旧流程才保留手写） |
| 已删除的中间产物 | `SyncFlowButton`、`flowSync.ts` 及其测试、`appendFlowVariables`、`refreshFlowVars`（均在第八批删除）；运行时目录 `designer/src/form/features/form-designer/runtime/` 下现只有 `compileForm.ts` |
| 表单绑定与编译 | 节点 `properties.form` 绑表单（内核零改动）；`compileForm` 产 `input` + `form_layout` v1 存进表单记录 `compiled`；`GET /api/forms/{code}/runtime` 下发（无 `compiled` 返回 404） |
| 编译映射细节 | 单选/下拉统一落 `select`（PUIForm 词表有 `radio` 但无渲染分支）；无对应 widget 的控件跳过并产诊断；字段级必填（静态公式为 `'true'`）与控件必填合并进 `input.required`（条件必填只告警不进 `required`）；默认值控件优先、回落模型字段默认值；`span` 取 `options.span` |
| 模型变更级联 | 模型字段新增/删除/改必填后，前端 `workspaceStore` 的 `recompileModelForms` 重算该模型下所有表单的 `compiled` 并经后端 `PUT /api/forms/{code}` 落盘；后端 `model_routes.py` 本身只校验保存模型 JSON，不重算表单 |
| 控件面板范围 | 左侧面板 = `BASIC_PALETTE_TYPES` **19 个内置项**（13 基础 + 6 布局）+ `PalettePanel` 从插件注册表合并的 `demoPlugins` **4 个示例插件**；未使用字段单击直接加到画布末尾、已使用单击选中画布控件 |
| 版本历史与发布备注 | 发布弹窗可填备注（≤100 字，写进 `history[].remarks`）；`VersionsDrawer` 支持列历史快照、只读预览与「恢复为草稿」（写回草稿并重算 `compiled`，历史行不动） |
| 术语与样式 | 界面统一叫「字段」（由 `terminology.ts` 的 `relabel` 在界面层替换、spec 导出资产不动）；必填在模型字段表用 Switch 一键开关（系统字段不开关）；刷新恢复打开对象靠 `src/sessionMemory.ts`（localStorage）。两条 CSS 铁律：`index.css` 最先 import、`margin/padding` 归零仅限 `.procedo-designer.designer` 子树；antd token 对齐品牌蓝 `#1456f0` 与 UI 规范 |
| 运行时消费差异 | `examples/todo_center` 的发起 `/api/form-model` 与实例详情接口都消费 `compiled`；脚手架模板 `app/main.py` 仅 `/api/form-model`（含 `?node=` 精确绑定规则）消费 `compiled`，实例详情接口仍用宿主默认表单字段 |

> 2027-01-01 初稿。把表单设计器（React 重写版）整体迁进本仓库 `designer/`，与既有流程设计器合成一个设计器（最初两模式，后扩为三模式）。
> 本文记「为什么这么做、边界在哪」；日常操作说明以 `designer/README.md` 和 `docs/manual/13-surrounding-assets.md` 为准。

## 1. 要解决什么问题

流程设计器只管图：节点、连线、变量。但审批类流程真正「用起来」还差两块：

1. **任务长什么样没人管**。发起页、办理页的字段与排版，目前是宿主（如 todo_center）
   手写 `input` + `form_layout`（ui-system-design §6 的表单双层模型）——每接一个流程都要
   重写一遍页面。
2. **字段没有可視化的家**。流程变量是一行行名字和类型，业务人员看不懂，也没法在一个
   地方同时看到「这个流程收哪些字段、字段长什么样、谁在哪些环节填」。

把表单设计器拿过来，就是给字段一个可视化的家，并让流程和表单在同一个工具里互相指得到。

## 2. 关键决定（拍板与理由）

### D1 整体迁移，不重写

表单设计器那边已经打磨得很完整：46 种控件、嵌套布局、属性描述符驱动的面板、条件规则、
可交互预览、自定义 CSS、控件插件、表单 DSL（发布物＝编译出的 DSL 文本）。重写等于把这
些全部重新做一遍。**决定：整棵子树搬进来**（约 1 万行 + 数据资产），只动「存储」和
「页面骨架」两处与宿主环境的接缝。

### D2 存储从浏览器 IndexedDB 换成服务端文件

原版数据存浏览器 IndexedDB，导入导出靠手工 JSON。本仓库的纪律是**文件即事实源**（定义、
场景脚本都如此）。**决定：表单文档落 `<definitions_dir>/forms/<code>.json`**，走与草稿、
场景文件同一套安全边界（路径穿越拒绝、原子写、坏文件如实列出），新增 `/api/forms` 四个
端点（list/get/put/delete）。托管形态（没配定义目录）落库旁 `.forms` 或临时目录，与
`resolve_drafts_dir` 同构（`resolve_forms_dir`）。

代价与后果：表单跟流程定义一样进 git、可 review、可回滚；换一台机器不再是「数据在
浏览器里」。

### D3 流程引用表单＝节点扩展字段，内核零改动

怎么让流程节点指向一张表单？两个选项：

- **A. 内核加 `form` 字段**：引擎要认识表单、做部署期引用校验——内核被迫知道「表单」
  这个非引擎语义。
- **B. 存进既有扩展字段 `properties`**：`FlowNode.properties` 是引擎声明的自由字典，随
  Spec 往返无损；「读这个键去渲染表单」是宿主的事。

**决定：B**。绑定写 `node.properties.form = <表单code>`；设计器在 start / user_task 的
属性面板给一张绑定卡（下拉选已有表单 / 一键新建绑定 / 跳去设计），引擎与校验器完全
无感。将来若要部署期校验「引用的表单存在」，那是宿主/设计器层面的一条规则，不必动内核。

### D4 「结合」的核心：表单的数据项面板合并流程变量

单是把两个设计器放进一个壳里只是省了一次切换。真正的结合点是**字段同源**：

- 表单绑定流程后（新建时选，或经节点绑定卡创建），左侧数据项面板在自有数据项之外，
  列出该流程 `variables` 的映射（文本→单行、数字→数值、布尔→逻辑、列表→多选、
  对象→长文本），标「流程变量」且只读——改字段定义回流程设计器改。
- 把变量拖进画布即成绑定控件；画布上新拖控件产生的 pending 数据项，保存表单时一并
  写进表单文档。
- 效果：**表单字段与流程变量同名**。连线条件 `amount > 5000`、取人公式、todo_center
  渲染的 `input`，引用的是同一套字段名——设计表单时看得到，写条件时点得到，运行时
  校验的是同一个世界。

### D5 外壳是状态不是路由

原版应用靠 react-router 组织页面；但本设计器要以 npm 包形态嵌进宿主页面（embed.tsx），
BrowserRouter 会跟宿主路由打架。**决定：不引 router**——模式（流程/表单）是一行
zustand 状态；两个面板都保持挂载、切走时 CSS 隐藏，流程画布的缩放/撤销历史与表单草稿
互不丢失；全局键盘按当前模式分发。只读审计嵌入（readonly）不出表单模式。

### D6 依赖取舍

随迁移进 `designer/package.json`：antd、@ant-design/icons、@dnd-kit/\*、immer、i18next、
react-i18next、dayjs（antd 伴生）。**不引**：react-router（见 D5）、idb-keyval（存储换掉了）、
html-to-image（只属原流程画布，未迁）。表单子树沿用 zustand（与流程侧同版本 v5）。
测试设施 vitest + jsdom + testing-library 随迁，原版 211 个单元测试原样保留并全绿。

## 3. 边界（本批不做的）

- ~~**todo_center / PUIForm 渲染表单设计器的产物**~~ → **同日第二批已落地（见 §5）**。
- **节点级任务表单（user_task 的办理表单）**：本批只接了发起表单（`/api/form-model`）；
  待办详情/办理页仍是参考实现自带的固定表单，「按当前节点 `properties.form` 切任务表单」
  留待下批。
- **表单版本历史的 UI**：发布 DSL 已存进版本记录，但没有版本列表/回滚页面（原版也没有）。
- **多语言**：原版 en/zh-TW 语言包在（spec/i18n），但资产是中文求值导出的，多语言要
  重做导出——沿用原版的「暂不做」结论。
- **scaffold 模板**：模板的 `form-model` 仍走自己的 `form_layout_store`（ui-system-design §7.3）；
  把「设计器表单产物」接进模板留待下批（参考实现 examples/todo_center 已先接）。

## 4. 验收记录（2027-01-01）

- 表单子树单元测试 **211/211 全绿**（vitest，原版用例原样迁移）；`tsc -b` 零错误；
  `npm run build` 与 `npm run build:lib` 通过。
- Python 侧新增 `examples/web/tests/test_web_forms.py` **8 例全绿**（清单/回读/code 一致性/
  形状拒绝/穿越拒绝/删除/坏文件/无目录形态）；五道门全绿（ruff check / format / mypy /
  lint-imports / 全量 pytest）。
- 端到端冒烟（临时定义目录 + vite dev + Playwright）：双模式外壳切换；新建表单绑定
  expense_claim → 数据项面板出现流程变量（报销金额/报销事由）；点选添加控件、属性面板
  编辑、保存落 `<definitions_dir>/forms/<code>.json`；流程画布 start 节点绑定卡选表单 →
  保存后 `properties.form` 回写流程 JSON；「设计表单」按钮从流程跳进表单设计器，返回后
  流程画布状态原样。

## 5. 运行时产物：表单设计器 → PUIForm（第二批，2027-01-01 同日落地）

第一批解决了「表单有地方画」，这一批解决「画出来的表单运行时真的能渲染」。

### 5.1 编译层：`SheetContent` → `input` + `form_layout` v1

`designer/src/form/features/form-designer/runtime/compileForm.ts` 是纯函数（无时间戳，
同一份文档任何时候编译出的字节相同）。目标契约就是 ui-system-design §6 的
`input`（JSON Schema 2020-12）+ `form_layout` v1，渲染器是脚手架/参考实现共用的
`static/pui/form.js`（PUIForm）——不另造一套运行时。

映射口径（按 PUIForm 封闭词表，`WIDGETS` 11 个）：

| 画布控件 | JSON Schema | widget |
|---|---|---|
| 单行文本 / 电话 / 超链接 / 时间 | string | input |
| 长文本 | string | textarea |
| 日期 | string + format date | date |
| 数值 / 评分 | number | number |
| 逻辑 | boolean | switch |
| 单选 / 下拉 | string + enum | **select**（不是 radio：PUIForm 词表里有 radio 但没有渲染分支，会退化成纯文本框；select 有选项、取值回读闭环） |
| 附件 | array + format file | file |
| 人员单选 / 部门单选 | string | user |
| 子表 | array`<object>`（列控件 → properties；数值列 number，其余 string） | subtable |
| 金额扩展插件 | number | amount |
| 系统控件（单据号/创建人/时间戳……）与纯展示/布局控件 | 不进 input（静默跳过） | — |
| 多选 / 关联表单 / 图片 / 地址 / 公式等没有对应 widget 的业务控件 | **跳过并产诊断**（不猜不硬凑） | — |

其它规则：
- 字段名 = 控件绑定的数据项编码（与流程变量同名——D4 的延续）；标题取 `options.name`。
- `requiredFormula` 只认静态 `'true'` 进 `input.required`；条件必填如实告警
  （`conditional-required`），不猜测求值。
- `span` 取控件 `options.span`（24 栅格）；缺省回落 PUIForm 的 defaultSpan
  （textarea/subtable 24，其余 12）。
- 选项取 `optionsSet.custom`（value + 显示名 → `enum` + `fields.props.options`）；
  数据字典/业务模型依赖后端 → 字段照出、下拉为空并告警 `options-unresolved`。
- 嵌套容器 / 标签页按画布顺序拍平；分组标题控件切成 `sections`；同数据项重复绑定
  → 后者跳过并告警 `duplicate-field`。
- 诊断（`diagnostics`）只有 `warning`/`error` 两级，随产物一起存、一起下发。

### 5.2 存下来 + 发出去

- 表单记录多一个 `compiled` 字段：前端保存草稿/发布时现算（`workspaceStore` 的
  `saveSheetDraft` / `publishSheet` 里调 `compileForm`）；`form_routes.py` 的
  `_RECORD_KEYS` 放行并校验形状（缺 input/form_layout/diagnostics → 422）。
- `GET /api/forms/{code}/runtime` → `{code, input, form_layout, diagnostics}`（记录
  `compiled` 的直接投影；没有 compiled → 404 并提示「在设计器里保存一次即生成」）。
- 设计器「查看 DSL」抽屉加「运行时产物」页签：实时编译预览 + 诊断列表（和保存时写进
  记录的同一个纯函数——所见即所存）。

### 5.3 待办中心消费（`examples/todo_center`）

`/api/form-model` 现在先找「绑定本流程（`flow_code` 匹配）、带 `compiled`、`updated_at`
最新」的表单记录，有就下发它的 `input + form_layout`；没有就回退参考实现自带的
硬编码表单（旧行为与旧测试不动）。表单目录解析与设计器子应用同源
（`examples.web.form_routes.resolve_forms_dir`：引擎库是文件时落库旁 `.forms`）；
内存库/拷出宿主没有 examples.web 时按「未绑定」回退，不猜路径。

### 5.4 验收（第二批）

- vitest **224/224**（原 211 + 编译层 13 例）；`tsc -b` 零错；`npm run build` /
  `build:lib` 通过。
- Python：`examples/web/tests/test_web_forms.py` 8→11 例（/runtime 投影、无 compiled 404、
  compiled 形状 422）；契约冻结清单 +1 端点（`GET /api/forms/{code}/runtime`）；
  新增 `tests/test_todo_center_designed_form.py` 3 例（无绑定回退 / 绑定生效 /
  只认匹配且最新）。；五道门全绿（隔离树 HEAD+本批）。
- 冒烟实测（8911 后端 + vite + Playwright）：打开既有表单加一个数值控件 → 保存 →
  `/api/forms/{code}/runtime` 返回三字段的 input + form_layout（widget/span/placeholder
  正确）；「查看 DSL → 运行时产物」页签渲染 compiled JSON。

## 6. 表单 ↔ 流程闭环：字段写回 / 版本历史 / 模板接产物（第三批，2027-01-01）

### 6.1 表单字段 → 流程变量（反向同步）

单向（流程变量 → 表单数据项）在第一批就有；这一批补上反向：设计表单时新加的业务字段
（绑了数据项但流程 `variables` 里还没有）在表单设计器头部出现「同步 N 字段 → 流程变量」
按钮（`SyncFlowButton`，只在绑定流程且确有缺的字段时出现）。点击后确认弹窗列出将追加的
`name（label，type）`，确认即写回流程定义：

- 文件模式：`/api/files` 取 → 合并 `variables` → `PUT /api/files/{file}`（同一套校验与
  原子写，保存后流程画布重新打开即可在条件/取人公式里点到新变量）；
- 托管模式：`GET /api/definitions/{code}` → `PUT /api/definitions/{code}` 存草稿。
- 类型映射（`runtime/flowSync.ts`）：`string→string`、`number→number`、`boolean→boolean`、
  `array→list`、`object→object`；已有同名变量不重复追加；不是 CEL 标识符的字段名
  （字母/下划线开头，其余字母数字下划线）跳过并在弹窗里点名。
- 写回后前端 `refreshFlowVars` 重拉流程变量 → 数据项面板立刻变成只读「流程变量」、
  同步按钮消失（缺的已补齐）。

### 6.2 版本历史（发布快照列表 / 预览 / 恢复为草稿）

`VersionsDrawer`（头部「版本历史 (N)」按钮）：
- 列表：每次发布追加的版本（vN、时间、控件数、备注）；
- 「预览」：用发布快照走 `roundTripDoc` + `RuntimeForm` 只读渲染（和发布物同一条编译路径）；
- 「恢复为草稿」：`workspaceStore.restoreSheetVersion` 把该版本内容写回草稿并重算
  `compiled`，设计器 `load` 换文档（**历史行原样保留**，恢复后可 Ctrl+Z 再撤销草稿改动）。

### 6.3 模板（scaffold python-fastapi）接设计器表单产物

模板 `app/main.py` 的 `GET /api/form-model` 现在多一个可选 `node=<code>` 参数，解析顺序：
1. 节点绑定的表单：`flows/<code>.json` 里该节点（不带 node 取 `start`）的
   `properties.form` → 到表单目录取该 code 的记录 → `compiled` 存在即下发
   `compiled.input + compiled.form_layout`；
2. 不带 node 且 start 没有绑定：按 `flow_code` 匹配最新一张带 `compiled` 的表单
   （兼容旧式流程/没连绑定卡的情形）；
3. 都没有 / `?node=` 的节点没有绑定：**回退宿主表单**（`_claim_form_input()` +
   `form_layout_store`），任务表单不模糊兜底。
表单目录候选：`flows/forms/`（设计器 definitions_dir 配成 flows 目录时）或库旁 `.forms/`。
模板 `manifest.json` 版本 6→7；宿主业务字段（`reason` 等）与业务校验口径仍归模板 main.py
（设计器表单产物接管字段与排版）。

### 6.5 收尾（第四批，同日）

- **发布备注**：设计器「发布」改为确认弹窗（可填版本备注，最多 100 字）——备注随版本快照存进
  `history[].remarks`，版本历史列表直接显示。发布动作本身仍走 `persistDesigner` + `publishSheet`。
- **todo_center 详情页接设计器表单产物**：`/api/instance-detail/{id}` 在 flow 绑定表单有
  `compiled` 时，`input` 沿用 `compiled.input` 并补宿主业务字段 `reject_reason`
  （「上次驳回理由」的回显是宿主契约，不要求设计器表单画这一列；PUIForm 把不在 sections 里
  的字段归入「其他信息」组），`form_layout` 用 `compiled.form_layout`；无产物回退硬编码
  `DETAIL_FORM_INPUT/DETAIL_LAYOUT`（旧行为不变）。配合发起页同一张表单——设计一张含
  `amount`/`reason` 字段（从流程变量拖入）的表单，待办中心发起页与详情页都渲染它。

### 6.4 验收（第三批）

- 设计器 vitest **227/227**（+flowSync 3 例）；`tsc -b` 零错；build / build:lib 通过。
- 模板侧：`tests/test_pui_base.py` 新增生成项目用例（`?node=` 任务表单、start 绑定发起表单、
  任务节点无绑定回退宿主表单），该文件 7/7；scaffold/todo_center 相关守卫 61 绿。
- 端到端冒烟（8911 后端 + vite + Playwright）：
  ① 绑定流程的表单里点「同步 3 字段 → 流程变量」→ 确认 → 流程 JSON 追加 3 个变量
  （类型/label 正确）→ 按钮消失；
  ② 发布 v1、加控件后再发布 v2 → 「版本历史 (2)」列表（v2 4 控件 / v1 3 控件）→ 预览 v1
  渲染当时的 3 个控件 → 恢复 v1 为草稿 → 画布回到 3 控件且状态已保存。
- 第四批：`tests/test_todo_center_designed_form.py` 3→5 例（详情页用 compiled 并回显
  reject_reason / 无产物回退详情硬编码）；设计器 vitest 227、tsc 零错、build / build:lib 通过；
  发布备注弹窗真机走查。

## 7. 模型驱动：模型（字段）设计作为表单与流程的底座（第五批，2027-01-01）

### 7.1 为什么补这一层

前四批把表单设计器搬进来、接上运行时与流程变量，但字段定义散在三处：表单自己的
`data_items`、流程 `variables`、跨表单靠「同步」互相追——**没有业务对象**。业务上讲不通：
同一张单据的「发起表单」和「审批表单」应该共享一套字段；流程跑的是同一个业务对象的数据；
改字段的默认值/必填不该在每张表单上各改一遍。对齐飞书 aPaaS（数据表=模型）与
业务模型（字段 → 数据项 / 表单 / 流程）的行业口径，补上**模型（业务对象）设计**这一层：

```
模型（业务对象） expense 费用报销单
 ├── 字段（数据项） 字段定义一次：编码/名称/类型/默认值/必填/校验规则
 │     └── 系统字段（单据号/创建人/创建时间/修改时间，isSystem 不可删）
 ├── 表单：属于模型的表单（发起表单 / 审批表单…… 共用模型字段）
 └── 流程：挂在模型上的流程（模型字段可同步成流程变量）
```

模式条三个页签按 **模型设计 → 流程设计 → 表单设计** 排（底座在前）。

### 7.2 数据与接口

- **`/api/models` CRUD**（`examples/web/model_routes.py`）：模型记录
  `{code, name, description, fields:[DataItem…], flows:[flow_code…], created_at, updated_at}`，
  落 `<definitions_dir>/models/<code>.json`（`resolve_models_dir` 与 forms/drafts 同构）；
  字段编码合法标识符且模型内唯一（同步成流程变量后要能当 CEL 标识符）；契约清单 +4。
- **表单归模型**：表单记录加 `model_code`（`form_routes._RECORD_KEYS` 放行并校验）；
  `schemaCodeOf(record) = model_code || flow_code || code`（旧数据兼容）。表单记录的
  `data_items` 对模型表单不再使用——**字段写进模型**（`upsertDataItems(schemaCode)` 路由到
  模型 PUT）；画布上拖出的新控件（pending 数据项）保存时进模型。
- **流程挂模型**：`ProcessDefinition` 根字段 `extra="forbid"` 写不进模型引用——归属存在
  模型记录的 `flows` 数组（模型是所有者，流程码进数组）；流程设置面板选择/解绑。
- **运行时消费不变**：`compiled` 产物、`/api/forms/{code}/runtime`、`properties.form`、
  todo_center / 模板的 form-model 全照旧（表单文档本身没变，只是字段定义来自模型）。

### 7.3 模型设计模式 UI（参考飞书 aPaaS）

- **模型列表**：名称/编码/字段数/表单数/流程数/更新时间；新建（名称+编码可选+说明）、
  删除（有表单引用时警示）。
- **模型详情**：回列表 + 名称/编码/编辑 + 说明与计数 tag；**字段表**（名称[必填*][系统]、
  编码、类型 Tag、必填、默认值、属性/删除；系统字段可编辑属性不可删）；**新建字段**
  （名称/编码/类型，默认值/规则走「属性」弹窗 DataItemPropertiesModal → 写回模型）；
  **关联表单**（属于模型的表单列表 + 设计表单 + 新建表单）；**关联流程**（挂在模型上的
  流程 + 去流程设计 + 解绑）。
- **表单**：新建表单必选所属模型（选填绑定流程）；数据项面板列模型字段（拖入即绑定、控件
  id = 字段编码）；表单列表加「所属模型」列（可点跳模型）。
- **流程**：流程设置加「业务模型」区块——挂/换/解绑模型，模型字段与流程变量比对后给
  「同步 N 个模型字段 → 流程变量」（类型映射：数值→number、逻辑→boolean、
  附件/子表/复选/多选→list、其余 string；保存流程后写回定义）；节点绑定卡的「新建表单」
  自动归到流程挂的模型。

### 7.4 UI Review（本批同做）

对照问题清单（截图实测 1920 宽屏）拍板修复：

1. **品牌蓝统一**：antd 主色默认 #1677ff 与设计系统品牌深蓝 #1456F0 打架 → ConfigProvider
   token `colorPrimary/colorLink=#1456f0`、borderRadius 6；antd 控件与模式条、流程画布同色。
2. **antd 两字按钮自动插空格**（「刷 新」「保 存」「发 布」）→ `button={{ autoInsertSpace: false }}`。
3. **宽屏列表/详情无最大宽度**（名称列被拉巨宽）→ `.form-home > *` 限宽 1180 居中。
4. 细节：删除图标补 title；模型字段全部同步后有「已全部同步」提示；关联流程操作间距；
   表单列表「所属模型」标签可点进模型设计。

### 7.5 验收（第五批）

- Python：`examples/web/tests/test_web_models.py` 6 例 + `test_web_forms.py` +1（model_code
  放行/形状拒绝）+ 契约清单 +4 端点；示例 web 套件 100→107。
- 设计器 vitest 227、tsc 零错、build / build:lib 通过。
- 端到端冒烟（8911 后端 + vite + Playwright，定义目录用仓库 examples）：
  建模型「费用报销单」expense（4 系统字段）→ 新建字段 报销金额/amount(数值)、
  报销事由/reason(短文本) → 「新建表单（属于此模型）」→ 表单数据项面板列出 6 个模型字段 →
  控件面板加「日期」控件 → 保存 → 模型字段 +1（`datemyd4hwaodv1z` 写回模型）→
  流程 04 设置挂模型（模型 flows=[expense_claim]）→ 「同步 1 个模型字段 → 流程变量」→
  保存 → `04_expense_claim.json` variables 多一项。途中坐实并修掉后端 `model_code`
  未进 `_RECORD_KEYS` 白名单的 422（表单归模型必须放行）。

## 8. 可用性审查（第六批，2027-01-01）

按真实任务把三个模式走了一遍（playwright 实测 + 截图）：模型→字段→表单→流程挂模型→同步变量→
跨模式跳转。**修掉的问题**：

| # | 问题（现象） | 修法 |
|---|---|---|
| 1 | **未使用的字段单击没反应**：画布空态提示「从左侧单击或拖拽添加控件」，但字段行单击只对「已添加」生效（选中画布控件），未使用字段必须拖——用户点了以为坏了 | 未使用字段单击即按它新建绑定控件加到画布末尾（与控件面板一致）；已使用字段单击仍为选中画布上对应控件；行的 title 写明「单击添加到画布末尾，或拖到指定位置 / 单击选中画布上的控件」 |
| 2 | **术语混用**：模型设计里叫「字段」，表单设计器侧叫「数据项」（页签、搜索框、提示、删除确认弹窗） | 表单设计器侧统一叫「字段」：Palette 页签「字段」、搜索框「搜索字段」、`controlExists` / `markEmpty` / `pickItem` / `deleteConfirm` 等文案；模型字段与流程变量（旧口径表单）同住这个页签，流程变量行仍标「流程变量」徽标 |
| 3 | **页面身份不一致**：浏览器标题仍是「procedo · 流程设计器」，流程空态标题也只提流程 | 标题改「procedo · 设计器」；流程空态 h2 「procedo 设计器 · 流程设计」 |
| 4 | **流程空态上方一条空 topbar 白带**（未打开流程时 Topbar 渲染了空 header） | 编辑态无打开流程时 Topbar 不渲染（只读嵌入保留品牌条） |

**审查通过、无需改动的路径**（留档免得下批重复查）：三模式切换状态保留（画布缩放/撤销、
模型详情/表单编辑都在）；跨模式跳转——模型详情「设计表单 / 去流程设计」、流程节点绑定卡
「设计表单」、流程设置「模型设计」、表单列表「所属模型」标签；打开流程对话框（列表/新建校验/
本地文件拖入粘贴）；数据项属性弹窗（复用规则编辑器）；发布确认弹窗与版本历史（预览/恢复）；
「查看 DSL → 运行时产物」页签；业务模型区块（挂/换/解绑 + 同步 N 字段 + 全同步提示）；
表单/模型加载失败态（错误文案 + 重试）。

**遗留（同日二批已修，见 §10）**：
- ~~模型字段「必填」没有一键开关~~ → §10.1
- ~~控件属性文案里的「数据项」~~ → §10.3 术语覆盖层
- ~~浏览器刷新回到流程空态~~ → §10.4 刷新恢复（无 router 不变，用 localStorage 记位置）

## 9. 控件面板瘦身（2027-01-02）

原版导出的 46 种控件里，很多只有设计态占位壳子（地图定位/地址、图片、手写签名、人员/部门选人、
关联表单、计算公式、关联查询、单据号、按钮、OCR、电子签章、AI、系统字段、网页嵌入……），
运行时没有对应的实现。把左侧「控件」面板收敛为真正实现的基础控件 + 布局控件：

- **基础控件**：单行文本、长文本、日期、数值、单选框、复选框、下拉单选框、逻辑、附件、
  超链接、下拉多选框、电话、时间；
- **布局控件**：分组标题、子表、描述说明、分割线、容器、标签页；
- 扩展控件不变（4 个示例插件仍在「扩展控件」分组）。

实现口径：白名单 `BASIC_PALETTE_TYPES` 在 `designer/src/form/spec/index.ts`，`paletteGroups`
据此过滤分组（`spec/form-palette.json` 是导出资产保持原样）；旧表单里已有的非白名单控件
仍按原逻辑加载、渲染、编辑——只是面板不再提供新建。守卫
`designer/src/form/spec/palette.test.ts` 钉住面板清单与「假控件不进面板」。

## 10. 遗留修复批（第七批，2027-01-02）

### 10.1 模型字段「必填」一键开关

- 模型详情字段表「必填」列：静态必填一个 Switch 切换（写 `requiredFormula: 'true'` / 清掉），
  tooltip 说明条件必填去「属性 → 必填条件」配；系统字段不给开关（系统控件不进运行时产物）。
- 新建字段弹窗加「必填」勾选（`requiredFormula='true'` 一起落盘）。

### 10.2 模型字段级规则接通表单 / 运行时

字段在模型上配一次（必填/默认值/校验规则），所有用它的表单与运行产物都生效——**编译期合并，
不改写表单文档**：

- **运行时产物**：`compileForm(doc, schemaFields?)`——字段级 `requiredFormula` 静态 `'true'`
  与控件级取或进 `input.required`（字段级条件式只告警 `conditional-required` 不猜）；
  默认值控件级优先、没配回落字段 `defaultValue`。`workspaceStore` 保存/发布/恢复版本三处
  编译都传 `schemaFieldsFor(record)`（模型字段 + 旧口径表单数据项）；`DslDrawer` 实时编译同口径。
- **可交互预览**：`RuntimeForm` 收 `fields`（设计器预览传 `useSchemaDataItems`、版本历史预览按
  版本 schema 取）；`rules.ts` 加 `fieldRulesByControl`（控件 key → 字段级 required/verify 串）
  + `rulesOf(controls, values, fieldRequired?)` 或合并；`runtimeStore` 校验先用控件级校验
  规则、没配回落字段级 `verifyFormula`。模型上点必填 → 预览立刻红星 + 提交报「此项为必填项」。
- **级联重算（冒烟撞出的真缺陷）**：模型字段一变（开关/属性/删除），`recompileModelForms`
  立刻把该模型下所有表单的 `compiled` 重算并 PUT——否则改必填要等每张表单各自再保存一次
  运行时产物才更新。实测：模型开关 → 该表单 `/api/forms/{code}/runtime` 立刻
  `required: ['amount']`。

### 10.3 术语覆盖层

`ui/property/terminology.ts` 的 `relabel`：界面读取处把「数据项」字样替换成「字段」——
覆盖属性面板标签（描述符里的「绑定数据项编码」→「绑定字段编码」等）与弹窗标题，**spec 导出
资产原样不动**；另清 `FormulaEditor`（插入字段 / 公式错误文案）、demo 插件说明、
`compileForm` 两条诊断文案。

### 10.4 刷新恢复（上次所在模式 / 打开的对象）

`src/sessionMemory.ts`（localStorage 两把键 `procedo.designer.shell.v1` / `flow.v1`，读出的值
做形状校验，坏数据当没有；隐私模式写不进不拦）：
- **shell**：模式 + 打开的表单/模型 code（`shellStore` 初始化读、每次切换写）——刷新后模型
  详情 / 表单设计器直接回到原处；
- **flow**：`App` 订阅 `defInfo` 变化记引用（文件按 `fileName`、库按 `code`，本地文件不记），
  启动完成后重开；文件被删/模式变了静默落回空态。深链 `definitionCode` 优先；readonly 嵌入
  不参与恢复。实测：模型详情刷新回详情、流程 04 刷新直接重开 `04_expense_claim.json`。

### 10.5 样式注入顺序修复（用户反馈「表单设计器样式丢了」）

**根因**：`index.css` 开头有全局重置 `.procedo-designer, .procedo-designer *{ margin:0; padding:0 }`，
而 `main.tsx` / `embed.tsx` 把 `import './index.css'` 写在 `App` 之后——ESM 按声明顺序求值，
`form-designer.css`（App 图里 `FormDesignerPage` 引入）先注入、`index.css` 后注入；同特异性
（0,1,0）规则「后注入者胜」，于是 `.fd-item{padding:4px 8px}` 这类规则被重置清零，表单设计器
看起来像掉了样式（画布控件挤在一起、面板行无内边距；右面板 property.css 特异性较高未受影响，
更显得局部怪异）。第一批迁移时就埋着，控件少时不明显。
**修法**：`main.tsx` / `embed.tsx` 把 `import './index.css'` 提到最前（重置先注入、组件样式后
注入），`index.css` 本身与 CSS 作用域守卫都不用动。验证：装饰顺序 index.css(43) < form 样式(45)、
`.fd-item` computed padding 回到 `4px 8px`、画布白卡/面板间距恢复。**改 import 顺序时别再把
index.css 挪回 App 后面**。

### 10.6 验收（第七批）

- 设计器 vitest **236**（+rules 2、compileForm 4、sessionMemory 3）；tsc 零错；build / build:lib 通过。
- Python 代码未动（静态门 + 默认套件 2318 保持绿）。
- Playwright 实测：模型详情必填开关 → 落盘 `requiredFormula:'true'`；表单预览出现必填星号、
  提交报「此项为必填项」；开关来回切后 `/api/forms/{code}/runtime` 立刻 `required:['amount']`
  （级联重算）；刷新回模型详情；流程打开 04 后刷新直接重开；系统字段必填列显示「—」。

## 11. 层级修正：模型是根，流程字段与表单字段都来自模型（第八批，2027-01-02）

**用户指正**：上一版 UI 把「流程变量」做成一等公民、模型只是流程设置里一个可选挂件，还要
手动「同步 N 个模型字段 → 流程变量」——层级关系反了。正确关系：**模型（业务对象+字段）是根，
表单和流程都是模型的下游**——表单字段来自模型（控件绑模型字段编码，已成立），**流程字段也
来自模型**（不是流程自己手写、再从别处同步）。

### 11.1 流程字段来自模型（流程设置重做）

- **所属模型**（原「业务模型」）：可选模型；**选中即把流程字段同步为模型字段**
  （`variablesFromModelFields(model.fields, existing)`，`form/data/modelVars.ts` 纯函数：
  数值→number、逻辑→boolean、附件/子表/复选/多选→list、其余 string；系统字段不进；
  同名变量的 sample 保留；保存流程写回定义）。
- **流程字段（来自模型）**：模型绑定时 **只读** 展示模型字段 chips（名称+编码+悬浮类型），
  说明「定义/必填在模型设计里改」；**手写流程变量编辑器与「同步模型字段→流程变量」按钮移除**。
  没有模型时才退回旧的手写流程变量编辑器（兼容未挂模型的示例流程，提示写明）。
- **打开流程自动对账**：`store.ts` 的 `reconcileFlowVarsFromModel` —— 流程挂模型时，打开后
  比对 `spec.variables` 与模型字段派生结果，不一致就地 mutate（标 dirty + toast「已按模型字段
  同步，保存写回」）；只读审计面不参与；模型取不到按未挂模型处理、不拦打开。
- **打开流程对话框**：流程卡片标「模型 · XX」归属（来自模型记录 `flows`），层级一眼可见。

### 11.2 去掉表单 → 流程的字段推送（方向修正）

表单设计器头部的「同步 N 字段 → 流程变量」按钮删除（连同 `SyncFlowButton`、`flowSync.ts`
与其单测、`appendFlowVariables`、`workspaceStore.refreshFlowVars` 一并退役）——字段流转方向
只有一条：**模型字段 → 表单 / 流程**，不存在表单往流程推字段的路。
表单设计器头部加「**模型 · XX**」chip（`model_code` 归属，点击跳模型设计）。

### 11.3 模型详情：流程是模型的下游

- 「关联流程」改名「**流程**（属于这个模型的流程；流程字段来自上方模型字段）」；
- 新增「**新建流程（属于此模型）**」：弹窗填名称/编码（可留空自动生成）→ 校验编码不重复 →
  `linkFlowModel` 先把流程挂到模型 → 进流程设计写最简流程定义并打开 → 打开即按模型字段
  自动同步流程字段（复用的 11.1 对账）。冒烟实测：建流程后流程设置直接显示所属模型 +
  「流程字段（来自模型）5 个」。
- 模型列表副标题/流程设置副标题文案统一为「模型（业务对象）是字段定义的唯一来源」。

### 11.4 验收（第八批）

- 设计器 vitest **240**（+modelVars 4、−flowSync 3）；tsc 零错；build / build:lib 通过。
- Python 代码未动（静态门 + 默认套件 2318 保持绿）。
- Playwright 实测：打开 `04_expense_claim` → 流程设置显示所属模型「费用报销单（9 字段）」+
  「流程字段（来自模型）5 个」只读 chips（打开时自动对账、标脏提示保存）；模型详情「流程」
  区块新建流程 → 直接落流程设计且字段已带出；打开流程对话框卡片标「模型 · 费用报销单」；
  表单设计器头部「模型 · 费用报销单」chip、同步按钮消失。

## 12. UI REVIEW：列表/按钮残样的根因（全局 reset 压掉 antd）与 pui token 对齐（2027-01-02）

**用户反馈**：「列表、button 都很怪异，自己好好做一下 UI REVIEW 对照我们的设计 token 看看」。

### 12.1 根因（样式丢失 #2，与 §10.5 的注入顺序是两件事）

`index.css` 顶部那层通配重置 `.procedo-designer, .procedo-designer *{ margin:0; padding:0 }`
一直压着 **antd v5 组件**：antd 的样式用 `:where()` 包裹（`.css-xxx:where(.ant-btn)`），
特异性只有 `(0,1,0)`，而重置选择器 `.procedo-designer *` 也是 `(0,1,0)` 且 index.css 注入更晚
——同分比先后，按钮的内边距/高度、表格单元格内边距、输入框 padding 全被清零。
实测 computed：`.ant-btn` `padding: 0px; height: 24px`（应为 `0 15px` / 32），`ant-table-cell`
padding 错乱——列表缩进、按钮残样都出在这里。§10.5 修的是 `form-designer.css` 与 index.css
的注入顺序，这一层是 antd 自己也中招，修 import 顺序治不了。

**修法**：`box-sizing: border-box` 保留通用；**margin/padding 归零只作用于流程设计器自有 DOM**
（`.procedo-designer.designer, .procedo-designer.designer *`——流程根元素同时挂 `designer` 与
`procedo-designer` 两个类，readonly 直接渲染根时也命中）。表单设计器(.fd-*)、模型/表单列表页
与所有 antd 组件不再吃这层通配重置。**别再把 margin/padding 加回通用选择器**
（`tests/test_designer_css_scope.py` 只查顶层选择器以 `.procedo-designer` 开头，管不到这层通配）。
修后 computed：主按钮 padding `0 15px` / 高 32、小按钮 `0 7px` / 28、表格单元 padding 8px /
13px 字、流程面板自带 input/select 仍 32/13（重置作用域覆盖到它们）。

### 12.2 antd 主题对齐 pui tokens

`App.tsx` 的 `ConfigProvider` 只设了 `colorPrimary/colorLink` 与 `autoInsertSpace:false`——其余
全走 antd 默认（蓝 `#1677ff`、字 14、圆角 6、控件高 32、表头灰不对）。现按
`docs/product/ui-system-design.md` §3 与 `scaffold/templates/python-fastapi/static/pui/tokens.css`
把 token 补齐（antd 组件与 pui 页面同一套观感）：

| 项 | token 值 |
|---|---|
| 品牌 | `#1456f0` / hover `#0f49d1` / active `#0c3da8`（`colorInfo` 同品牌） |
| 语义 | `colorSuccess #2ea121` / `colorWarning #ff8800` / `colorError #f54a45` |
| 文字 | ink `#1f2329` / sub `#646a73` / faint `#8f959e` / disabled `#bbbfc4` |
| 底色 | `colorBgLayout #f5f6f7` / `colorFillAlter #f8f9fa` / `colorFillSecondary #f2f3f5` |
| 描边 | `colorBorder #dee0e3` / `colorBorderSecondary #eff0f1` |
| 圆角 | `borderRadius 6` / `SM 4` / `LG 8`；Modal `borderRadiusLG:12` |
| 字号 | `fontSize:13`（紧凑口径）+ 系统字体栈 |
| 控件高 | `controlHeight 32` / `SM 28` / `LG 40` |
| Table | 表头底 `#f8f9fa`、表头字 `#646a73`、边线 `#eff0f1` |

同时把外壳自定义样式的几处游离色值拉回 token：模式条 `.modebar` 描边 `#dee0e3`、页签字
`#646a73`、hover `#f2f3f5`、激活 `#ebf1fe`；模型详情关联行描边 `#eff0f1`、必填星 `#f54a45`。
流程设计器自带 `.btn/.field/.chip` 等已在批 4 token 映射里（border-ctrl `#d0d3d6` 属 token 的
`--pui-border-ctrl`，不是游离值）。

### 12.3 验收（UI REVIEW 批）

- 逐屏 Playwright 复核 + computed 抽查：模型列表/详情、表单列表、表单设计器画布、流程空态/
  画布+右面板、打开流程弹窗——按钮 32/28、表头 `#f8f9fa`、Tag 软蓝、输入 32/13、弹窗圆角 12
  均对齐；流程画布节点/连线/缩放不受 reset 收缩影响。
- vitest **240**、`tsc -b` 零错、`npm run build` 与 `npm run build:lib` 通过。
- Python 未动（静态门 + 默认套件 2318 保持绿）。

