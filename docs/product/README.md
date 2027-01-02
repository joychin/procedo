# 产品与设计文档地图

> **先分清你要哪一类文档：**
> - **你要查「现在这版代码到底怎么用、有哪些参数、报错怎么处理」** → 看
>   [使用者手册 01–13](../manual/README.md)、[公开 API 参考](../API.md)、
>   [部署与集成说明](../integration.md) 和 [CHANGELOG](../../CHANGELOG.md)。这几份已按当前代码逐条实测核对。
> - **你要追溯「某个功能当初为什么这样拍、后来改过几轮」** → 才读本目录（`docs/product/`）。
>   这里保存的是**产品范围草案与专题设计稿的历史留档**：正文保留当时拍板时的原话与中间方案，方便还原决策过程。
>
> 重要提醒：
> 1. 下文各篇的「状态：已拍板 / 已实施 / 范围权威」指的是**它成稿当时的状态**，不等于「逐字等于今天的代码」。
>    项目迭代很快，同一主题常有后续批次推翻或精简早期设计；各篇文首已补「对照当前代码的阅读说明」指出主要差异。
> 2. 真正的产品范围增减与 backlog 拍板权威在**仓库外**的《本期建设边界》（不入 git，本机路径见根 `AGENTS.md`）。
> 3. 工程构建、门禁、包地图与现行待办看根目录 [AGENTS.md](../../AGENTS.md)；AI 接入手册看
>    [skills/approval-workflow/SKILL.md](../../skills/approval-workflow/SKILL.md)。

## 两篇早期「范围权威」（历史基线，读时配合文首差异说明）

| 文档 | 当时管什么 | 今天怎么读 |
|---|---|---|
| [engine-v1/00-收敛版产品定义.md](engine-v1/00-收敛版产品定义.md) | 产品 v1：可独立部署的流程引擎（REST+MCP 双开放、目录、平台权限、Console 任务页）；01–11 为各域展开 | **愿景与早期范围参考**。今天内核已回归「嵌入式 Python 库 + 可外移插件」定位：登录/鉴权归宿主；组织目录可插拔（Core 协议 + YAML/DB 实现）；REST `/v2`、设计器后端已移到 `examples/`；MCP 工具现为 **21** 个（不是早期写的 19 个）；Console 独立控制面未作为 wheel 交付 |
| [kernel-v2/spec.md](kernel-v2/spec.md) | 内核 v2 说明书（v2.3，含数十轮修订附录）：节点、表达式、事件、接口、表结构 | **内核语义演进的主线索，但仍非逐字现行**。如顶层 `invocation`、`is_synchronous` 后来已删，`prev_task` 可用位点收紧，`service_task.retry` 后加，包结构也已拆成 `engine/` 八子包——差异已列在该文文首与手册里 |

## 周边工程、UI、表单/模型设计器与测试方法（多已落地，部分有后续修正）

| 文档 | 主题与当前落地状态 |
|---|---|
| [surrounding-delivery-design.md](surrounding-delivery-design.md) | 周边工程交付形态（hostkit / 可执行契约 conformance / 参考实现 / 脚手架与锁文件 / 随 sdist 分发）。**批 1–3、5 全部实施完成**；批 4（飞书卡片移动审批）已整批移出仓库，C13 与第 9 个自检开关随之删除，现为 13 判例、8 开关。当前公开面版本与模板清单号已有更新，文首有差异表 |
| [scaffolding-plan.md](scaffolding-plan.md) | 脚手架早期三批计划（业务蓝图 / 待办中心 / Mermaid+designer 配方）——前身文档，后续演进为上面的周边交付设计；文首注明了 `--with` 现有 6 个值及各自真实行为 |
| [ui-system-design.md](ui-system-design.md) | 配套工程统一 UI 规范：品牌深蓝 `#1456F0`、`--pui-*` Token、`.pui-*` 纯 CSS 组件、`input` + `form_layout` 双层模型（分离存储、合并下发）。四视图与 `/m` 已落地；另补了 PUIForm 词表有 `radio` 但无渲染分支（所以 `compileForm` 单选落 `select`）以及设计器样式注入顺序的注意事项 |
| [todo-center-mountable-design.md](todo-center-mountable-design.md) | `todo_center` 可挂载化（E 纯 JSON 路由 `build_router` 与 H 页面壳分离）+ designer 子应用隔离挂载，两批均已落地。文首补了 `manifest` 版本、`/` 与 `/m` 内置情况和后续表单产物接入差异 |
| [designer-form-integration.md](designer-form-integration.md) | 表单设计器并入 + 运行时编译产物 + 模型驱动 + 收尾批次的**逐批实录**。中间经过多轮方向调整，最终状态以文首「当前最终状态速览」表为准（三模式、模型→表单/流程单向字段流、`SyncFlowButton` 已删、19 内置白名单+4 示例插件、两条 CSS 铁律） |
| [designer-plugin-plan.md](designer-plugin-plan.md) / [designer-simulation-plan.md](designer-simulation-plan.md) | 设计器定位与模拟补全的历史计划。定位后来从「只看/审计插件」扩展到可编辑三模式工作台；模拟试跑现行行为（`simulated=True` 落库但默认隔离）见手册 07 |
| [testing-methodology.md](testing-methodology.md) | 引擎测试方法论：规则写成一句业务话、一正三反、只断言用户看得见的、改坏实现验证测试会变红、五张表盘规则。现行探针清单为 **56** 条，五张结构表无未探格；还没做的收尾项写在附录 E 尾部与文首提示 |

## `kernel-v2/` 专题设计稿（按主题分组）

- **表达式、变量与取人**：[expression-dataface.md](kernel-v2/expression-dataface.md)（节点事实与注入清单）、[variable-io-api.md](kernel-v2/variable-io-api.md)（变量读写与历史）、[candidate-expression-design.md](kernel-v2/candidate-expression-design.md)（候选槽表达式）、[p0-1-cel-poc.md](kernel-v2/p0-1-cel-poc.md)（CEL 库选型验证）。
- **节点与生命周期**：[wait-node.md](kernel-v2/wait-node.md)（`wait` 节点）、[multi-instance-call-design.md](kernel-v2/multi-instance-call-design.md)（多实例子流程与按数据展开）、[assign-and-error-handling-design.md](kernel-v2/assign-and-error-handling-design.md)（赋值节点、出错分支与后续 `retry`）。
- **部署、模拟、同步与开放面**：[deploy-validation-design.md](kernel-v2/deploy-validation-design.md)（部署校验分层）、[simulation-dryrun-design.md](kernel-v2/simulation-dryrun-design.md)（模拟试跑分层）、[sync-invocation-design.md](kernel-v2/sync-invocation-design.md)（同步调用与 `response` 契约——**顶层 `invocation` 部分已作废**并有专文声明，保留的 `response`/`FlowResult` 仍现行；`call_activity` 子流程同步与否另用两属性表达）、[openface-plugin-design.md](kernel-v2/openface-plugin-design.md)（REST/MCP 插件位——后经历内核瘦身外移，文首有路径对照）。
- **行为契约与撤回重构**：[behavior-withdraw-redesign.md](kernel-v2/behavior-withdraw-redesign.md)（v3 撤回设计，已实施）、[behavior-contract-review-report.md](kernel-v2/behavior-contract-review-report.md)（S0–S5 契约评审整改报告）。
- **调研与排期**：[delta-industry-benchmark.md](kernel-v2/delta-industry-benchmark.md)（主流引擎机制对拍，外部做法不等于 procedo 已采纳）、[kernel-v2-plan.md](kernel-v2-plan.md)（早期实施排期，纯历史）。

## 已归档（被取代，只为追溯）

- [archived/](archived/README.md)：`agent-gateway-v1`（审批网关 v1 产品包，含一个可直接用浏览器打开的静态原型 HTML）。已被 `engine-v1/` 取代；文中引用的旧代码接口（如 `ProcessEngine.execute`、`EngineConfig.notifier`）早已不在，别按它写代码。
