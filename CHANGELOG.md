# 变更日志（CHANGELOG）

本文件记录对用户（宿主开发者与集成方）可见的能力与交付口径变化。完整提交史见 git log。

## 未发布

> 以下汇总 `v0.6.0`（tag commit `5315252`，版本提交 `77859c6` 打在 tag 内）之后合入 `main` 的改动（`git log v0.6.0..HEAD` 共 21 个提交）。
> 条目按**最终合并后的净效果**描述：中间批曾短暂加入、随后又被后续修正撤掉的实现（如表单字段写回流程的 `SyncFlowButton` / `flowSync.ts`）明确标出已移除，避免误导。此段所有改动均未发布，`API_VERSION="3.0"`、`procedo.api` 公开面 **107** 符号、Alembic 单 head `0013_instance_independent`（15 张 `wf_*` 表）均未变（模型/表单数据一律存 JSON 文件目录，不进运行时库）。

- **设计器暂时隐藏表单设计模式（2027-01-02，未发版）**：表单设计器方案尚未定稿，先隐藏全部入口而不删代码——开关是 `designer/src/config.ts` 的 `FORM_DESIGN_ENABLED = false`，改回 `true` 恢复。隐藏范围：顶部「表单设计」模式页签与表单模式面板、模型页的关联表单区/表单计数/相关文案、流程节点属性面板的任务表单绑定卡（`FormBindingCard`，框架化后经外壳 `nodePanel` 注入槽守卫）；表单模式被隐藏时刷新恢复若上次停在表单会落回流程模式，`openForm`/`setMode('form')` 也被守卫。`designer/src/form/` 子树与后端 `examples/web` 的 `/api/forms` 接口原样保留。

- **designer 框架化批 0–4b 与复核修复（2027-01-02，已合入 `main`）**：
  - **管理样例与 Agent 协同示例落地**：新增 `<DefinitionManagerShell />` / `mountDefinitionManager`（默认 `readonly` 安全只读兜底，左侧清单区分 `/api/definitions` 与 `/api/files`；版本历史/线上 diff/版本判定/隔离模拟复用同一 `FlowEditorCore`）；新增 `<AgentCollabPanel />` / `mountAgentCollabPanel` 与零 React 依赖纯函数状态机 `createAgentSession` 等，以及 Python 宿主会话参考 `examples/web/agent_session.py`（`AgentDraftSession` 记录最近 50 版底稿快照、过期候选默认抛 `StaleCandidateError`；`deploy_confirmed` 强制 `confirm=True` + 非空 `published_by` 走同一 `deploy` 管线）。`examples/web` 在指定 `designer_lib_dir` / `PROCEDO_DESIGNER_LIB` 时新增三个免构建便利页 `/designer-demo`、`/designer-manager`、`/designer-agent`（非 `/api` 面，`/api` 23/28 与 26/34 冻结不变）。文档与测试给出正确鉴权示范：依赖挂在承载路由的子 `FastAPI(dependencies=[...])` 上再 `mount`（挂在父应用再 mount 不会拦子应用路由）。
  - **P0 修复（本地 npm 包双 React）**：本地包 `exports["."]` 改指新构建的 `procedo-designer.pkg.es.js`（裸 `react`/`react-dom` external、不引用 `./vendor/`），免构建 script 标签主产物保持 `procedo-designer.es.js`（`./vendor/*.js` 相对路径）并另暴露 `./standalone` 子路径；`build:lib` 末尾串真实宿主 React `renderToString` 冒烟（`scripts/smoke-package.mjs`）与 vendor 引用白名单/裸 react 残留自检，CI `designer` job 增加 `npm run build:lib` 步骤。包名统一为 `procedo-designer`（README 误写的 `@procedo/designer` 已纠正）。
  - **P1 修复**：前端发布链路统一改为直接发布当前内存 `spec`（`httpAdapter.publish` 单次带 body POST `/publish` 不再先 PUT 草稿；`PublishDialog` 移除必须先 `saveNow` 与 `source==='db'` 限制；顶栏发布对内存来源开放）；`spec`/`defaultSpec` 直入时补齐 `defInfo`（`source='memory'`），修复纯内存模式顶栏不渲染与 `publish()` 早退，内存预览保存不再触发浏览器下载；`fieldOverrides` 支持嵌套点路径（`timeout.action`、`deadlines[].rule` 递归透传）；`normalizeExtensions` 对 Record 键与 `id` 不一致改为显式抛错；sdist 钩子与完整性自检补 `procedo-designer.pkg.es.js` 和 `vendor/react-dom.js`、新鲜度比较覆盖全部入口产物；`tests/test_sdist_contents.py` 断言两类入口的 react 引用形态。

- **designer 框架化批 4a（2027-01-02）：nodeDecorations 只读进度装饰 + SKILL 对话预览规则**：
  - 挂载参数 `nodeDecorations`（纯视觉：tone/角标/tooltip；宿主映射器产出，核心不推断业务进度，未知节点 code 安全忽略，一个节点可叠多角标）。宿主映射器示例 `examples/web/token_decorations.py`（`engine.history.tokens` → active/票数角标/暂停与挂起提示/子流程汇总到父图 call_activity——示例策略非引擎语义），回归 3 条。
  - SKILL 资产行补 designer 三形态、能力菜单加「想看着图确认/边聊边改」操作规则（读回 JSON 必须重跑挂 org 验收）、红线并入「未经用户确认不把预览稿直发生产库」与「老单照旧、新单走新流程」话术（240 行上限保持）；`test_skill_guide` 加正/负 needles（旧三模式/单向字段流/自动对账口径回流即红）；`engine-mechanics.md` 补 `properties` 快照轨道与实例配图取数纪律（252 行 ≤320、JSON 块仍 2 个）。
  - 批 4a 当时未包含的定义管理样例壳、Agent 对话协同最小示例与根 README 定位段，已在上方「批 4b 与批 4a 后复核修复」条目补齐。

- **designer 框架化批 3（2027-01-02）：打包产物正式化 + 本地包元数据 + 实例级扩展点**：
  - `dist-lib` 产物从 2 文件扩为 **9 文件**（主 ES 包 + CSS + 单一自包含 `procedo-designer.es.d.ts` + `vendor/` 下 6 个 React 运行时分块）：react/react-dom/jsx-runtime 外置并经 rollup `output.paths` 重写为 `./vendor/*.js` 相对路径——**只读嵌入零 import map、旧挂载 HTML 兼容**；宿主写扩展组件时经 import map 把裸名 react 映射到同一 URL 即共享同一 React 实例。vendor 构建自检两道：chunk 相对引用可解析 + 主产物对 vendor 的具名导入全覆盖（实测抓过 `useSyncExternalStore` / `unstable_batchedUpdates` 漏导出）。
  - `package.json` 正式化为可本地消费的包（去 `private`；`exports`/`types`/`files`/`main`；peerDependencies 收敛为 react + react-dom，@xyflow/zustand/antd 等进 dependencies）——宿主可 `npm install ./designer` 源码消费；公共 npm registry 是否首发另立项。
  - 实例级扩展点落地：`extensions`（`propertySections`：组件类型声明、`key=${id}:${code}` 独立 hooks 边界、`nodeKinds`/`when`/`placement` 过滤、id 去重抛错）与 `fieldOverrides`（同字段名覆盖内置 `process_code`/`reject_target`）；`updateProperties` 一层浅合并（`undefined` 删键、一条撤销记录）；官方示例「节点数据权限面板」演示版本化 `properties.acme_data_permission` 快照轨道与外部策略轨说明（示例只编辑配置，不宣称引擎自动执行数据权限）。扩展契约 vitest 5 条。
  - 公开 TS 面正式化：`src/public-api.ts` 纯类型单一入口 → `dts-bundle-generator` 生成自包含 `.es.d.ts`（外部仅 react 类型；`tsconfig.dts.json` 最小工程；公开面同形守卫测试防运行时/声明双向漂移）；`hatch_sdist_hook` 与 `test_sdist_contents` 扩为 9 文件口径（d.ts 外部引用白名单 + vendor chunk 引用完整性）。**不改 `procedo.api` Python 公开面与 `API_VERSION`。**

- **designer 框架化批 2（2027-01-02）：`/publish` 可选 body spec 直发 + 模拟默认隔离 + 前端 adapter/capabilities 全面接管**：
  - **行为变更（升级者知悉）**：宿主挂载形态下 `simulate` / `scenarios/run` **默认走独立模拟会话引擎**（独立内存库，共享宿主节点注册表/词汇端口/组织目录/handler 名录），`simulated=True` 实例行/任务行不再落宿主传入引擎的库；`simulation_engine=engine` 显式恢复直连。`?major=&revision=` 的已发布版模拟改为「主库取已发布内容 → 隔离会话库同内容直通」，主库零实例行。
  - `POST /api/definitions/{code}/publish` 新增可选 body `{"spec": ...}`：直发当前内存内容（不读不写 `.drafts`，校验失败 422 且库与草稿目录零痕迹）；不带 body 保持旧行为（读草稿发布、成功删文件）；`?published_by=` 发布归因（缺省 `designer`）。路径与方法集合不变（`test_web_api_surface` 冻结不破）。
  - 前端组件全面改走实例 `DesignerAdapter`（`api.ts` 仅剩外壳直连层与表单子树复用）；按钮显隐统一读平铺能力表（保存 ← `saveDraft`、发布 ← `publish`、试运行/场景 ← `simulate`、Spec JSON Tab ← `editRawJson`），能力开而 adapter 方法缺失时按钮置灰并说明「当前环境未接入该能力」；`paletteKinds` 调色板过滤落地。
  - 新增 8 条行为回归（`test_designer_publish_body.py` 直发/不落草稿/失败零痕迹/归因 4 条；`test_designer_isolated_sim_http.py` 默认隔离/场景隔离/显式直连/已发布版隔离 4 条）。

- **designer 框架化批 0+1（2027-01-02，拍板见方案文档）：流程编辑器核心抽离 + 实例级 store + 受控 spec 往返 + 去隐式模型对账**：
  - **行为变更（升级者知悉）**：流程变量不再随模型绑定隐式自动对账——流程定义 JSON 自洽（`variables` 在流程上直接编辑）；挂模型只记归属，模型字段经流程设置「从模型导入字段」显式动作进入流程变量（覆盖式、一条撤销记录可回）。
  - `designer/src/core/` 新增流程编辑器核心：`createEditorStore` 实例级 store 工厂（每挂载独立 spec/撤销栈，旧模块级 `useStore` 单例删除）、`EditorProvider` 上下文、`FlowEditorCore` 组件（顶栏/调色板/画布/右栏/对话框快捷键与关页拦截整体入核）、`contract.ts` 冻结公开 TS 契约（`DesignerAdapter` / 平铺 `DesignerCapabilities` 无角色预设 / `PropertySectionExtension` / `FieldOverride` / `NodeDecoration` / `DesignerHandle` / `diffSpecs` 候选稿对比纯函数）、`createHttpDesignerAdapter`（apiBase 显式注入）。静态守卫 `coreBoundary.test.ts` 禁止 core 引全局单例/表单子树/直接 api。
  - `mountProcedoDesigner` 新增可选参数（旧三行用法与 `mode` 缺省 readonly 完全兼容）：`spec`+`onSpecChange`（受控）或 `defaultSpec`（非受控，二选一互斥）、`adapter`、`capabilities`、`paletteKinds`、`shell`；返回 `DesignerHandle`（`getSpec`/`setSpec`/`focusNode`/`unmount`）；新增 React 组件形态 `<FlowEditor />`。受控协议：单写主 mutate → `editSeq` 递增 → `onSpecChange`；回传同引用/同内容被回声抑制；外部替换整份替换并**修掉旧 `applySpecJson` 用 `Object.assign` 合并导致「外部删掉的顶层键残留」的缺陷**（回归测试钉住）。只读进度装饰（`nodeDecorations`）与扩展面板按后续批次落地。
  - `examples/web/simulation_engine.py` 新增 `create_simulation_engine`：独立模拟会话引擎装配（共享宿主 node registry/词汇端口/组织目录/handler 名录，独立会话库），配 3 条隔离回归测试；`examples/{web,rest,mcp}/tests/` 补包标记 `__init__.py`（隔离工作树下 `examples` 解析到本树而非 editable 安装路径）。

- **模型设计第三模式与模型驱动（净效果，`253d328` + `587fda9`）**：
  - 设计器顶部模式条定为 **模型设计｜流程设计｜表单设计**（后续 `FORM_DESIGN_ENABLED=false` 暂时隐藏表单模式，改回 `true` 恢复，见上方表单隐藏条目）。业务模型是字段定义底座（字段编码/名称/类型/默认值/必填规则 + 4 个不可删系统字段 `isSystem`）；新增后端 `examples/web/model_routes.py` `/api/models` CRUD（落盘 `<definitions_dir>/models/<code>.json`，字段编码校验合法标识符且模型内唯一）。
  - 流程挂在模型上：归属关系存在**模型记录的 `flows` 数组**（流程定义 `extra="forbid"`，不加根字段）；ProcessSettings 选所属模型即按模型字段生成流程变量（`form/data/modelVars.ts::variablesFromModelFields`：数值→number、逻辑→boolean、附件/子表/复选/多选→list、其余→string，系统字段不进、同名 sample 保留）；（**后续被下方「designer 框架化批 0+1」推翻：打开流程不再自动对账、流程变量恢复恒可编辑，模型字段改走「从模型导入字段」显式动作**）；模型详情提供「新建流程（属于此模型）」一键建最简流程并挂模型。
  - 表单属于模型（表单记录带 `model_code`）：表单设计器数据面板列出所属模型的字段，拖入/点击生成的控件以模型字段编码为绑定键，新拖入控件保存时写回模型；FormBindingCard「新建表单」自动归入流程已挂的模型。
  - 字段流向最终定为**单向：模型 → 表单 / 流程**。中间批（`6961ce2`）加的「表单字段写回流程变量」按钮 `SyncFlowButton`、`flowSync.ts`、`appendFlowVariables` / `refreshFlowVars` 已在 `587fda9` **删除**；表单头部改为「模型 · XX」chip 跳转模型设计。旧表单 `flow_code` 运行时绑定与未挂模型流程的手写变量仅为兼容保留。

- **表单设计器并入、运行时产物与版本管理（`97c1c42` / `393e005` / `6961ce2` 保留部分 / `d90ff2d` / `7a51f56`）**：
  - 表单设计器 React 版整树迁入 `designer/src/form/`（不引入 react-router / idb-keyval / html-to-image；vite/tsconfig `'@'` 别名指向该子树；双面板常驻 CSS 切换模式）；节点绑定表单通过扩展字段 `properties.form`（`start` / `user_task` 属性面板 `FormBindingCard`：下拉选 / 一键新建 / 跳设计），**内核定义模型零改动**。
  - 纯函数 `designer/src/form/features/form-designer/runtime/compileForm.ts`（`compileForm(doc, schemaFields?)`）把表单文档编译成 `input`（JSON Schema）+ `form_layout` v1：单选/下拉统一落 `select`（PUIForm 词表虽有 `radio` 但无渲染分支，落 `radio` 会退化成纯文本）；无 widget 实现的控件跳过并产诊断；条件必填只告警不进 `input.required`；`span` 取控件 `options.span` 缺省回落 PUIForm `defaultSpan`；分组标题切 sections。字段级规则接通：模型字段的静态必填与控件级必填或合并进 `input.required`，默认值控件级优先、回落模型字段默认（`rules.ts` / `runtimeStore.verify` 在预览中显示红星并在提交时报「此项为必填项」）。
  - 表单记录新增 `model_code` 与 `compiled` 字段（`form_routes._RECORD_KEYS` 放行并校验形状）；模型字段变更会 `recompileModelForms` **级联重算该模型下所有表单 `compiled` 并落盘**（修「改了字段必填，别的表单没重存就不生效」）；新端点 `GET /api/forms/{code}/runtime`（契约冻结清单 +1，无 `compiled` 返回 404 提示先保存）；「查看 DSL」抽屉加「运行时产物」页签。
  - 发布弹窗可填版本备注（≤100 字 → `history[].remarks`）；`VersionsDrawer` 版本历史列表 + 只读预览（`roundTripDoc` + `RuntimeForm`）+「恢复为草稿」（写回草稿并重算 `compiled`，不动历史发布快照）。
  - 运行时消费设计器表单：待办中心发起 `/api/form-model` 与详情 `/api/instance-detail/{id}`（input 补宿主业务字段 `reject_reason`）优先消费 `flow_code` 匹配、带 `compiled` 且 `updated_at` 最新的表单，无产物回退硬编码表单；脚手架模板 `/api/form-model` 增加 `?node=` 参数按节点 `properties.form` 精确查绑定表单（查不到才回退宿主默认表单契约），模板 manifest 版本 `6 → 7`。

- **设计器可用性、面板白名单与样式修复（`0f30391` / `459e0b0` / `981a478` / `6ea1310` / `587fda9`）**：
  - 左侧面板页签顺序改为**控件在前、字段在后**。内置控件面板走白名单 `BASIC_PALETTE_TYPES`（`designer/src/form/spec/index.ts` 的 `Set`，共 **19** 个：13 种基础控件 + 6 种布局控件，`paletteGroups` 只返回「基础控件」「布局控件」两组）——原版导出 46 种里地图/图片/手写签名/选人/关联表单等只有占位壳、运行时未实现的控件不再出现在内置组里；`spec/form-palette.json` 导出资产保持原样，旧表单已放的控件照常加载/渲染/编辑（守卫 `spec/palette.test.ts`）。`PalettePanel` 另用 `listControlPlugins()` 把注册的示例插件控件按各自插件分组追加显示。
  - 可用性与术语：未使用模型字段单击直接加绑定控件到画布末尾、已使用单击选中画布控件；界面「数据项」统一改称「字段」（含 `terminology.ts` 覆盖属性面板标签与弹窗标题，不改 spec 资产）；模型字段「必填」一键 Switch（写 `requiredFormula: 'true'`/清空，系统字段不给开关）；`sessionMemory.ts` 刷新后恢复当前 shell 模式与打开对象（localStorage，深链优先、readonly 嵌入不参与）；页面标题「procedo · 设计器」、流程空态修正与多余空 topbar 去掉。
  - 样式注入两条修复：① `index.css` 在 `main.tsx` / `embed.tsx` **最先 import**（修全局重置后注入压掉 `.fd-item` 等表单样式）；② 通配 `margin:0; padding:0` 归零从 `.procedo-designer *` 收缩到流程画布子树 `.procedo-designer.designer, .procedo-designer.designer *`（修压掉 antd `:where()` 按钮/表格样式），`box-sizing` 保留通用。`ConfigProvider` theme 补齐 PUI 品牌与语义色（品牌 `#1456f0` 等），`button.autoInsertSpace: false` 去掉「刷 新」中间空格。

- **引擎测试方法论第二批与对抗探索缺陷修复（`7a2d372`，已含于下方既有条目）**：见下方「结构矩阵清零」条目；当前变异探针清单经 `scripts/mutation_probe.py list` 实测为 **56 条**（F1–F12 等）。结构矩阵 56 格全清零、节点×事件 40 点与 service 策略 16 组合此前已覆盖。

- **AI 接入 Skill 完善与资产获取通道（`33637d3` / `9ff4422` / `fa7a7c9`）**：
  - Skill 强调接入前先与用户确认**基于什么组织架构与找人规则**，全程对用户讲大白话（文内新增「对人说话的规矩」禁词表）；随技能目录分发 `references/engine-mechanics.md`（给 agent 的引擎机制速查与术语翻译规则）与 `icon.png`（Skill 名仍为 `approval-workflow`）。
  - 大陆网络资产获取：`assets fetch` 补 `--index-url` 指定 PyPI 索引提示，接入引导补 Gitee 镜像 `https://gitee.com/teemo/procedo` 克隆通道；「发版后同步 Gitee 镜像（main 与 tags 一并推）」写入 `AGENTS.md` 协作纪律。

- **AI 接入 Skill 更名为 `approval-workflow`（2027-01-02，未发版）**：Skill 名与目录由 `procedo-integration`（`skills/procedo-integration/`）改为 `approval-workflow`（`skills/approval-workflow/`），直接点明「给应用加审批工作流」的用途；frontmatter `description` 补「审批工作流 / 工作流」触发词，正文与指引内容不变。注意：0.6.0 及更早 sdist 中路径仍是 `skills/procedo-integration/SKILL.md`。

- **表单设计器控件面板瘦身（2027-01-02，未发版）**：左侧「控件」面板只保留真正实现的基础控件（单行文本、长文本、日期、数值、单选框、复选框、下拉单选框、逻辑、附件、超链接、下拉多选框、电话、时间）与布局控件（分组标题、子表、描述说明、分割线、容器、标签页），外加 4 个示例扩展控件；原版导出的地图定位/图片/手写签名/选人/关联表单/计算公式/关联查询/单据号/按钮/OCR/电子签章/AI/系统字段/网页嵌入等只有占位壳子、运行时没实现，不再出现在面板里。`spec/form-palette.json` 保持导出资产原样，旧表单里已有的这些控件仍照常加载/渲染/编辑（向后兼容）；新增守卫 `designer/src/form/spec/palette.test.ts`。

- **引擎测试方法论第二批：结构矩阵清零 + 按表引导风暴 + 对抗探索修复（2027-01-01，未发版）**：结构矩阵最后 15 格「还没探」（驳回 × 循环；转办 / 加签 / 协办 / 咨询 × 并行分支 / 子流程 / 按数据展开的多实例子流程 / 循环）逐格补齐规则测试（`tests/semantics/test_structure_matrix_edges.py`），五张表不再有「还没探」的格子；新增按表引导的随机动作风暴（`tests/suite/test_random_storm_edges.py`，世界换成条件环回 / 并行分支 / 子流程 / MI 子流程，randomized 套件）。风暴与三族进程内对抗探索坐实两个真缺陷并修复：**①撤回重建 / 管理员激活的手动名单令牌（无来源节点）上发起驳回**，从「整笔实例挂起 + 一张无节点定位的故障单」改为干净的领域拒绝（`TaskNotAvailableError`，提示可办结或转办）——按钮列着「驳回」、按下去必须是一笔看得见的拒绝，不是挂起；**②子定义声明的实例级时限（定义顶层 `deadline`）经 `call_activity` 调起后不再被静默丢弃**——物化收口为共享管线（发起 / 单子 / 按数据展开 MI 子三处同权），到点照常按策略收口子实例、父流程随后照常继续。手册补三处：`node().runs` 数激活次数的口径（第 5 章）、子流程「等」＝子实例落任一终态、故障单 `cancel` 也会放行父令牌（第 8 章）、孤儿故障单补子流程形态说明（第 7 章）。变异探针清单 52 → 56 条（F9–F12）。两个语义分叉记待拍板（咨询软挂起推迟超时兜底 vs 手册「别拿 consult 挡超时」；驳回目标解析到闸门节点＝条件重评可能静默完结整单），判读全录 `docs_research/方法论第二批对抗探索判读-2027-01-01.md`（本地留档）。`API_VERSION` 与公开面不变。

- **AI 集成 Skill 改为接入手册（2027-01-01）**：`skills/approval-workflow/SKILL.md` 从 809 行的参考手册瘦身为约 170 行的操作指引——先读宿主代码、跟用户用业务话对齐流程、按「接进已有应用 / 从零新建」两条路走、按资产地图拿现成东西（`examples/`、`procedo.contrib`、脚手架、契约套件）、逐项长能力、按红线避坑、用场景脚本验收。字段全表与语义细节统一迁到 `docs/manual/`（预置调用器边界补进第 10 章、宿主待办六条契约补进第 13 章）；流程定义骨架一律指向 `examples/`。新增守卫 `tests/test_skill_guide.py` 钉住篇幅、指针、命令真实性与「定义不回流 skill」。对使用方式没有破坏性变化（触发方式不变；Skill 路径后随更名批改为 `skills/approval-workflow/`）。

- **AI 集成 Skill 补三条装配坑（2027-01-01，技能改造之旅对打的产出）**：`skills/approval-workflow/SKILL.md` 增「装包与取资产时三个容易踩的坑」——①装完立刻 `pip show` / 导入双查实装版本（镜像源会静默停在旧版且不报错，旧版还可能带着已修复的校验误报）；②`procedo assets fetch` 进的 vendor 是完整 sdist，其 `examples/`、`tests/` 会被宿主项目的 pytest 收集而报错，fetch 后立刻在 pytest 配置里排除；③vendor 用完即删（测试收集污染之外，sdist 根 `AGENTS.md` 会被部分 coding agent 当作本项目说明自动读入）。新增守卫 `tests/test_skill_guide.py::test_skill_keeps_setup_pitfalls` 钉住这三条；纯文档，无 API 与行为变化。

## 0.6.0 — 同步 / 异步收口与测试方法论落地（2027-01-01）

**升级前必读（相对 0.5.1 的不兼容点，`procedo.api` 升 `API_VERSION = "3.0"`）**：

1. **定义顶层 `invocation` 键已删除——写了即装载报错**（`ProcessDefinition` 是 `extra="forbid"`）。存量定义请删掉该键；它原本唯一的效果是对 `invocation: async` 的流程拒绝同步请求，现在同步请求（REST `body.sync=true` / MCP `sync=true` / CLI `--sync` / `start_process_result`）对任何流程都照常发起：命令内跑完 200 带结果信封，跑不完 202（`result: null`）。
2. **公开面删 `InvocationNotSupportedError`**（108 → 107 符号）。宿主若 `from procedo.api import InvocationNotSupportedError` 会 ImportError——该错误不再发生，删掉对应捕获即可。
3. **`RuntimeService.start_process_result(...)` 不再有 `sync` 参数**（它不再改变任何行为）。REST `body.sync` / MCP `sync` 入参 / CLI `--sync` **不变**。
4. **版本判定规则 R5「调用方式破坏」退役**（`BREAKING_RULES` 不再含 `R5_invocation`；编号不复用，`R6_response_contract` 保留原名——规则名是 `triggered_rules` 输出的一部分）。
5. **`call_activity` 节点的 `is_synchronous` 键已删除——写了即发布被拒**（新 ERROR `call_activity.legacy_is_synchronous`，`true` / `false` 一律）。它从未被引擎消费（运行期恒等待子实例结算），由两个真被消费的属性取代：`wait_for_completion`（缺省 `true`，父等不等子结算）与 `independent`（缺省 `false`，父被终止 / 取消 / 撤回时子是否一并取消）。**缺省值＝现行行为，存量定义不写新字段即零变化。** 新增设计期 ERROR：不等 + 绑树（`call_activity.detached_bound`）、不等却配 `output_mappings`（`output_without_wait`）、不等却配多实例提前收工（`mi_completion_without_wait`）、独立却配多实例提前收工（`mi_completion_with_independent`）。多实例 + 不等合法（保留：N 个子实例各自跑，父立即继续）。
6. **数据库迁移新增 `0013_instance_independent`**（`wf_process_instance.independent` NOT NULL；幂等加列、不回填）。表里已有实例行时 SQLite / PostgreSQL 都会拒绝无默认值的 NOT NULL 加列——按「开发早期、无老数据」前提处理，带实例数据的旧开发库请重建；空库与无实例行的库 `alembic upgrade head` 即可。
7. **外部 worker 的 Job 租约过期即拒汇报**（`complete_job` / `fail_job` 抛 `JobStateError`，不自动续租）。此前租约过期且无人重领时原持有者仍可交差；现在过期的活一律交还给下一次 `activate_jobs`。慢了一拍的 worker 会白干一次、需重投——按 `visibility_timeout_seconds` 留够余量。
8. **新 extra `procedo[callers]`**（httpx）：只在用预置 `http_request` 调用器例子时需要；`sql_execute` 只要核心依赖。核心 7 项依赖不变。
9. **`service_task` 节点新增可选 `retry` 字段**（无破坏性：不写即不重试，行为与修前一致）。

- **同步异步收口批 0 · 删除调用方式声明**：定义层 `invocation` / `Invocation` 类型、`invocation.sync.*` 设计期校验、`check_sync_subprocesses` 部署期核验（含 `BLOCKING_KINDS` / `blocking_nodes`）、`semantic_diff` 的 invocation 差异项、设计器「调用方式」节（`InvocationResponseSection` → `ResponseContractSection`，只保留响应契约）一并删除。设计稿 `docs/product/kernel-v2/sync-invocation-design.md` 保留并标注作废（`response` 契约与结果信封部分仍准确）。回归：`tests/test_sync_invoke_projections.py::test_spec_rejects_retired_invocation_key`。

- **同步异步收口批 1 · `call_activity` 两属性 + 锁过期校验**：可复用子流程两属性模型落地——四组合三种合法（等 + 绑树 / 等 + 独立 / 不等 + 独立）。**不等**＝发起即走：父令牌立即完成并路由、父实例可先 `completed`，子跑完只落 `sub_process_completed` 事件，不回传输出。**独立**子实例不参与父的撤回 / 终止级联（撤回、驳回、竞速落败、故障跳过、管理员取消 / 挪动 / 强制完成、实例完成收尾、terminate / cancel、实例时限——全部路径），自己的后代归自己的生命周期，`parent_id` 归属永不断链；父撤回重建会**再起一个**子实例、旧的独立子继续跑（要重跑干净请用绑树）。`independent` 在子实例创建时定格（父定义之后改版不影响已存在的子）。旧键 `is_synchronous` 设计期 + 部署期双保险显式拒绝（`pre_deploy_issues` 对两层同一条去重）；设计器子流程表单两个新开关（「等子流程办完再往下走」/「父流程被终止 / 撤回时，子流程继续跑」）。`JobService._leased_by` 补租约过期校验（见升级必读 7）。回归：`tests/semantics/test_subprocess_sync_async.py`（44 例）、`test_worker_jobs.py`（+2）、`test_alembic.py`（+2）。

- **同步异步收口批 2 · `service_task` 当场重试 + 预置调用器（contrib 例子）**：`retry: {"max_retries": 3, "backoff_seconds": 1}`——动作失败时在**同一命令内**原地重试：每次尝试包一层存档点并复原命令级缓冲（复原清单从 on_error 处置抽成 `engine/pipeline/command_mark.CommandMark`，两处单源），失败尝试写的变量 / 发的事件 / 变量血缘全部回滚（耗尽走 `continue` 也不随命令提交）；等待逐次翻倍、单次最多 60 秒，走真实时间不推进引擎时钟；全部失败才按既有 `on_error` 处置，错误与故障单消息带「已当场重试 N 次」。只治几秒内能完的抖动——重试期间流程事务不提交，长耗时 / 跨进程重启的活仍走 `create_worker_job` + `wait`。**幂等键字段不做**（去重责任在被调用方 / handler）。`procedo.contrib.callers` 新增 `sql_execute` / `http_request` 两个**实现例子**（不是契约、不做留痕、不新增事件）：复用 `register_handler`，参数里 `$name` 取实例变量，结果经 `write_to` 写回；凭据只从宿主传入的 Engine / Client 来（宿主 Client 默认请求头优先于流程参数同名头），SQL 走 `:name` 驱动绑定、允许任意 SQL，HTTP 不限制出网——安全提醒见模块 docstring 与 SKILL。设计器服务任务表单新增「失败重试」分组。回归：`tests/semantics/test_service_task_retry.py`（11）、`tests/test_contrib_callers.py`（10）。

- **todo_center 可挂载化（拍板 A 首批，2027-01-01）**：脚手架模板默认内置完整富待办页面（待办/已办/撤回/证据/发起弹窗 + PUIForm）——E 路由模块 `app/procedo_host.py` 改为纯 JSON 可挂载 router（新增 `api_prefix` 参数；不读写 `app.state`、不注册全局异常处理器、不占 `/`），H `app/main.py` 负责登录、业务发起、表单模型/详情合并与页面壳；外置页面壳 `static/todo-center/{index.html,app.js,todo-center.css}` 标 H（模板为源，`examples/todo_center/` 持逐字节副本并加守卫测试）。`examples/todo_center` 拆成 H 组装文件（支持注入外部 `engine` 与 `current_user`）+ 同字节 `procedo_host.py` + 外置静态目录，消除两套 E 路由与内嵌 HTML 字符串漂移。顺手修复默认模板 `/api/form-model` 只下发 `amount` 而 `/api/claims` 强制要求 `reason` 导致页面表单无法提交的断层（`reason` 在 H 表单契约补齐并仍写宿主业务表，不进流程变量）。模板版本升 `3`，`procedo-conformance.json` 默认路径与 `API_VERSION` 不变；`--with todo-center` 兼容保留（默认模板已内置，reference 副本仅供对照）。`designer` 子应用挂载与实例深链跳转留作下一批（见 `docs/product/todo-center-mountable-design.md`）。

- **todo_center 工作台完善（2027-01-01，按 `ui-system-design.md` §4/§5.3/§6，参考飞书 aPaaS 待办中心）**：页面壳扩成**四视图**——我的待办（assigned ∪ claimable）/ 我的已办（撤回）/ 我发起的 / 抄送我的，外加流程证据检索；筛选改为下划线 Tab（带计数，禁胶囊 Tab），侧栏计数与传阅未读红点、搜索、刷新。**列表**：节点 kind 色块图标（对齐 `flow.css` 色板）、单号/节点/发起人/到达时间、到期倒计时（临期橙、逾期红）、加急/候选池/冻结/传阅未读 3px 方角 Tag，全部取自服务端字段（前端不自造状态机）。**详情**：单据信息走 `PUIForm` 只读 `.pui-kv`（绝不用禁用输入框）；横向 Steps 按令牌轨迹着色（已走绿勾 / 当前品牌蓝 / 未到节点灰、驳回重跑同节点标 `×N`）；「流程与路由」按 §5.3 路由审计表列 **时刻 / 来源节点 / 条件公式 / 求值 / 选中线**，并展示**会签票数进度**（`N/M 票`，只计审批类 + `agree`/`reject` 表决行）；「审批记录」带表决统计（同意/驳回/参与人数）、头像时间线与领域事件折叠；冻结态（`paused`/`suspended`）显式提示并按服务端 `available_actions` 空集处理；动作区主按钮 + 「更多操作」下拉（转办/协办/咨询/加签），驳回弹窗理由必填红星 + 行内红字。**数据面（E）**：hostkit 新增 `cc_list` / `CcItem`；`TodoItem` / `DoneItem` / `CcItem` 携带实例事实（`business_key` / `start_user` / `instance_state` / `created_at`）；证据 `RouteItem` 增 `at` / `source` / `mode`、`HistoryItem` 增 `task_type`；E 路由新增 `GET {api_prefix}/cc` 与 `POST {api_prefix}/cc/{cc_id}/read`（传阅件独立于待办，已读显式标记、他人标记被引擎拒 409）。**H 面**：新增 `GET /api/my-instances`（登录人过滤 + 当前节点），`GET /api/instance-detail/{id}` 追加 `instance` 摘要与 `tokens`（票数进度）；页面 BOOT 增 `flow_name` / `node_kinds` / `node_order` 与 `routes.cc` / `routes.my_instances`，`app.js` **不再写死任何 `/api/...` 端点**（只认 BOOT.routes，C14 同源守卫补断言）。模板版本 `3`→`4`，参考实现逐字节同步；`API_VERSION="3.0"` 与公开面 107 符号不变。回归：`test_hostkit.py`（传阅面 + 实例事实 + 审计时刻/来源）、`test_todo_center_example.py`（+5：实例事实 / 我发起的 / 令牌面 / 传阅已读 / 证据时刻来源）、`test_todo_center_mountable.py`（静态壳视图与端点不写死守卫、`/work/cc` 前缀、生成项目新端点）。

- **todo_center 移动端入口 `/m`（2027-01-01，与桌面共用同一 BOOT 与 JSON 端点）**：H 路由新增 `GET /m`，页面壳落在 `static/todo-center/mobile.{html,css,js}`（H 归属，模板为权威源、示例逐字节副本）：底部四 Tab（待办 / 已办 / 我发起 / 我的），待办内按 全部 / 待我 / 候选池 / 抄送 筛选（传阅未读红点与 Tab 角标）；列表卡遵循移动端信息层级（流程 · 节点 + 相对时间、单号、到期倒计时、候选池「认领」、已办结果 Tag）；详情为全屏页——流程进度 Steps（令牌轨迹、驳回重跑 ×N）、会签进度（已投 N/M 票 + 每人一行：同意/驳回/待办，名单来自详情 `pending`）、候选池提示、只读单据（`input` + `form_layout` 单列 KV，金额千分位、空值 `—`、附件 chip）、路由决策（条件公式 / true·false·no_fact / 已选中）、操作时间线；底部动作条按 `available_actions` 渲染（同意/驳回/认领并办理/交回咨询/放弃认领/传阅已知悉/撤回），「更多操作」Sheet 承接转办/协办/咨询/加签；发起页按 `/api/form-model` 动态渲染移动端表单（必填红星、行内红字、顶部汇总 Alert，提交后跳「我发起」）。`GET /api/instance-detail/{id}` 追加 `pending`（未完结待办：会签待投名单 / 当前办理人）；桌面顶栏加「手机端」入口（带 `?as=` 同身份），移动「我的」页有回桌面链接；两页共用 `tokens.css`（移动端 `mobile.css` 只做触屏尺寸与布局，不改基座）。模板版本 `4`→`5`；`API_VERSION` 与公开面 107 符号不变。回归：`test_todo_center_example.py`（+1 `/m` 同源与静态资源、详情 `pending` 断言）、`test_todo_center_mountable.py`（移动壳逐字节副本、`mobile.js` 语法与端点不写死守卫、自定义前缀 `/work` 下 `/m` 同源、生成项目 `/m` 可达）。

- **designer 子应用挂载集成（2027-01-01，todo_center 详情 → 只读设计器）**：`examples/web` 新增 `create_designer_app(engine, ...)`——设计器 API 挂成独立子 FastAPI，宿主 `app.mount('/designer', ...)` 后路由 / `app.state` / `ProcedoError` 处理器都在子树内，不再覆盖宿主的错误映射与 state；前端 `mountProcedoDesigner` 的 `apiBase` 口径明确为 `/api` **之前**的前缀（同域根路径 `''`，挂 `/designer` 传 `'/designer'`，误写 `'/api'` 会拼成 `/api/api/...` 并在 `configureDesigner` 告警），配置每次从缺省值复位（修跨挂载粘滞）。`create_app(designer_lib_dir=...)` / `PROCEDO_DESIGNER_LIB` 显式挂载 `/designer-lib` 与 `/designer-demo`——删除按 `__file__.parents[2]` 猜仓库根的做法，目录不存在直接报错。脚手架模板新增 E 件 `app/procedo_designer.py`（示例逐字节副本）：`mount_designer(app, engine, register_routes=..., lib_dir=..., static_dir=...)` 组合子应用、前端产物与只读页面 `/designer-view?code=<定义 code>`，只有后端注册函数与产物目录都就位才下发 `BOOT.designer`（避免死入口）；模板 H 新件 `static/designer/view.html`（占位符由宿主替换）。参考实现 `examples/todo_center` 的桌面详情头与移动详情卡在 `BOOT.designer` 就位时渲染「查看流程图 ↗」，纯 URL 跳转（不嵌 React / 不共享前端 store），URL 只从 BOOT 取；`create_app` 缺省挂设计器（仓库内 `examples/web`，拷出后可用 `designer_register` 注入）。模板版本 `5`→`6`；`API_VERSION` 与公开面 107 符号不变。顺带修 `examples/web/json_files.resolve_json_path` 根符号链接误判（macOS `/var`→`/private/var`；内存库缺省草稿根曾把合法定义 code 误报 400「路径越界」）。回归：`examples/web/tests/test_web_designer_app.py`（4：子应用隔离 / 显式产物目录 / env / 坏目录）、`test_web_files.py`（+1 符号链接根）、`test_todo_center_mountable.py`（+4：子应用 + BOOT + 只读页、无产物不出链接、`designer=False`、生成项目接线），浏览器实测详情链接打开只读设计器加载 v1 发布版。

- **同步异步收口 · review 修复批（2027-01-01，三批落地后全量评审）**：
  ① **当场重试耗尽后保留错误类型与错误码**（正确性修复）——修前重试路径把 handler 抛的 `NodeError` / 其它 `EngineExecutionError` 子类一律包成裸 `EngineExecutionError`，出错连线与 `error_mappings` 按 `error.code` 分流时码退化成类名 `"NodeError"`、掉进兜底分支且实例照常完成（不配 `retry` 则正常）；现在引擎错误族原样抛、只往消息尾部补「已当场重试 N 次」。
  ② `sql_execute` 结果列值归一成 JSON 能装的形态——PostgreSQL 驱动的 `NUMERIC`（Decimal）/ `TIMESTAMP`（datetime）/ `UUID` / `BYTEA`（bytes）写进实例变量此前在 flush 时报 `not JSON serializable`（SQLite 测不出）；时间 → ISO 字符串、Decimal → 整数或小数、UUID / 字节 → 字符串。
  ③ `http_request` 的失败口径改为与文档一致的「非 2xx 即失败」——修前只拦 ≥400，不跟随跳转时拿到的 3xx 会被当成功。
  ④ 插件兼容声明 `REQUIRES_PROCEDO_API` 口径定稿为**主版本必须与门面相同**、次版本不得更高：仓内八处声明（`procedo/contrib` 六处 + `examples/rest`、`examples/web`）随批 0 的 major 升到 `"3.0"`，守卫改钉主版本（`tests/version_tuple.py::api_version_satisfies` 单源；此前只比 `<=`，门面升 major 时旧声明静默过关）。第三方插件声明若仍是 `"2.x"`，升级到本版后按新口径视为未验证——请对照「升级前必读」核对后改为 `"3.0"`。
  回归：`test_service_task_retry.py`（+3）、`test_contrib_callers.py`（+4：列值归一、独立事务不随流程回滚、SQLite 文件库写锁、3xx）、`tests/pg/test_contrib_callers_pg.py`（新，真 PostgreSQL 上的列值归一冒烟）、`test_plugin_compat.py`（改参数化 + 口径用例）、`examples/web/tests/test_web_api_surface.py`（+1）。

- **行为收紧与修复批（2027-01-01，测试方法论盘点与 agent 对抗探索产出）**：
  ① **暂停 = 拒绝所有动作，含传阅件标记已读**——此前 `mark_cc_read` 是冻结态下唯一放行的动作；现在与任务动作同口径（`实例已暂停，恢复后才可标记传阅件已读`，挂起同理）。
  ② **暂停恢复后待办上显示的到期时刻跟随定时任务一起顺延**（同一分钟数）——此前只有 Job 顺延、`due_at` 不动，前端倒计时会提前显示超时。
  ③ **会签否决条件进入节点即成立时按驳回处理**——`disapprove_exit` 可用变量写（如「金额 ≥ 1000 即否决」），一进节点成立即退回 `reject_target`，不再「标记否决却沿正常出线走」。
  ④ **入口防线六处修复**：转办 / 加签 / 协办 / 咨询拒绝空目标与空名单（此前会造出无人能认领的待办）；咨询未交回时协办交回不再被误拦；人工转办不得把会签一席并给本节点在办或已投票的人（超时系统改派保留「多席并一人」既有语义）；串行会签超时自动通过换棒后下一棒重新起时限窗口；驳回给未知目标抛领域异常 `RejectTargetMissing`（此前裸 `AssertionError`）；直派任务动作表不再列必然被拒的 `unclaim`（认领后的候选任务照列）。
  开发面：新增《引擎测试方法论》（`docs/product/testing-methodology.md`）与按需运行的业务规则变异探针 `scripts/mutation_probe.py`（52 条变异，`list` / `verify` / `run` 三命令；不进提交门禁）。

## 0.5.1 — 深链推进迭代化与回滚工作栈修复（2026-12-31）

纯补丁版本（bug 修复与内部健壮性提升，无升级动作要求）：`API_VERSION` 保持 `"2.0"`，`procedo.api` 公开面保持 **108** 符号不变，数据库迁移仍为单 head `0012_token_count_base`（库结构零变化）。

- **深直通链推进环迭代化（根治深链爆栈）**：路由完结段由约 7 帧/节点的递归环改为显式工作栈（`engine/pipeline/route_work.py`）LIFO 迭代推进，`route` 只决策与入队；调用栈深度与链长无关。实测 300 节点直通链在收紧栈上限 600 下完整跑完、千节点直通链完整跑完（全令牌落库完结）。两段式先全部停靠再逐个完结（`all` 汇聚不进盲窗）、`on_enter` 子树先于兄弟、竞速收尾推迟、嵌套链根「本链同步跑完再返回」等顺序语义与递归版逐帧对齐。
- **修复 `on_error` 回滚后的幽灵推进（正确性修复）**：修复上述工作栈迭代化在 Review 中发现的回归——`on_error="route"` / `"continue"` 进入段在存档点内触发推进后失败回滚时，Python 工作栈未随存档点截断，导致已回滚的普通出边分支被外层泵继续激活。现存档点恢复同步截断本区间新增工作项并复原处置出口表（不误删外层扇出兄弟项），嵌套链根异常亦只清理本链 mark 之上残余项。
- **收尾一致性**：最后一条出边先压完结批次占位再停靠（`on_enter` 子树严格先于本批竞速收尾）；工作项改游标推进消除宽扇出 O(N²) 切片拷贝；`RecursionError` 兜底错误文案对齐「子流程深嵌套或宿主行为递归栈溢出」（保留「流程推进深度超限」前缀）；`AGENTS.md` 精简为现行工程说明，逐批历史归档至 `docs/agents-history.md`。

## 0.5.0 — 内核瘦身与能力外移（2026-12-31）

**升级前必读（相对 0.4.0 的不兼容点）**：`procedo.api` 公开面契约升至 `API_VERSION = "2.0"`（仍 108 符号，但移除 `DirectoryStore`/`DirectoryError`）；组织目录参考实现、REST `/v2`、设计器后端、MCP stdio 壳全部移出 wheel 改为 `examples/` 参考工程；核心依赖从 12 项收敛到 7 项（`fastapi`/`uvicorn`/`mcp`/`apscheduler`/`alembic` 不再随默认安装带入，分别用 `procedo[jobs]`、`procedo[migrations]` 或自行安装）；飞书卡片参考线与 `procedo[conformance]` 的 `card` 配置段删除。数据库常规路径从 0.4.0（`0010_instance_result`）直接 `alembic upgrade head` 到 `0012_token_count_base` 即可；特殊 `stamped 0005` 库及退役表 `wf_designer_draft` 的处理见 `docs/integration.md`「库迁移」节。

- **修复二轮 Review 问题并补齐示例 CI**：`start_on_message.input_mappings` 求值结果统一归一为原生 JSON 类型（修前布尔值/布尔数组写入触发类型误拒或落库成 `[1,0]`）；共享 UI 基座 `form_layout.widget` 增加白名单双保险（渲染端词表 + 存储端点 422 校验）；`assets fetch` 回退链补捕截断 gzip 的 `EOFError`；conformance CLI 帮助文案对齐 13 判例 / 8 开关；移除死依赖 `cryptography`；四个示例工程测试套件（307 例）接入 CI。

- **版本定为 `0.5.0`**：避让 2026-12-30 已发布到 PyPI 的 `0.4.0`（原预置号撞号），`API_VERSION` 为 `2.0`，5 处 `procedo-reference` 版本戳同步 `@0.5.0`。`examples/rest` 缺 `apscheduler` 时改为降级启动：打 WARNING（提示 `procedo[jobs]`、`procedo tick`、`PROCEDO_JOBS=off`）并跳过内置轮询，HTTP 服务照常运行；内核 `jobs.start()` 仍抛原 `ImportError` 不变。补齐 `skills/procedo-integration/SKILL.md` 核心/extras 安装块、`procedo[jobs]`/`procedo[migrations]` 说明、四个新示例路径表与 `--with` 全选项；清理 `docs/integration.md` 已删 `wf_designer_draft` 行与旧 `procedo.directory` 路径、`_http_errors`/`oracle_rest` docstring 旧路径。

- **内核瘦身批 5：engine 按层拆 8 子包（内部布局重构，`procedo.api` 与对外门面不变）**：`procedo/engine/` 顶层 72 个业务模块按层迁入 `pipeline/`、`flow/`、`services/`、`records/`、`commands/`、`subprocess/`、`withdraw/`、`simulation/`（`records` 下 `task_records`/`token_records`/`token_children` 分别更名 `tasks.py`/`tokens.py`/`children.py`；`task_rework.py` 按 ⑯ 归 `withdraw/`）。包外深路径引用与测试 monkeypatch 字符串同步更新，无兼容 shim。核内核 `__name__` logger 名随模块路径变化（如 `procedo.engine.ops` → `procedo.engine.pipeline.ops`），按 logger 过滤日志的用户需同步。

- **内核瘦身批 4：ORM 布局收口（内部重构，`procedo.api` 不变）**：15 张运行时表的 Row 定义按域迁入 `procedo/persistence/tables/`（`base.py` 单独持共享 `Base`），`procedo.persistence.orm` 改为唯一显式再出口（含此前未再导出的 `RouteDecisionRow`）；删除 `procedo.persistence.orm_v2`，`persistence/variable_index.py` 留原位。表名与字段结构零变化。

- **内核瘦身批 3：核心依赖 extras 化与传输文档改判**：
  - 核心依赖收敛为 7 项（pyyaml、pydantic、sqlalchemy、typer、rich、cel-python、jsonschema）；`fastapi`、`uvicorn`、`mcp`、`apscheduler`、`alembic` 移出核心依赖。新增 `[jobs]`（APScheduler 后台轮询，未装时 `jobs.start()` 给出明确安装提示）与 `[migrations]`（Alembic）两个 extra，`[conformance]` 补入 `fastapi`（去掉 uvicorn 与 mcp extra 设计，示例所需传输库由宿主自装）。嵌入式 `ProcessEngine`、CLI、`procedo tick`、`jobs.tick()` 在无这五个包时照常可用（有子进程守卫测试）。
  - 文档改判收口：README / 手册 / API / integration 全部指向新示例路径（`examples.rest.app:app`、`examples.web.app:app`、`examples.mcp.server`），kernel-v2 spec §15 与 `surrounding-delivery-design.md` 同步改判并记《本期建设边界》backlog 附录。

- **内核瘦身批 2：传输面外移为示例工程（breaking，import 路径变更）**：
  - `procedo.contrib.rest`、`procedo.contrib.web` 与 `procedo.contrib.mcp.server` 移出 wheel，分别迁至 `examples/rest/`、`examples/web/`、`examples/mcp/`（随 sdist 分发；内核找人/运行语义与 `procedo.api` 公开面不变，`API_VERSION` 保持 `"2.0"`）。
  - 词汇装配插件移至 `procedo.contrib.vocabulary`（原 `procedo.contrib.web.vocabulary`）；`procedo.contrib.mcp` 不再导出 `build_server`/`create_engine`，改为从 `examples.mcp.server` 导入或直接起 `python -m examples.mcp.server`。
  - 启动方式更新：REST `uvicorn examples.rest.app:app`，设计器后端 `uvicorn examples.web.app:app`，MCP stdio `python -m examples.mcp.server`（均需拷入宿主或从 sdist 根运行）。
  - `procedo scaffold new --with` 新增 `org-directory`、`rest`、`web`、`mcp` 四个参考工程选项，自动拷入 `reference/<name>/`（不含其测试目录）并在锁文件 `references` 记录版本戳。

- **内核减法批 1（破坏性变更，`procedo.api` 升 `2.0`）**：
  - 组织目录参考实现 `procedo/directory/` 整体外移至 `examples/org_directory/`（独立 `Base`、仅 6 张目录表，自带简化版 `open_directory`，随 sdist 不进 wheel）；公开面删除 `DirectoryStore`/`DirectoryError`，新增会话/存档点助手 `active_session_for`/`savepoint`（108→108 符号）。节点找人仍走 `EngineConfig.org` 端口（`CoreOrgDirectory`/`OrgDirectoryLike`）不受影响。
  - 设计器草稿移出内核：删除 `wf_designer_draft` 表、`DesignerDraftRow`、`engine/designer_drafts.py` 与 Alembic `0005_draft_layout`（链改为 `0004_drop_agent → 0006_event_order`）；web 面改为文件草稿（`<drafts_root>/<code>.json`，`spec` 与 `layout` 分字段，发布成功删文件、再存 `seq` 从 1 起）。`docs/integration.md` 的 0.4.0 升级与 `stamped 0005` 恢复说明已用真实 v0.4.0 库实测修正（URL 归一 + `stamp --purge`）。

- **移除飞书卡片集成线（2026-12-31 拍板：内核打磨优先，IM 卡片适配不再随仓交付）**：
  删除 `examples/feishu_card/`（卡片适配器 + 移动 H5 参考实现）与 `hostkit.card_receipt`/`CardReceipt`
  回执面（随适配器移除后零消费）。conformance 契约套件同步收口：C13 `card.callback_safety`
  判例与 BadHost `card_no_authz` 开关删除（判例总数 14→13、开关 9→8），`app.routes.card` /
  `app.card` 配置段与模板 C13 豁免一并移除——0.4.0 时代配过 `card` 段的 `procedo-conformance.json`
  升级后请删掉该段（`extra="forbid"` 会拒收未知键）。scaffold 脚手架与 `todo_center` 参考实现不受影响。
  内核引擎（含从飞书 aPaaS 对拍借鉴的同步调用/出错处理/变量赋值节点/循环 items 语义）不受影响。

## 0.4.0 — 核心引擎周边工程交付体系（2026-12-30）

本批只加周边插件位与辅助资产，**流程引擎内核与 `procedo.api` 公开面符号未改动**（公开面快照守卫保持原样）。

### 交付分层口径（最重要，先看这里）

- **进 wheel（`pip install procedo` 即得）**：
  - `procedo.contrib.hostkit`：无头宿主助手（待办/已办查询、动作标签 `ACTION_SPECS` 与 `describe_actions`、越权守卫 `may_act`、卡片回执 `card_receipt`、错误到 HTTP 映射、审计三面证据）。参考实现与 REST 共用 `_http_errors` 映射，REST 行为不变。
  - `procedo.contrib.conformance`：**可执行宿主契约套件**（14 条判例 C1–C14，含 C13 卡片回调安全与 3 秒预算）。world 测试夹具随 wheel 分发，开箱可跑；CLI `procedo conformance run` 不依赖 pytest，CI 入口 `pytest --pyargs procedo.contrib.conformance`。
  - `procedo.contrib.scaffold`：`procedo scaffold new/check/apply` 与 `procedo assets fetch` 命令代码。
- **不进 wheel、随 sdist（源码包）分发**（用 `procedo assets fetch` 按当前已装引擎版本取回解包，拷进项目再改）：
  - `examples/todo_center/`：Web 待办中心参考实现（已改薄为调 `hostkit`，新增已办列表与撤回面 `/api/done`、`/api/done/{id}/withdraw`，首行带 `# procedo-reference: todo_center@0.4.0` 版本戳）。
  - `examples/feishu_card/`：**新增**飞书卡片参考适配器 + 响应式移动审批 H5（outbox 幂等推卡与池展开、验签、`open_id` 身份映射、先回执后更新卡片、30 分钟 token 2 次频控、卡片有效期与复杂动作引导 H5；四模块首行带版本戳）。不做通用 IM 抽象层，跨 IM 抄写清单写进 SKILL。
  - `scaffold/templates/python-fastapi/`：脚手架项目模板（`manifest.json` 区分 E 引擎接线面与 H 宿主业务面）。
  - `designer/`：设计器前端源码与预构建 `dist-lib/` 产物。`--with designer` 只记来源与取法，不自动拉取拷贝前端源码。
- **sdist 瘦身**：排除 `designer/node_modules`、`designer/dist`、`designer/.vite`、`*.tsbuildinfo` 等（从约 15MB/3300+ 文件降到约 2MB/700 文件量级），但有意保留 `designer/dist-lib`（约 668KB）供免 Node 宿主直接使用。有打包守卫测试 `tests/test_sdist_contents.py` 钉住口径。

### 新增命令与 extra

- `procedo assets fetch --dest <目录> [--version V] [--index-url URL]`：只下载解包 sdist 绝不安装；三级取包链（PyPI JSON API → PEP 503 simple HTML 直链 → `pip download --no-deps --no-binary :all:`），适配 uv venv 默认无 pip 模块的环境。
- `procedo scaffold new <目标目录> [--from 解包目录] [--with todo-center] [--with designer]`：生成带 `.procedo/scaffold.lock.json` 的项目骨架。
- `procedo scaffold check [项目] [--from 新解包目录] [--format text|json]`：四态检查（未变/上游变/本地改/冲突）。
- `procedo scaffold apply [项目] --from 新解包目录 [--dry-run]`：只快进「上游变了且本地未动」的 E 文件；要求 git 工作区干净（`--dry-run` 除外），H 文件与冲突绝不覆盖。
- `procedo conformance run -c 配置.json` / `procedo conformance selftest`：跑契约判例 / BadHost 自检（9 个开关：8 个精确各杀 1 条，`everything_500` 杀 C8+C12）。
- 新增 extra **`procedo[conformance]`**：`pytest>=8.0`、`httpx>=0.27`。
- `unavailable` 口径：判例因未配置可选端点等不可用**默认算失败**；仅在配置 `waivers` 写非空理由后豁免（报告 `ok=True` 但列出 `waived` 未覆盖项）。

### 文档与 SKILL

- `skills/procedo-integration/SKILL.md`：新增「周边工程怎么取」章节（版本对齐、`procedo assets fetch` 与 `scaffold` 用法、解包路径表、三条纪律一条禁令、契约套件与豁免口径、跨 IM 抄写清单），并在 description 加入周边工程触发词。
- `docs/manual/13-surrounding-assets.md`：新增内核手册第 13 章，逐字段说明配置、锁文件与未实测边界。

### 撤回语义对齐说明（与并行重构 v3 对齐）

C12 判例 ID 为 `withdraw.own_only_and_one_vote`：判据为「仅本人可撤自己的 `approval+agree` + 一票一撤 + 追加 `withdrawn` 行不改原票 + 源节点重建/下游重跑」，**不包含已废弃的「下游有进展则 409」闸门**。下游外部副作用幂等补偿归宿主（建议走 outbox 事件消费）。

### 本批未实测项（使用前请自行在目标环境验证）

- 公网 PyPI 真实 `procedo assets fetch`（本地 HTTP 模拟服务 + 单测覆盖三条链路，未连公网 PyPI）。
- PostgreSQL 下套件引擎与宿主引擎同库并发写（已在 SQLite 文件库验证，未跑 PG URL 套件）。
- 真实飞书租户的公网卡片收发与回调（沙箱无租户凭证；验签、卡片 JSON、裁决与回执链均已本地实测）。
- Node / 跨栈非 Python 参考实现（拍板明确暂不处理）。
