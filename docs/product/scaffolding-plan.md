# 脚手架计划：AI 生成应用时的 procedo 辅助设施

> **阅读说明（2027-01-02 对照代码补注）**：本文是 2026-12-28 的早期三批计划，后来演进并扩展为
> [surrounding-delivery-design.md](surrounding-delivery-design.md) 和手册第 13 章。现行脚手架事实：
> - `--with` 有 **6** 个可选值：`todo-center`、`designer`、`org-directory`、`rest`、`web`、`mcp`（不是只有本文写的那两三个）。
> - 默认模板（清单版本 `version: "7"`）的 `/` 桌面页与 `/m` 手机页**本身就已经内置完整待办中心**；`--with todo-center` 只是把参考实现另拷到 `reference/todo_center/` 供对照；`--with designer` 不下载也不拷源码，只在锁文件记 `designer` 版本并打印取法提示。
> - 模板内置流程为 `flows/expense_claim.json`（`expense_claim`），表单支持节点 `properties.form` 绑定的设计器 `compiled` 产物（仅 `/api/form-model` 消费）。
> - 详细命令与行为说明以 `scaffold/templates/python-fastapi/README.md` 和 `docs/manual/13-surrounding-assets.md` 为准。

> 状态：**批 1–3 已落地**（2026-12-28：批 1=bc26da2 动作表修正+7f8423f 蓝图
> +886caf7 恢复提交【被并行提交 b951782 旧树误退后原样重提】；批 2=09a4afa
> 待办中心参考实现；批 3=64ce575 Mermaid 导出）。终局 DoD=重跑冷启动对打
> 对比首次，见 §3。（2026-12-28 用户三连拍板：①三批全做，Mermaid 公开面符号放行；
> ②designer 走**源码分发**——它是要被开发者改造的，不做 dist 分发，配方指向仓库
> `designer/` 源码（shadcn 式拷改）；③`available_actions` 修正按守卫实际行为对齐）。
> 上游动机见 `plugin-framing-retired…`（AI 生成应用时把 procedo 引入当 BPM 引擎）；
> 依据=冷启动对打记录（opencode 一次通过；本地留档、不入库）
> 与多智能体对打的已坐实发现（`available_actions` 不反映咨询软挂起等）。

## 1. 目标与形态

**目标**：coding agent 在生成应用时，除了把引擎装进去，还能「方便地」得到三样它自己
做不好或做不对的东西——业务表怎么建、待办中心长什么样、流程图怎么看。

**形态裁定**（三条，均沿用既有结论）：

| 设施 | 形态 | 理由 |
|---|---|---|
| 业务表结构 | **蓝图**（参考 DDL + 关联纪律），进 SKILL.md | 对打里 AI 凭感觉建表；这是最容易漂、后果最持久的部分 |
| 待办中心 | **契约 + 单文件参考实现**，AI 抄改 | 栈五花八门，组件包覆盖窄且要维护版本兼容；shadcn 路线＝分发源码（用户 2026-10 调研结论） |
| 流程图可视化 | **两层**：Mermaid 文本导出（轻）+ designer 只读嵌入（重） | Mermaid 从零做（全仓零命中）；designer 嵌入入口 `mountProcedoDesigner` 与 `register_designer_routes` 已现成，只差配方 |

**不做**：跨框架组件包；schema 渲染式低代码运行时（amis 路线，已否）；任何一样进内核。

## 2. 批次

三批，每批独立可提交、可验证。批 1 是地基（批 2 依赖它踩出的毛边清单），批 3 独立。

### 批 1：业务蓝图 + `available_actions` 修正

**交付**
1. SKILL.md 新节「业务数据怎么摆」：参考 DDL（单据表带 `instance_id`、`claim_no` 业务键）、
   四条纪律（单据本体在业务库 / 流程变量只放路由判断要的字段 / 列表状态列可冗余但
   以引擎为准 / 关联只靠 `instance_id`，禁止双写「现在轮到谁」）。
2. `available_actions` 修正：咨询软挂起中的主任务不再列 `complete/reject/transfer`
   （与守卫实际拦截一致）。这是**引擎行为变化**，带回归测试，注明来源（多智能体对打发现②）。

**验证**：DDL 在 DoD 脚本里真建表真跑；修正前红/修正后绿的回归钉子；
`tests/suite/test_node_features_cover_engine_kinds` 等既有守卫不动。

### 批 2：待办中心契约 + 单文件参考实现

**交付**
1. SKILL.md 新节「待办中心契约」——必须满足的六条：按登录人过滤（`list_tasks(assignee=)`）；
   动作按钮**只从 `available_actions` 渲染**；候选池任务先认领再办；驳回理由必填并经
   `variables` 回写；`actor` 取自登录态不收客户端裸传；越权一律 403。
2. `examples/todo_center/`：**单文件** FastAPI 参考实现（一个 `.py` + 一个内嵌 HTML），
   不引前端构建链；六条契约逐条落实；跑起来就是一个能用的待办页。
3. 「证据页」模式：把冷启动对打里 AI 自己发明的证据页收编——`task_history` + 
   `route_decisions` + `events` 三面合成一页「谁在什么时候批的」。进 SKILL.md。
4. 参考实现踩出的 `available_actions` / 任务面毛边清单（只记录，不在本批修）。

**验证**：参考实现配 pytest（TestClient 走六条契约各一例 + 越权 403）；
DoD＝另一个 agent 只拿 SKILL.md + 参考实现，把待办中心装进批 1 的蓝图应用。

### 批 3：流程图两层

**交付**
1. **Mermaid 导出**：`procedo.api` 增 `export_mermaid(definition) -> str`（纯函数，公开面
   +1 符号，快照测试同步）。节点→框、连线→箭头、条件边标公式、默认边虚线、分支/会签
   用 subgraph 或标注。**只读投影**（既有裁定：Mermaid 绝不当定义格式或导入来源）。
   配 CLI `procedo graph <file>`。守 300 行红线。
2. SKILL.md「流程图怎么看」：轻选项 Mermaid（嵌任意页面，零依赖）；重选项 designer
   只读嵌入——`register_designer_routes(app, engine)` + 前端 `mountProcedoDesigner('#el',
   { apiBase, mode:'readonly', definitionCode })`；写明三条边界（模拟实例落宿主库→
   传内存引擎 / CORS·鉴权归宿主 / 需先 `npm run build:lib`）。
3. （可选，按需）designer README 增「嵌进宿主应用」一节。

**验证**：Mermaid 输出过语法校验（对全部 examples 模板生成，人工抽看一张）；
公开面快照/死符号守卫全绿；嵌入配方在 DoD 应用里真挂一次。

## 3. 验证总纲（三批共用）

- **每条配方先探针后落笔**（沿 SKILL.md 批纪律）。
- **端到端 DoD**：三批完成后，重跑一次冷启动对打（opencode + deepseek-flash，同沙盒，
  这次把 `skills/` 和 `examples/todo_center/` 一起给），对比首次：耗时、Traceback 数、
  是否用上蓝图/参考实现、建表是否照抄。**这是本计划唯一的成败判据。**
- 五道门全绿才提交；回归测试带来源。

## 4. 风险与未决

| 项 | 说明 | 处置 |
|---|---|---|
| `available_actions` 修正面有多大 | 咨询软挂起只是一例；多智能体对打还发现「终态再操作 404 非 409」等。本计划只修有守卫实证的这一处 | 批 2 的毛边清单收口后再议 |
| Mermaid 语义表达力 | 会签/多实例子流程在 Mermaid 里只能标注不能表达 | 定位就是「看一眼长什么样」，审细节走 designer |
| designer lib 产物 | `dist-lib` 在本地有、不在 git | **已拍板：源码分发**——配方指向仓库 `designer/` 源码，开发者拷贝改造（shadcn 式），不做 dist 进包 |
| Node 宿主 | 待办中心参考实现只覆盖 Python | SKILL.md 已如实写明限制；不在本计划扩 |
| 范围变更 | 三项都是新增辅助设施 | 记《本期建设边界》backlog |

## 5. 拍板记录（2026-12-28，全部已定）

1. **三批全做**；Mermaid 公开面符号（`export_mermaid`）放行。
2. **designer 源码分发**：用户裁定「最好源码给出去，因为 designer 是要被开发者改造的」——
   不随 pip 包发 dist，配方写「拷 `designer/` 源码进你的应用改」。
3. **`available_actions` 修正按守卫实际行为对齐**（等咨询时不列 complete；理由：意见没
   回来就不该显示「能办结」，放宽守卫语义不对）。
