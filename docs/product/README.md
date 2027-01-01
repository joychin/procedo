# 产品文档地图

`docs/product/` 是产品与内核的**范围权威**（改敏感区前先读；与代码注释/其他文档
冲突时以这里的现行文档为准）。维护者向——使用者请回 `docs/manual/` 与
[skills/procedo-integration/SKILL.md](../../skills/procedo-integration/SKILL.md)。

## 现行范围权威（改范围先看这两篇）

| 文档 | 管什么 |
|---|---|
| [engine-v1/00-收敛版产品定义.md](engine-v1/00-收敛版产品定义.md) | 产品 v1：可独立部署的流程引擎（REST+MCP 双开放、目录与权限、任务页）；01–11 为各域设计（部分条目已被后续批次修订，以文内批注为准） |
| [kernel-v2/spec.md](kernel-v2/spec.md) | 内核 v2 范围权威（v2.3）：节点语义/表达式位点/事件面/API·REST·MCP 面/附录各轮修订 |

## 设计稿（已批准的实施设计，实施后状态行会标注）

- [scaffolding-plan.md](scaffolding-plan.md)：AI 集成脚手架三批（业务蓝图/待办中心/Mermaid+designer 配方）
- [surrounding-delivery-design.md](surrounding-delivery-design.md)：核心引擎**周边工程的交付形态**
  （hostkit 无头助手 / 可执行契约 conformance / 参考实现 / 脚手架与锁文件）——
  九条拍板已定（2026-12-30）；**批 1–3、5 全部实施完成（2026-12-30）**：hostkit（进包）+
  conformance 13 判例（进包、`procedo[conformance]`、BadHost 8 开关自检）+ scaffold new/check/apply
  与 `assets fetch` + SKILL/手册 13 章/CHANGELOG 收口；**批 4（飞书卡片移动审批）按 2026-12-31
  拍板整批移出仓库**（内核打磨优先，IM 卡片适配线不再随仓交付）；
  口径＝周边工程资产不进 wheel、**随 sdist 分发**（`procedo assets fetch` 取回，版本戳与锁文件防漂移）
- [ui-system-design.md](ui-system-design.md)：配套工程统一 UI 体系（飞书 aPaaS / Semi 风，品牌深蓝 `#1456F0`）——
  `--pui-*` Token 与 `.pui-*` 纯 CSS 组件、流程设计/展示规范、`input` + `form_layout` 表单双层模型
  （`form_layout` 独立存储、合并下发、缺省自动降级）；基座落 `scaffold/templates/python-fastapi/static/pui/`（E 归属）；
  **2027-01-01 待办中心工作台完善批已按本文落地**（四视图、富列表、Steps、路由审计表、会签票数、传阅已读；
  移动端入口 `/m` 同源共用 BOOT 与 JSON 端点）
- [todo-center-mountable-design.md](todo-center-mountable-design.md)：周边落地顺序（先 `todo_center` 后 `designer`）
  与 `todo_center` E/H 可挂载化——E 路由模块单源、`static/todo-center` 独立页面壳、H 登录/业务/表单注入
- [designer-simulation-plan.md](designer-simulation-plan.md) / [designer-plugin-plan.md](designer-plugin-plan.md)：设计器定位与模拟补全（主体已落地；批 3 排练面已于 2026-10-18 移除，见计划文首注记）
- [designer-form-integration.md](designer-form-integration.md)：表单设计器并入流程设计器（2027-01-01 落地）——
  procedo 表单设计器整体迁入 `designer/src/form/`，流程/表单双模式统一外壳；
  表单文档落 `/api/forms`（`<definitions_dir>/forms/`），流程经节点 `properties.form` 引用；
  表单数据项面板合并绑定流程的变量（字段与流程变量同名同源）；**运行时产物已接**：
  compileForm 把文档编译成 `input + form_layout` v1（PUIForm 渲染），存记录 `compiled`、
  经 `/api/forms/{code}/runtime` 下发，todo_center `/api/form-model` 已消费（节点级任务表单留待下批）；
  **第五批加模型（字段）设计**：/api/models + 模型驱动（表单归模型、流程挂模型、模型字段同步成流程变量）+ UI review 修品牌蓝/按钮/限宽
- [kernel-v2/](kernel-v2/)：各专题设计稿——表达式数据面（expression-dataface）、变量读写面
  （variable-io-api）、等待节点（wait-node）、多实例子流程（multi-instance-call-design）、
  部署校验（deploy-validation-design）、模拟试跑（simulation-dryrun-design）、
  候选表达式（candidate-expression-design）、行业对拍基准（delta-industry-benchmark）、
  CEL PoC 决策（p0-1-cel-poc）、开放面设计（openface-plugin-design）
- [testing-methodology.md](testing-methodology.md)：**引擎测试方法论（2027-01-01 拍板）**——每条业务规则写成一句话，
  配一个正例和三个反例；测试只断言用户看得见的东西；写完把实现改坏，确认测试会红；用五张表盘规则是否列全。
  正文一屏，证据与拍板记录在附录；首批已补 10 条测试
- [kernel-v2-plan.md](kernel-v2-plan.md)：内核 v2 实施排期（历史）

## 已归档（被取代，只为追溯）

- [archived/](archived/README.md)：agent-gateway-v1（审批网关 v1，被 engine-v1 收敛版取代）
