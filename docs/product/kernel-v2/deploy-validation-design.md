# 部署校验分层设计稿（A11，v2.3 第三批——待动工）

> **阅读说明（2027-01-02 对照代码补注）**：标题里的「待动工」是成稿时状态，正文表格已写明**已实施（第十一轮）**。
> 现行入口与口径：`engine.repository.assert_deployable(d)`（拦 ERROR）与 `pre_deploy_issues(d)`（查全部问题）；
> `EngineConfig.strict_deploy_validation` 默认 `False`。两个容易踩的点：
> ① 裸 CLI `procedo validate` 是**纯文件设计时校验**（不加载组织函数，因此 `manager_of` 等组织函数会报
> `expression.function.unknown` WARNING），且只要有任何 ERROR 或 WARNING 就退出码 1；
> ② 裸 CLI `procedo deploy` 也不装组织函数，只把定义快照存进库（实测含 `manager_of` 的定义 CLI 可发布成功）——
> **运行时启动/办理流程的引擎必须自己配好 `EngineConfig.org` 和 `cel_vocabulary(org)`**，否则跑起来报未声明函数。
> 详见 `docs/manual/04-publishing.md` 和 `11-deploy.md`。

| | |
|---|---|
| 状态 | **已实施（v2.3 第十一轮）**——实施修订一处：service_task handler 未注册默认 WARNING（先 deploy 后 register 是既有合法模式，tests/semantics/test_incident_resolution 即此），strict 升 ERROR；call_activity 引入 `binding` 字段（latest 缺省=WARNING / deployment=ERROR，Zeebe bindingType 同义） |
| 依据 | [delta-industry-benchmark.md §11](./delta-industry-benchmark.md)（组织实体引用全行业不校验＝部署期；Zeebe 部署期编译 FEEL＋校验同单元引用＝两条可抄的硬规则） |

## 四层与严重级别

| 层 | 内容 | 级别 | 现状 |
|---|---|---|---|
| L1 结构 | 节点/连线/起点/连通性 | ERROR | 已有 |
| L2 表达式语法 | CEL 静态检查 | ERROR（硬门禁，对齐 Zeebe hasValidExpression） | 已有（比 Flowable 强） |
| **L3 定义内引用** | `call_activity` 目标（binding=deployment→ERROR / latest→WARNING）；`service_task` handler 已注册 | **WARNING 默认 + strict 升 ERROR（实施修订）** | 缺 |
| **L4 外部实体引用** | 取人位字面量（人/角色/部门）存在性 | **默认 WARNING + strict 可选 ERROR** | 缺 |

L3 抄 Zeebe `ZeebeCalledElementDeploymentBindingValidator`（"Expected to find process with id '%s' in current deployment, but not found"）；建议引入 `bindingType` 语义：deployment 绑定＝强校验、latest 绑定＝只警告（定义可独立部署的配套）。handler 注册查 `HandlerRegistry`（在册即过）。

## L4 插口与形态

- `validate_definition(..., subject_exists: Callable[[str], bool | None] | None = None)`（沿用 org_configured/expression_functions 的「能力上下文」第三参数先例）；`False`→WARNING（strict 模式升 ERROR），`None`→静默跳过。
- 来源：deploy 路径 duck-typing 探测 `config.org.subject_exists`（OrgDirectoryLike **丰富面**加可选方法，不动 SPI 四方法定稿）；**做成部署期扩展点而非内核逻辑**——公开面暴露 validator 端口（输入定义+目录读取，输出 `findings[] {severity, code, position, message}`），默认注册内建目录校验器，宿主可注入自有校验（满足内核不 import contrib 铁律）。
- 字面量提取：`expr/cel.py` 新增 `string_literals(expression) -> list[str]`（lark AST，formula_outline 先例）；覆盖位＝`iter_expression_positions` 同源（assignee/assignees/candidate_users/recipients/reassign_to）。
- **明确不做**：变量运行期存在性（行业一致放弃；现状 FormulaError→挂起+故障单与 C8 incident 同构，写成 spec 对照说明）。

## 结果形态与发布语义

抄 Flowable `ValidationError`：分级（isWarning）+ 精确定位（JSON DSL 用节点/连线/位点路径，无 XML 行号）；warning 不拦发布（与 validator_graph 全 WARNING 一致）。`deploy` **始终跑 L1–L3**，校验报告作为发布产物（`procedo deploy` + designer 校验闭环已有位置）——「跳过校验」永远不是隐式默认（Flowable redeploy 默认跳两级校验是反面教训）。

**验收**：call_activity 指向未发布定义→deploy 拒绝并报缺哪个码；字面人不存在→WARNING（strict 下 ERROR）；None 钩子零噪音。
