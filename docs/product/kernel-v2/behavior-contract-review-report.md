# NodeBehavior 与继承契约评审整改报告（S0–S5 全部完成）

日期：2026-12-30
分支：`refactor/behavior-contract`（基于隔离 worktree `/private/tmp/flowork_behavior_refactor` 开发）
范围：`procedo/runtime/behavior.py`、全部内置 `NodeBehavior` 子类、注册表、上下文契约、完成/路由序列与撤回重建链路。

## 一、问题到底出在哪里（根因）

`behavior.py` 及 11 个 `NodeBehavior` 子类的根本问题不是某一个方法写错，而是**契约声明的上下文、不变量与行为实际依赖的内核能力之间存在缺口，且这些约束只靠注释/口头约定，没有机器校验与唯一原语收口**：

1. **基类契约不完整，子类被迫向下强转或越权绕行**
   - `NodeBehavior.__doc__` 因属性排在 docstring 前而被覆盖成 `None`；四个契约标志没有统一注解位置与运行时校验口径。
   - `NodeContext` 只有弱类型/可选的 `kernel`，`session`、`instance`、受控完成原语都不在基类契约里，迫使内置行为到处写 `assert isinstance(ctx, RuntimeNodeContext)` 与 `# type: ignore[attr-defined]`。第三方行为无法只靠 `NodeContext` 类型安全地完成任务/路由。
   - `spec` 没有声明式类型绑定，`spec_cls` 缺失导致每个子类各自重复 `assert isinstance(spec, XSpec)`。
2. **完成、退出钩子与路由有多条不一致的路径**
   - 自动通过、等待完成、用户任务正常完成各自拼装退出钩子、`finish_token`、路由调用，导致死循环守卫（`assert_not_dead_loop`）在部分路径缺失（如自动通过可绕过死循环防线），`on_exit` 触发顺序也不一致。
   - 路由装配在基类、分支、incident_skip、出错处置、anticipate 多处重复组装表达式函数与上下文，容易漂移。
3. **子类角色不单一，靠「行为类身份替换」实现一次性参数覆盖**
   - 出错处置用 `ErrorExitBehavior` / `routing_override` 临时替换行为对象，只为改一次路由出口；等待节点额外覆写 `resolution`/`get_outgoing` 只为把结果传给路由；`Kernel.route` 用 `behavior_override` 参数绕开正常行为实例。
4. **撤回重建计划是「半结构化旗标袋」，引擎被迫读懂策略细节**
   - `WithdrawRebuildPlan` 同时暴露 `mode`/`participants`/`reject_flag`/`inherit_counts` 四个组合字段；撤回主流程用 `if plan.mode == "serial_suffix"`、`elif original_token.state ...` 等一长串 if/elif 拼装不同重建形态。新增一种撤回重建方式必须改 `task_rework.py` 的分支代码，违反「引擎不按分支语义 if/else」的分层原则。

## 二、S0–S5 修订方案与落地内容

| 批次 | 解决问题 | 核心改动 |
|---|---|---|
| S0 契约可执行化 | 基类 docstring 丢失、标志无注解、契约仅口头 | 恢复 `NodeBehavior.__doc__`；四标志集中置于 docstring 后并补 `: bool`；docstring 明写三条硬契约：**行为实例无状态**、**钩子原地写 `ctx.variables` 不改路由**、**`try_complete` 幂等无副作用**；`WithdrawReason` StrEnum 替代撤回原因裸字符串；`replay_safe` 统一标 deprecated。 |
| S1 上下文与配对 | 子类强转 ctx/spec、原语不在基类 | `NodeContext` 基类提供非 Optional 只读 `session`/`instance`/`kernel`（未注入抛 RuntimeError）、`token`、`variables`（**无 setter 的只读引用 property**，底层指向 `instance.variables`，原地写即持久化）、`routing_extra`、`failure` 及 `create_task`/`complete_instance`/`open_tasks`/`token_updated`/`complete_and_route` 受控原语声明；新增 `NodeBehavior.spec_cls`（默认 `FlowNode` 向后兼容），在 `NodeBehavior.__init__` 与 `NodeRegistry.register` 双重校验 Spec 配对；9 个内置行为声明 `spec_cls = XSpec` 并删光全部 `assert isinstance` 与 `# type: ignore`；内部辅助函数 `ctx` 形参统一放宽为 `NodeContext`。 |
| S2 路由装配收敛 | 多处重复装配路由表达式函数 | `engine/routing.py` 新增 `outgoing_functions`、`node_evaluation_variables`、`route_outgoing`；基类/分支 `get_outgoing`、incident_skip、error_handling、anticipate 统一复用装配点。 |
| S3 完成唯一序列 | 完成路径分叉、死循环防线漏路径 | 新增 `engine/kernel_flow.py`（普通函数 + `Kernel` 薄委托，`kernel.py` 267 行守住 ≤300 红线），`complete_token_and_route` 统一为：`assert_not_dead_loop` →（`run_exit_hooks` 时）行为 `on_exit` + 声明式 `on_exit` → `finish_token(approval_exit or token.approval_exit)` → `NODE_EXITED` → `route(...)`；自动通过改走 `ctx.complete_and_route(approval_exit="agree")`（补齐原先缺失的死循环守卫）；`finish_wait` 统一走 `ctx.complete_and_route(extra_variables={"wait": ...})`。 |
| S4 角色单一与参数化路由 | 靠替换 Behavior 类实现参数覆盖 | 删除 `ErrorExitBehavior`、`ErrorExit.routing_override`、`WaitBehavior.resolution`/`get_outgoing`；出错处置由 `_finish_and_route` 传 `outgoing=error_exit.flows`（且 `run_exit_hooks=False`）；`Kernel.route` 参数 `behavior_override` 改为 `outgoing` + `extra_variables`（经 `ctx.routing_extra` 注入求值）。 |
| S5 撤回重建策略注册表 | 引擎内联 if/else 决定重建形态 | `WithdrawRebuildPlan` 收敛为纯数据 `{strategy: RebuildStrategy | str, participants: tuple[str, ...]}`（删除 `mode`/`reject_flag`/`inherit_counts`）；新增 `engine/withdraw_strategies.py`：`WithdrawRebuildStrategy` Protocol（`cancels_source` + `rebuild`）、`RebuildRequest`/`RebuildResult`、`DefaultRebuildStrategy`/`SerialSuffixRebuildStrategy`/`ResubmitRebuildStrategy`/`ParallelInheritRebuildStrategy` 四种内置策略、`WithdrawRebuildRegistry`（实例级隔离，支持自定义字符串策略名与 `replace`）及工厂函数；挂到 `EngineConfig.withdraw_strategies`；`task_rework._withdraw` 只剩 `resolve` + `cancels_source` 判断 + `rebuild`，源码零策略名/旗标分支。 |

## 三、行为变化与兼容边界（需开发者知悉）

1. **行为实例无状态**：引擎每次按节点构造行为实例（`behavior_of`），自定义行为不得把跨命令状态存在 `self` 上。
2. **`WithdrawRebuildPlan` 字段变更**：覆写 `plan_withdraw_rebuild` 的第三方行为需把旧写法改为 `WithdrawRebuildPlan(strategy=RebuildStrategy.SERIAL_SUFFIX, participants=tuple(suffix))` 等；`StartBehavior` 对应 `RebuildStrategy.RESUBMIT`，并行会签对应 `PARALLEL_INHERIT`。四种内置策略的撤回运行语义与原分支逐条等价（1995+ 既有撤回测试全绿验证）。
3. **自动通过补入死循环守卫**：`UserTaskBehavior._finish_now` 改走 `complete_and_route` 后，自动通过也受 `max_node_loops` 保护——这是有意修复原漏洞。
4. **公开面扩展（向后兼容 minor 升版）**：`procedo.api` 新增导出 `RebuildStrategy`、`WithdrawReason`、`WithdrawRebuildPlan`、`WithdrawRebuildStrategy`；`API_VERSION` 从 `"1.3"` 升至 `"1.4"`，公开符号从 104 增至 108（README 双语快照计数已同步）。
5. **自定义 `user_task` 行为类注册提示**：`ProcessEngine.__init__` 会调用 `register_builtin_behaviors(node_registry, replace=True)` 覆盖内置 9 种 kind 的行为类；宿主扩展新行为优先注册**自定义 kind**（如本批测试中的 `custom_vote`），或构造引擎后再注册替换。

## 四、验证证据

- **分支自身验收**（提交 `8918db3`）：
  - 默认 pytest：**1998 passed**（基线快照 1985 + 净增 13 例新契约测试；26 deselected 为默认排除的重档标记）。
  - 五道门：`ruff check` ✅、`ruff format --check`（491 文件全过）✅、`mypy procedo` strict（214 文件零错误）✅、`lint-imports`（2 契约 kept）✅、文件行数守卫 `test_file_size_contract.py` ✅。
  - 随机结构测试：`-m randomized` 默认 30 迭代与 `PROCEDO_RANDOM_ITER=80` 加深风暴均全绿。
  - 关键新测试：`tests/runtime/test_behavior_contract.py`、`tests/semantics/test_route_outgoing_convergence.py`、`test_completion_primitive.py`、`test_withdraw_strategies.py`（含**注册第 5 种自定义策略 + 自定义行为声明新策略名，端到端跑通撤回**）。
- **与当前 `main`（`a7e6f89`）的试合并验证**：在独立临时 worktree 中以 `git merge --no-ff refactor/behavior-contract` 试合并——**零文件冲突**，合并后全量 pytest **2007 passed**、ruff check / ruff format --check（510 文件）/ mypy strict（231 文件）/ lint-imports 全绿（验证后临时 worktree 已清理，未改动主树 `main` 指针与工作区）。

## 五、提交清单与安全合回方式

分支 `refactor/behavior-contract` 提交序列（自 `71c99e4` 起）：

1. `a5c3575` `chore(base): 撤回 v3 工作区快照（行为契约重构隔离开发基线）`（完整收纳开工前主工作区未提交的撤回 v3 代码/测试，与现主工作区代码零漂移）
2. `0496e9c` S0 契约可执行化
3. `e7ddbfc` S1 上下文契约补齐与 `spec_cls` 配对
4. `6d01db5` S2 路由装配收敛 `route_outgoing`
5. `7f38b59` S3/S4 完成唯一序列 `complete_token_and_route` 与路由参数化
6. `8918db3` S5 撤回重建策略注册表（公开面 1.4）
7. `75805e0` 文档同步（spec 第四十轮、`docs/API.md`、手册 10、设计稿、`AGENTS.md`）
8. `acf200d` 并入主工作区基线后追加的 v3 风暴两修文档注记

外部《本期建设边界》已追加 `backlog 附录（2026-12-30 增补五：NodeBehavior 行为契约可执行化与撤回重建策略注册表）`。

### 为什么没有直接合进 `/Users/chenzhuo/dev_projects/flowork` 主工作区

完工检查时主工作区仍有**其他并行会话正在实时写入**的 49 项未提交/未跟踪改动（撤回 v3 文档收尾与 scaffold 周边交付批），其中 `behavior.py`、`task_rework.py`、`registry.py`、`behaviors.py`、`user_task.py` 等正是本批修改的重叠文件。直接 merge/stash/checkout 会打断或覆盖正在运行的并行任务。已把 v3 全部代码与测试快照纳入分支基线（经核对与主树现行代码 0 行差异），并在独立 worktree 验证了干净合并。

### 待并行会话提交完毕后的合回命令

```bash
cd /Users/chenzhuo/dev_projects/flowork
git status --short          # 确认撤回 v3 与 scaffold 批已各自提交、工作区干净
git merge --no-ff refactor/behavior-contract
uv run pytest               # 期望 ≥2007 passed
```
