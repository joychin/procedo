# Procedo 配套工程统一 UI 体系设计（ui-system-design）

> **阅读说明（2027-01-02 对照代码补注）**：本文 Token、色阶（品牌 `#1456F0`、hover `#0f49d1`、active `#0c3da8` 等）
> 与 `input` + `form_layout` 分离存储/合并下发的规范仍为现行依据（模板 `static/pui/` 属 E 归属，见 `manifest.json` 第 7 版）。
> 补充三条后来在代码里踩出来、并已写进最新使用文档的细节：
> 1. **PUIForm 控件类型词表里列了 `radio`，但前端渲染器没有 `radio` 的渲染分支**（会退化成纯文本输入）。
>    因此表单设计器编译产物 `compileForm.ts` 把单选框/下拉单选统一编译成 `"select"`，多选/复选映射也按 `docs/manual/13-surrounding-assets.md` 与 `designer/README.md` 的现行口径处理。
> 2. **待办中心页面归属是 H**：`static/todo-center/`（含 `index.html`/`app.js`/`todo-center.css` 与手机端 `mobile.html`/`mobile.css`/`mobile.js`）在 `manifest.json` 里标为 `host`（H，你的页面可自由改），只有 `static/pui/` 是 E。
> 3. **设计器 CSS 注入顺序铁律**：`designer/src/main.tsx` 与 `embed.tsx` 必须先 `import './index.css'`（让全局 `box-sizing` 等基础重置先注入），
>    且 `index.css` 里的 `margin:0; padding:0` 归零只作用于流程设计器子树 `.procedo-designer.designer`，不能扩成全局 `.procedo-designer *`
>    （否则会压掉后注入的 antd 表单/按钮样式和 `form-designer.css`）。`App.tsx` 的 antd `ConfigProvider` token 已对齐本文色板。

> 状态：**已实施完成**（2026-12-31 逐条拍板 5 项；四批全部落地：批 1 设计文档 `4812b84`、批 2 `static/pui` 基座 `1b50f72`、批 3 参考实现换肤 `33b46c1`、批 4 设计器 Token 映射收口）。  
> 2027-01-01 待办中心工作台完善批按本文落地（四视图：待办/已办/我发起的/抄送我的；富列表、横向 Steps、路由审计表、会签票数进度、传阅已读；`static/todo-center` 仍属 H，页面壳实现见 `examples/todo_center/static/todo-center/`）；移动端入口 `/m`（`mobile.{html,css,js}`：底部四 Tab 待办/已办/我发起/我的 + 全屏详情与底部 Sheet，共用同一 BOOT 与 JSON 端点）。  
> 范围：周边工程（FastAPI 脚手架模板 `python-fastapi`、参考实现 `examples/todo_center`、流程设计器 `designer/`）的共享视觉 Token、`.pui-*` 纯 CSS 组件、表单渲染与流程画布/展示规范。  
> 不碰内核语义：本设计**不修改** `procedo/` 内核执行、契约校验与公开面符号；表单语义直接复用引擎既有 `definition.input`（JSON Schema 2020-12）。  
> 关联文档：[surrounding-delivery-design.md](surrounding-delivery-design.md)（E/H 归属、sdist 分发与锁文件规则权威）、[designer-plugin-plan.md](designer-plugin-plan.md)（设计器定位）。  
> 视觉评审稿：`out/ui-preview/procedo-ui-feishu.html`（v0.3，12 张子画板）。`out/` 被 gitignore，仅作本地评审留档，**不作为分发物**；分发与验收以本文和 `static/pui/` 代码为准。

---

## 1. 拍板记录（2026-12-31 逐条确认）

| # | 决策点 | 拍板结果 | 落地含义 |
|---|---|---|---|
| 1 | UI 基座形态与分发 | **统一 Token + `.pui-*` / `.procedo-ui` 纯 CSS 组件层 + 轻量原生 JS**；不进 wheel、随 sdist 分发；设计器只映射 Token 不改 React 树；飞书卡片仅做语义映射 | 不用 React/Vue 重写周边页面，不引入组件库构建链；`designer` 保持 React 结构不动 |
| 2 | 表单模型分层（`form_layout`） | **A 分离存储**：`definition.input` 进引擎，`form_layout` 归宿主 / 设计器布局存储；配套工程提供合并下发，缺 `form_layout` 自动降级 | 改排版不触发流程定义 publish、不触发 `major/revision` 版本变化；内核不加表单 DSL |
| 3 | 全局品牌主色 | **B 品牌深蓝 `#1456F0`** | `--pui-brand` 默认 `#1456F0` 色阶；支持宿主通过 CSS 变量单点覆写（含切回飞书蓝 `#3370FF`） |
| 4 | UI 基座代码落点 | **A 模板内 `static/pui/`**：`scaffold/templates/python-fastapi/static/pui/` 为唯一权威源，`manifest.json` 标 `engine`（E 归属）；设计器映射样式守 `.procedo-designer` 作用域 | 顺既有 `scaffold new/check/apply` 与 `assets fetch` 链路自动分发和快进；宿主主题覆写走 H 文件 |
| 5 | 第一批代码改造范围 | **A 四批完整闭环**：① 本文档与落位登记 → ② 模板 `static/pui` 基座 → ③ `todo_center` 参考实现换肤 → ④ `designer` Token 映射 | 每批独立 conventional commit、五道门全绿；IM 飞书卡片线已按 `e7b3d65` 整批移出仓库，不在第一批范围 |

### 非目标与边界（诚实声明）

- 不做 React/Vue 版组件库，不做 Web Components，不引入 npm 构建依赖到 FastAPI 模板。
- 飞书 Bot 卡片与移动 H5 适配器源码已于 2026-12-31 按拍板移出仓库（提交 `e7b3d65`），本文保留颜色/标签/表单的语义映射规则供外部 IM 适配器参考，但**不随仓交付卡片适配器代码**。
- `designer/` 只改 `src/index.css` 的 CSS 变量与作用域内规则；TSX 文件内联的连线色 `#2f6bff` 本批不改（React 树与 TSX 零改动）。

---

## 2. 视觉基调（对齐飞书 aPaaS / Semi Design，去 AI 模板味）

1. **白底细线、层级靠底色与 1px 线**：详情页与侧栏底 `#F5F6F7`，内容卡片纯白 `#FFFFFF` 配 `#DEE0E3` 细描边，分组底 `#F8F9FA`；**静态容器一律不加投影**，投影只用于 Modal、Popover、Dropdown、Toast 等浮层。
2. **禁 AI 三件套**：禁渐变大色块 Hero、禁大圆角彩色胶囊 Tag 海（Tag 统一 3px 方角小标签）、禁按钮堆彩色 emoji 图标；图标统一 16px 线性 SVG（1.5–1.6px 描边，继承 `currentColor`）。
3. **控件尺寸克制**：默认控件高 **32px**（sm 28 / lg 40），默认控件圆角 **6px**，Modal 容器圆角 12px，字号默认 14px（紧凑表格/表单 label 可用 13px / 12px）。
4. **导航与选中态**：导航选中用「浅蓝底 `#EBF1FE` + 品牌深蓝字 `#1456F0`」；Tab 用下划线式（选中项底部 2px `--pui-brand`），不用胶囊填充 Tab。

---

## 3. 基础 Token 表（`tokens.css`）

### 3.1 品牌色阶（默认 B＝品牌深蓝）

| CSS 变量 | 默认值 | 用途 | 覆写为飞书蓝 A 时 |
|---|---|---|---|
| `--pui-brand` | `#1456F0` | 主按钮、激活 Tab、当前节点/连线、聚焦边框 | `#3370FF` |
| `--pui-brand-hover` | `#0F49D1` | 主色悬停 | `#295EF0` |
| `--pui-brand-active` | `#0C3DA8` | 主色按下 | `#1F4ED1` |
| `--pui-brand-soft` | `#EBF1FE` | 选中菜单底、信息 Tag 底 | `#EAF2FF` |
| `--pui-brand-soft-hover` | `#D7E4FD` | 浅底选中悬停 | `#D6E6FF` |
| `--pui-brand-line` | `#ABC3F8` | 输入框 hover 浅描边 | `#A8C8FF` |
| `--pui-brand-focus` | `rgba(20, 86, 240, .16)` | 聚焦外发光 ring（2px 扩散） | `rgba(51,112,255,.16)` |

### 3.2 中性、背景与描边

| CSS 变量 | 默认值 | 用途 |
|---|---|---|
| `--pui-ink` | `#1F2329` | 标题与一级正文 |
| `--pui-text` | `#2B2F36` | 正文 / 控件文字 / 次强调 |
| `--pui-sub` | `#646A73` | 副标题、label、辅助说明 |
| `--pui-faint` | `#8F959E` | Placeholder、时间等次要信息 |
| `--pui-disabled` | `#BBBFC4` | 禁用文字 |
| `--pui-bg` | `#F5F6F7` | 页面背景、分组侧栏底 |
| `--pui-bg-group` | `#F8F9FA` | 卡片内嵌分组底、label 灰底格 |
| `--pui-bg-hover` | `#F2F3F5` | 行 / 菜单悬停 |
| `--pui-bg-active` | `#EBEDF0` | 中性按压底 |
| `--pui-white` | `#FFFFFF` | 内容卡片白底 |
| `--pui-border-ctrl` | `#D0D3D6` | 可交互输入控件默认描边 |
| `--pui-border` | `#DEE0E3` | 卡片与容器描边 |
| `--pui-divider` | `#EFF0F1` | 弱分割线 / 表格行线 |

### 3.3 功能色（成功 / 警告 / 错误 / 信息）

| 语义 | 主色 / 图标 | 标签文字色 | 浅底色（Tag / Alert 底） | CSS 变量前缀 |
|---|---|---|---|---|
| 成功 / 已通过 | `#2EA121` | `#268A1B` | `#E5F5E7` | `--pui-ok` / `--pui-ok-text` / `--pui-ok-bg` |
| 警告 / 待认领 / 临期 | `#FF8800` | `#C76100` | `#FFF2E3` | `--pui-warn` / `--pui-warn-text` / `--pui-warn-bg` |
| 错误 / 驳回 / ERROR | `#F54A45`（hover `#DF3D39`） | `#D83933` | `#FEECED` | `--pui-err` / `--pui-err-text` / `--pui-err-bg` |
| 信息 / 进行中 | `var(--pui-brand)` | `var(--pui-brand)` | `var(--pui-brand-soft)` | 复用品牌 Token |
| 弹窗遮罩 | `rgba(22, 22, 26, .48)` | — | — | `--pui-overlay` |

### 3.4 圆角、高度、阴影与字体

- 圆角：`--pui-r-xs: 3px`（Tag）、`--pui-r-sm: 4px`（小按钮/菜单项）、`--pui-r: 6px`（控件/卡片）、`--pui-r-lg: 8px`（抽屉/大容器）、`--pui-r-modal: 12px`（Modal）。
- 尺寸：`--pui-h-sm: 28px`、`--pui-h-md: 32px`（`--pui-ctl-h` 默认指向它）、`--pui-h-lg: 40px`。
- 阴影：`--pui-shadow-float: 0 0 1px rgba(0,0,0,.16), 0 4px 16px rgba(0,0,0,.10)`；`--pui-shadow-modal: 0 8px 32px rgba(0,0,0,.12), 0 0 1px rgba(0,0,0,.08)`。
- 字体：`--pui-font`（系统中文无衬线栈：`-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Segoe UI", "Microsoft YaHei", sans-serif`，**不引外部字体 CDN**）；`--pui-mono`（`"SF Mono", Menlo, Consolas, "PingFang SC", monospace`，用于字段 key、规则名、CEL 公式、单号）；金额数字用 `font-variant-numeric: tabular-nums`。

---

## 4. `.pui-*` 组件规范

**作用域纪律**：页面根节点必须带 `.procedo-ui`（或把样式写在 `.procedo-ui` 内），Token 定义在 `.procedo-ui` 作用域（同时挂 `:root` 提供默认值仅作便利，组件类全部限定在 `.procedo-ui` 内，避免污染宿主既有页面）。

| 组件类 | 规格与状态要点 |
|---|---|
| `.pui-btn`（`.pui-btn-primary` / `.pui-btn-danger` / `.pui-btn-text`） | 高 32px、内边距 0 16px、圆角 6px、字号 14px；默认白底 `#D0D3D6` 描边；Primary 蓝底白字（hover `#0F49D1`）；Danger 实心红（仅「确认驳回/终止」等最终危险确认用，普通「驳回」入口按钮用默认白底或红字白底，避免满屏红块）；Text 无边框蓝字；disabled `opacity: .45` 且禁手型 |
| `.pui-tag`（`blue` / `green` / `orange` / `red` / `gray`） | 高 20–22px、圆角 **3px**、字号 12px、内边距 0 6px；背景取 §3.3 浅底色、文字取对应 text 色；状态映射须来自服务端字段，前端不自造状态机 |
| `.pui-input` / `.pui-select` / `.pui-textarea` | 高 32px（textarea 自适应）、边框 `1px solid var(--pui-border-ctrl)`、圆角 6px、左右内边距 10–12px；五态：默认 `#D0D3D6` → hover `var(--pui-brand-line)` → focus `var(--pui-brand)` + `0 0 0 2px var(--pui-brand-focus)` → disabled 底 `#F5F6F7` 字 `#BBBFC4` → `.is-error` 边框 `#F54A45` + 下方 12px 红字 `.pui-field-err` |
| `.pui-switch` | 宽 36px 高 20px 胶囊开关，开态 `var(--pui-brand)`；仅用于**编辑态** boolean，只读态改用「是 / 否」文字 |
| `.pui-tabs` | 下划线 Tab：底部 1px `#EFF0F1` 通栏线，选中项文字 `var(--pui-brand)` + 底部 2px 品牌色指示条 |
| `.pui-modal` | 宽 480–500px、圆角 12px、`--pui-shadow-modal`、遮罩 `rgba(22,22,26,.48)`；标题 16px/600；按钮右对齐（次按钮「取消」在左、主按钮在右）；驳回弹窗内 `comment` 必填标红星 + 空值行内红字 |
| `.pui-toast` | 黑底 `rgba(31,35,41,.92)` 白字胶囊浮层（圆角 6px），轻提示操作结果；**禁止用浏览器原生 `alert` / `prompt` 代替业务弹窗** |
| `.pui-table` | 表头灰字 13px 背景 `#F8F9FA` 不加粗、行线 `#EFF0F1`、行高 44–48px、行 hover `#F2F3F5`；数字列右对齐 + `tabular-nums`；key/规则列用 mono 11.5–12px |
| `.pui-steps` | 横向步骤条：完成节点绿勾 `#2EA121`、当前节点品牌蓝圆点、未到达节点灰圈；**当前节点右侧连接线为灰**，左侧已完成段才为蓝/绿 |
| `.pui-timeline` | 左侧 8px 圆点 + 竖线 `#EFF0F1`，右侧标题行 + 次行说明 + 右侧时间；最新节点品牌蓝、已完成绿、其他灰 |
| `.pui-kv`（label-value 只读单据） | 2 列表格化灰底格：label 格宽 110–128px、背景 `var(--pui-bg-group)`、文字 `var(--pui-sub)`，值格白底；支持 `span: full` 跨整行、内嵌子表、附件 chip |

---

## 5. 流程领域规范（流程的设计与展示）

### 5.1 节点 kind 色板与调色板（对齐 `builtin_ui.py` / `wait_node.py`）

| kind | 中文名 | 图标主色 | 默认分组 / 说明 |
|---|---|---|---|
| `start` | 开始 | `#16A34A` | 事件组；**单例**（已存在时调色板整项置灰 + 右侧灰字「已有」） |
| `end` | 结束 | `#DC2626` | 事件组；**非单例**，调色板两项「结束(成功)」「结束(失败)」 |
| `wait` | 等待 | `#0284C7` | 事件组；三个预设「等待消息 / 延时等待 / 竞速等待」 |
| `branch` | 条件分支 | `#D97706` | 分支组；`first_match` 右上角琥珀圆标 `?`，`all_match` 标 `≡` |
| `user_task` | 审批任务 | `#2563EB` | 任务组；节点默认宽 160–176px、白底圆角 6px、左侧 36px 浅底色图标块 |
| `cc_task` | 传阅 | `#0D9488` | 任务组；信封图标 |
| `service_task` | 服务任务 | `#7C3AED` | 自动化组；齿轮图标 |
| `call_activity` | 子流程 | `#475569` | 自动化组；方框图标 |
| `assign` | 变量赋值 | `#0891B2` | 自动化组；计算器图标 |

- 调色板顺序：**事件 → 分支 → 任务 → 自动化**；由 `registry` 的 `ui.palette` 元数据生成，新增 kind 前端零改调色板代码。
- 画布背景 `#F8F9FA` 或白底 + 16px 浅灰点阵（`#E2E4E8` 1px 点）；选中节点 = 2px 品牌蓝描边 + 外侧 4px `var(--pui-brand-soft)` 光晕 + 圆形手柄（白底蓝圈）。

### 5.2 连线与角标

| 连线 / 标记 | 视觉 | 语义 |
|---|---|---|
| 普通 / 默认连线 | `#B5BAC2` 1.4px 实线灰箭头 | 无条件边；默认边不带 `condition`（`is_default`） |
| 条件边标签 pill | 白底圆角 4px 描边 pill，mono 11.5px（激活蓝、普通灰、error 红） | 文案展示 CEL `condition` 摘要（如 `amount > 5000`）或「默认」 |
| 出错连线 `trigger: "error"` | `#F54A45` 1.5px 虚线（`stroke-dasharray: 5 4`）+ 红边浅红字标签 | 仅在源节点出错被接住时参与求值，不与普通条件边混排颜色 |
| 节点右上角 `!` 红圆标 | 红底白 `!` | ERROR 级校验问题，**未清零不可发布** |
| 节点右上角 `!` 橙圆标 | 橙底白 `!` | WARNING 级提示（如 L3 handler 未注册默认 WARNING），留痕不阻断发布 |
| 右侧属性面板 | 宽 280–300px，按 `ui.form_groups` 折叠分组 | `多人审批` / `自动通过` / `驳回与超时` 等组默认 collapsed 渐进披露；CEL 公式位显示可用词汇 chip（`initiator`/`prev_task`/`now` 等），连线位明确 `task.*` 不可用；变量类型用 mono 灰底标签展示，不用窄下拉截断英文单词 |
| 设计期校验区 | **画布底部内嵌 dock**（白底 + 顶部 1px 分割线，三列紧凑条目） | 显示真实规则名（如 `user_task.exit.misplaced`）+ 级别 + 点击定位节点；不用浮层压住画布右下节点 |

### 5.3 流程的展示（实例运行审计视图）

原则：**展示已发生的事实，不预演未来分支**；只读实例视图无端口拖拽、无属性编辑面板。

- **路径着色**：已走通路径与已完结节点 → 品牌蓝/绿（节点右上角绿勾徽章）；未命中分支与未到达节点 → 灰色弱化 + 灰虚线；驳回重跑 → 灰色回退虚线 + 文字标注「历史发生 N 次」，底部注明 `TokenState.revoked → 新令牌重跑（原票不删除、不改写）`。
- **InstanceState 七态映射**（对齐 `runtime/lifecycle.py`）：
  - `running` → 进行中（蓝）；`completed` → 已完成（绿）；`paused` → 已暂停（橙）；`suspended` → 已挂起（红，当前契约技术故障/异常实例落 `suspended` 并配故障单）；`terminated` → 已终止（灰/深灰）；`cancelled` → 已取消（灰）；`failed` → 失败（红，枚举保留兼容历史数据，前端按标签映射表预留即可，不假定新实例写入它）。
  - 终态集合 `TERMINAL = {completed, terminated, cancelled, failed}`，冻结集合 `{paused, suspended}`；冻结态任务 `available_actions` 由服务端下发为空，UI 展示「冻结态不可办理」提示而非自算按钮。
- **会签与表决展示**：票数进度如 `2/3 票 · 余 14h`；明细只把**表决行**（审批类 + `agree/reject`）计入票数与已参与名单——转办（`transfer`）、协办收口、咨询（`consult`）、自动通过（`auto_pass`）、撤回（`withdrawn`）行展示在操作时间线中，但不计入同意/拒绝票数。
- **横向 Steps**：紧凑详情页头部用 `.pui-steps`，当前节点之后的连接线保持灰色。
- **路由审计表（`wf_route_decision`）**：
  - 列：时刻 / 来源节点（mono 节点编码）/ 条件公式 formula / 求值 result（`true` 绿 Tag、`false` 灰 Tag、`no_fact` 橙 Tag）/ selected（是否激活）。
  - 口径提示：历史快照不回改；`edges` 只收条件边，**默认边不进 `edges`** 而体现在 `selected` 激活连线列表中；`no_fact` 表示缺事实（未声明/引用为 null），温和跳过且**不产故障单**；公式求值抛异常则不落审计行（已由故障单记录公式与错误）。

---

## 6. 表单双层模型与 `form_layout` 契约

### 6.1 两层职责切分

| 层 | 字段与格式 | 谁校验 / 存哪 | 是否影响流程版本 |
|---|---|---|---|
| 语义契约层 | `definition.input`：标准 **JSON Schema 2020-12**（`type` / `properties` / `required` / `enum` / `minimum` / `maximum` / `pattern` / `default` / `title` / `description` / `items`） | 引擎三边界强校验；存于流程定义 | **是**（属于定义一部分，变更走正常 deploy） |
| 展示编排层 | `form_layout`：JSON 对象，描述控件形态 `widget`、24 栅格 `span`、分组 `sections`、提示文案 `placeholder` / `help`、`labelPosition` | 宿主配置表 / 设计器布局存储位（不进 `definition`） | **否**（改排版不触发 publish 或 `major/revision`） |

### 6.2 `form_layout` v1 JSON 结构

```json
{
  "version": 1,
  "labelPosition": "top",
  "sections": [
    {"key": "basic", "title": "基本信息", "keys": ["expense_type", "amount", "reason"]},
    {"key": "extra", "title": "凭证与明细", "keys": ["need_finance", "attachments", "items"]}
  ],
  "fields": {
    "expense_type": {"widget": "select", "span": 12, "props": {"options": [{"label": "差旅费", "value": "差旅费"}, {"label": "招待费", "value": "招待费"}]}},
    "amount": {"widget": "amount", "span": 12, "placeholder": "0.00", "help": "单笔超过 5,000 元需财务复核"},
    "reason": {"widget": "textarea", "span": 24, "placeholder": "请填写费用发生背景与用途"},
    "need_finance": {"widget": "switch", "span": 12},
    "attachments": {"widget": "file", "span": 12},
    "items": {"widget": "subtable", "span": 24}
  }
}
```

- **`widget` 可选值**：`input` / `textarea` / `amount` / `number` / `select` / `radio` / `switch` / `date` / `user` / `file` / `subtable`（`subtable` 对应前端/宿主明细子表组件，`examples` 与模板渲染器对应 `array<object>` 行编辑）。
- **缺省自动降级规则**（`form_layout` 为 `null`、或缺某字段的 `fields` 项时必须可渲染）：
  1. `labelPosition` 默认 `"top"`；页面 label 默认 13px + 必填红星 `*`（来自 `input.required`），label 右侧可放 mono 灰字字段 key（仅详情审计模式展示，普通填报可隐藏）。
  2. 类型 → 默认控件：`string`（有 `enum` → `select`；有 `format: "date"` → `date`；`widget` 未指定默认 `input`）、`number`/`integer` → `number`（`format` 或显式 widget 为 `amount` 时千分位 + 币种）、`boolean` → `switch`（编辑态）/「是 / 否」（只读态）、`array` 且 `items.type == "object"` → `subtable`、其余 `array` → 文件/多值 chip 列表或 JSON 文本兜底。
  3. 默认 `span`（24 栅格，容器总宽 24）：`textarea`、`subtable`、长文本描述默认 `24`（整行），其余默认 `12`（半行）；在 1 列容器（移动窄屏 / 抽屉）下所有字段折叠为 `24`。
  4. `sections` 缺省时所有字段归入一个无标题主区块，按 `input.properties` 声明顺序排列；`sections[].keys` 里未出现的 `properties` 字段自动追加到末尾「其他信息」组，保证**契约字段不因漏配而消失**；`fields` 里不属于 `input.properties` 的多余 key 忽略（宿主写入校验可告警）。
- **保留词与字段名校验**：`form_layout.fields` 与 `sections[].keys` 只允许 `input.properties` 中已有的业务 key；字段名本身禁止命中引擎保留标识符（如 `initiator`、`now`、`task`、`prev_task`、`instance` 等，权威清单以 `procedo/expr/catalog.py` 与 `contract.py` 校验为准）——该拒收由 `input` 语义层校验承担，`form_layout` 不另造一套保留词表。

### 6.3 三边界与错误分型（前端文案必须准确）

- `input` 在 **`start`（发起）、`task_output`（任务提交输出映射/变量合并后）、`node_output`（节点输出映射）** 三处边界校验，校验对象是**合并后的实例变量全集**（不是单步 body 子集）——因此顶层慎用 `additionalProperties: false`，防止把流程内其他节点写的合法变量判为非法。
- **`InputContractError`（含 `host.422` / 422 类业务拒收）= 业务拒收**：数据不入库、实例不挂起、**不产生故障单**；前端把错误按字段 key 落到行内红字 + 顶部汇总 Alert（如「有 2 项内容不符合入参契约（边界 start），数据未入库，流程未发起」），提交后自动聚焦/滚动到首个错误字段。
- **CEL 求值报错 / 引擎执行异常 = 技术故障**（`EngineExecutionError` → 实例 `suspended` + Incident 故障单），不是表单字段填错：UI 展示「流程技术异常挂起」状态标签与故障详情入口，**不要**把它渲染成某个输入框变红。

### 6.4 表单展示规范（编辑态 vs 只读态）

- **编辑态（`mode: "edit"`）**：
  - label 排布按容器选、不混用：独立发起页 / 2–3 列栅格 / 表单设计器默认 **labelTop（居上）**（label 与控件间距 6px）；窄抽屉、驳回/转办等动作 Modal（宽 500px）用 **labelLeft（左置，label 宽 88–104px）**。
  - 金额框右侧灰字 `CNY`，失焦显示千分位（如 `3,200.00`），聚焦显示纯数字；最小值约束在输入框下方 help 或校验红字写明（如「金额须 ≥ 0.01」）。
  - 明细子表（`subtable`）：表头浅底灰字单行不折行（序号列用 `#`），行尾「删除」文字按钮，表下「＋ 添加明细行」文字按钮；窄屏 H5 改为每行一条摘要卡、点进底部弹层编辑。
- **只读态（`mode: "readonly"`，审批详情默认）**：
  - **用 `.pui-kv` label-value 灰底格，绝不用一排灰禁用输入框**；只有「整单可编辑但个别字段锁定」时才用禁用输入框。
  - 空值（`null` / `undefined` / `""`）统一渲染浅灰 `—`（`--pui-faint`），不留空白也不显示字符串 `"null"`。
  - 数字/金额按格式千分位 + 右对齐 + `tabular-nums`；普通文本左对齐；`boolean` 显示「是 / 否」文字；`enum` 若映射了语义色可用 3px 方角 Tag（如「差旅费」浅蓝 Tag），普通枚举直接文本；附件数组渲染为白底细边文件 chip（文件图标 + 文件名）。
  - 明细子表内嵌在值格中，底部可带「明细合计」汇总行（金额千分位右对齐）。

---

## 7. 工程落位、E/H 归属与消费方式

### 7.1 目录与 owner（唯一权威源 + 同步副本守卫）

| 路径 | 角色 | owner / 说明 |
|---|---|---|
| `scaffold/templates/python-fastapi/static/pui/tokens.css` | **唯一权威源**：基础 Token | `engine`（E，`scaffold apply` 可自动快进） |
| `scaffold/templates/python-fastapi/static/pui/components.css` | **唯一权威源**：`.pui-*` 基础组件与 label-value / 弹窗 | `engine`（E） |
| `scaffold/templates/python-fastapi/static/pui/flow.css` | **唯一权威源**：节点/连线/Steps/时间线/路由审计样式 | `engine`（E） |
| `scaffold/templates/python-fastapi/static/pui/form.js` | **唯一权威源**：`window.PUIForm`（`input + form_layout` → 编辑态或只读态 DOM、默认栅格降级、错误落 key） | `engine`（E） |
| `scaffold/templates/python-fastapi/manifest.json` | `owners["static/pui"] = "engine"`、`owners["static/todo-center"] = "host"`、`owners["static/designer"] = "host"`、`owners["app/procedo_designer.py"] = "engine"`；模板版本推进（当前 `"7"`） | 模板内容变更，推进版本号供锁文件快进判定 |
| `scaffold/templates/python-fastapi/app/main.py` | 模板挂载 `StaticFiles` 到 `/static` + `GET /api/form-model` 合并下发示例；`GET /`（桌面）与 `GET /m`（移动端）共用同一 BOOT | `host`（H，`default_owner`）：新模板自带；存量已生成项目 `apply` 不会自动改 H，需按 §7.2 手工加挂载行 |
| `scaffold/templates/python-fastapi/static/todo-center/` | **唯一权威源**：待办中心页面壳——桌面 `index.html` / `app.js` / `todo-center.css`，移动端 `mobile.html` / `mobile.js` / `mobile.css`（同一 BOOT 与 JSON 端点） | `host`（H）：页面与交互是宿主最常改的部分，`scaffold apply` 绝不自动覆盖；示例持逐字节副本，`tests/test_todo_center_mountable.py` 守卫 |
| `examples/todo_center/static/pui/` | 参考实现的静态副本，**与模板 `static/pui/` 逐字节一致** | `tests/test_pui_base.py` 逐字节比对守卫，防两处漂移；`--with todo-center` 拷贝目录时自动一并带走 |
| `examples/todo_center/static/todo-center/` | 参考实现的桌面 / 移动页面壳副本，**与模板逐字节一致** | 同上；`--with todo-center` 随目录整体复制 |
| `designer/src/index.css` | 末尾追加 `.procedo-designer` Token 映射块（品牌蓝 `#1456F0` 等） | 受 `tests/test_designer_css_scope.py` 逐条顶层选择器作用域守卫 |

### 7.2 宿主接入方式

**新生成的项目**（`procedo scaffold new`）开箱即挂：

- 静态路径：`/static/pui/tokens.css`、`/static/pui/components.css`、`/static/pui/flow.css`、`/static/pui/form.js`。
- 页面引入顺序：`tokens.css` → `components.css` →（按需）`flow.css` → `<body class="procedo-ui">`；脚本末尾引 `form.js`。

**存量已生成项目**（`app/main.py` 属 H，`apply` 不自动改盘）手工补两行即可：

```python
from fastapi.staticfiles import StaticFiles
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")  # 按实际存放目录调整
```

若只想离线取基座文件：`procedo assets fetch --dest ./procedo-src` 解包 sdist 后，从 `scaffold/templates/python-fastapi/static/pui/` 拷出 `static/pui/` 四个文件即可（纯静态零依赖）。**注意**：`app.mount("/static", ...)` 必须注册在 `@app.get("/...")` 具体路由之前或避免路径前缀冲突（FastAPI 路由按注册顺序匹配，`/api/...` 路由在模板中先于静态挂载注册，二者前缀不同互不干扰）。

### 7.3 合并下发接口约定（配套工程 / 宿主侧）

推荐宿主提供 `GET /api/form-model?flow=<flow_code>`（可按需扩展 `node` 参数返回节点级表单），返回：

```json
{
  "flow_code": "expense_claim",
  "input": {"type": "object", "properties": {}, "required": []},
  "form_layout": null
}
```

- `input` 直接取流程定义的 `definition.input`（`input` 为 `null` 时返回 `{ "type": "object", "properties": {} }`，前端视同自由表单展示变量）。
- 若宿主把设计器表单产物接进来（参考实现 `examples/todo_center` 与模板 `app/main.py` 已接）：
  节点 `properties.form`（不带 `node` 参数取 start 节点）命中带 `compiled` 的表单记录时，
  直接下发该编译产物的 `input + form_layout`；任务表单只认节点精确绑定，不模糊兜底；
  都没有则回退本节的 `definition.input` + 宿主 `form_layout` 存储。
- `form_layout` 从宿主独立存储读取（如宿主业务库 `host_form_layout(flow_code TEXT PRIMARY KEY, layout_json TEXT)` 或配置文件），**不写入引擎定义表**；无配置时返回 `null`，由 `PUIForm` 按 §6.2 自动降级渲染。
- `PUIForm` 前端接口（原生 JS，全局 `window.PUIForm`）：
  - `PUIForm.mount(container, { input, form_layout, mode, value, errors })` → 渲染编辑表单或只读灰底格单据；
  - `PUIForm.readValues(container)` → 读取编辑态值对象（金额/数字转 number、布尔转 boolean、子表读为对象数组）；
  - `PUIForm.applyErrors(container, errorMap)` → 按字段 key 设置/清除 `.is-error` 与行内红字；
  - `PUIForm.validateRequired(container)` → 按 `input.required` 做前端必填提示并落行内红字（返回 `errorMap`，服务端契约校验仍是权威）。
  - 保留词、类型错误等业务拒收由服务端 `input` 校验权威判定，前端只做展示定位与基础提示，不替代服务端契约校验。

---

## 8. 验收与测试纪律

1. **五道门全绿**：`uv run pytest`、`uv run ruff check procedo tests examples migrations`、`uv run ruff format --check procedo tests examples migrations`、`uv run mypy procedo`、`uv run lint-imports`。新增/修改的 `procedo/` Python 文件守 ≤300 行红线（本方案不新增 `procedo/` Python 文件）。
2. **契约与 conformance 不回退**：
   - `tests/test_todo_center_example.py` 六条契约 + 证据 + 咨询持有 + 撤回 + 统一错误体 + 版本戳（首行 `# procedo-reference: todo_center@0.4.0` 不动）全绿。
   - C14 同源判例（`surface.same_source`）：SPA 页面在 `GET /` 返回的 HTML 内联配置中显式引用 `"/api/todos"` 同一数据源端点（或 SSR 输出全量 task_id 集合），满足 C14 的「同源非两套数据」判据。
   - `conformance run` 全绿（exit 0）；`manifest.json` 变更后既有 scaffold `new/check/apply` 四态与 E 快进测试全绿（含新增 `static/pui` owner=E 断言）。
3. **打包与分发守卫**：`tests/test_sdist_contents.py` 断言 `static/pui/` 四个文件在 sdist 内且在 wheel 外；`tests/test_pui_base.py` 断言参考实现 `static/pui/` 副本与模板逐字节一致，并校验 `form.js` 语法可解析（有 `node` 时跑 `node --check`）。
4. **设计器守卫**：`tests/test_designer_css_scope.py` 全绿（新增规则全部以 `.procedo-designer` 开头）；`tests/test_designer_token_map.py` 断言主色 `#1456f0` 映射；`cd designer && npm run build && npm run build:lib` 通过（`dist-lib/procedo-designer.css` 是 sdist 必含预构建产物，改 `index.css` 后须跑 `build:lib` 刷新它）；不改任何 `.tsx` 文件（TSX 内联 `#2f6bff` 连线/品牌字面量属已声明保留边界）。
5. **提交纪律**：四批各一提交（`docs:` / `feat:`），conventional commits；提交前核 `git status --short` 与暂存区，只 add 本批明确文件；如主工作区混入并行会话 WIP，用临时索引或独立 worktree 隔离验证与提交。
