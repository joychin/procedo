# 引擎机制与业务翻译速查

给 agent 看的「怎么把业务规则翻成 procedo 定义」速查。本文随技能目录分发：相对 `SKILL.md`
的路径是 `references/engine-mechanics.md`，**不依赖 `procedo assets fetch` 的 `vendor`**。

**什么时候读**：写任何正式流程定义 JSON、改节点/连线、配会签或退回前，先读完本文再动笔。
冷门字段和完整规则表再去查 `docs/manual/`（手册不在 wheel 里，需 `vendor` 保留或仓库源码）。
本文所有 JSON 示例都被仓库守卫测试用 `load_definition` + `validate_definition` 实跑校验。

## 1. 六个心智模型（先建立这套画面，后面规则都顺理成章）

1. **图纸与快照**：`ProcessDefinition` 是图纸，`deploy` 发布后不可变；每次发起照图纸抄一份快照。
   老实例按它发起时的老图纸走完，新发起用新版——改规则不会把在跑的单子弄乱。
2. **令牌（token）是在图上走的棋子**：发起时落在 `start`，每到一站执行该节点行为（人工节点
   生成待办、系统节点跑动作），办完按出边选路。令牌状态枚举共 5 个：`unfinished`（未完结）→
   `finished`（办完）/ `cancelled`（被取消，如同伴分支或提前收工）/ `revoked`（被撤回或作废）/ `failed`（失败）。
3. **任务（task）与已办（TaskHistory）**：已办只追加不改写；驳回 = 退到目标节点**重开一条新任务**
   （原已办保留，新任务带 `cause_token_id` 溯源），不是把旧任务改回待办。
4. **并行不需要「并行网关」**：一个节点多条同时激活的出边就是并行，引擎沿每条出边各复制一枚令牌。
5. **变量与输入契约**：条件公式和找人公式读的是流程变量。条件里引用的变量名必须先写进图纸顶层
   `variables`（`name`/`type`/`label`/`sample`），否则设计期报错；`input` JSON Schema 才是发起/提交
   边界硬拒收的契约。单据本体字段留在业务库，流程变量只放「选路和找人要用到的字段」。
6. **业务错误 vs 技术故障**：发起/提交不合 `input` 契约是业务错误，边界直接拒收、命令回滚，不产生
   故障单；handler 抛错、条件求值报错、`branch` 无匹配分支且无兜底边是**技术故障**——实例挂起
   （`suspended`）并生成故障单（incident），等人处置，不会静默走错路。

## 2. 连线怎么选路（最容易错的地方，`validate` 不替你判断意图）

路由模式在节点上，不在连线上。连线对象主要字段：`source`、`target`、`condition`（CEL 布尔公式，
不写 = 无条件恒真）、`is_default: true`（默认边）、`name`。

| 起点节点与模式 | 出边怎么激活（代码真实规则） |
|---|---|
| 普通节点（`user_task` 等），默认 `all_match` | **非默认无条件边 + 所有条件为真的条件边一起全部激活**；两者皆空才走 `is_default` 默认边；仍无命中且无默认 → 报 `RouteError` 技术故障。纯无条件出边时全部激活 |
| `branch` 节点 `route_mode: "first_match"`（缺省） | 按 **`flows` 数组里连线的声明顺序**逐条算条件，**只走第一条为真的条件边**；全不中走默认边；无默认边时找非默认无条件边兜底；再无 → `RouteError`（挂起 + 故障单） |
| `branch` 节点 `route_mode: "all_match"` | 非默认无条件边 + 所有条件为真的条件边全部激活；皆空走默认边；再无 → `RouteError` |

结构约束：`branch` 节点默认边至多一条（多了报 `branch.default.duplicate`）；同源同目标不允许两条重边。
`branch` 的非默认出边如果不挂 `condition`（无条件写在那），设计期会报 `condition.missing_on_branch`
WARNING（只提示，发布不拦，但互斥分流不该这么写）；并行分叉优先从普通节点直接连多条无条件线。

**翻译硬规则**：

- **「二选一 / 多选一 / 按金额或类型分流」一律用 `branch` 节点**：`"route_mode": "first_match"` +
  若干带 `condition` 的出边 + **一条 `"is_default": true` 兜底出边**。
  不要拿普通 `user_task` 上的条件出边做互斥二选一——普通节点会把命中的多条条件边同时激活（多路并发）。
- **条件重叠看顺序**：`first_match` 只取第一条命中。`amount > 5000` 排在 `amount > 10000` 前面时，
  大额条件永远走不到。写互斥条件区间（如 `amount > 10000` 与 `amount <= 10000`）或把更严的放前面。
- **只有明确「几件事同时办」才用多条无条件出边**（从普通节点直接分叉），或 `branch` 的 `all_match`。
- `branch` 是路由锚点：本身不生成待办，价值是给路由审计一个明确锚点；少于 2 条出边只作透传并告警。

## 3. 汇合与结束：看目标节点的 `advance_policy`

多条入边汇到同一个节点时，何时激活写在**目标节点**的 `advance_policy`（不在连线上）：

- `"any"`（`FlowNode` 基类缺省，`end` 与 `cc_task` 缺省也是它）：**任一入边令牌到达即激活**；如果是
  并行分叉过来的兄弟臂，同批到达的兄弟令牌会被竞速取消——`end` 缺省 `any` 意味着「第一支到达
  即完成整笔实例，其余还在等人批的待办全部取消」。
- `"all"`：所有入边到齐才激活（典型并行汇合）。**如果某条入边因互斥分支没走而被绕过，`all` 会永远等不到**。

**先问一句再配**：「汇到这个节点的这几条入边，是必须全部走到，还是只会走到其中一支？」

- **必须全部走到（上游是无条件并行分叉）** → 目标节点显式写 `"advance_policy": "all"`。
- **只会走到其中一支（上游是 `branch` 的互斥分支绕路后汇合）** → 目标节点配 `"any"`（或显式写出
  `"advance_policy": "any"`），千万别配 `"all"`，否则永远卡在该节点。
- **`end` 节点有多条入边时必须显式写 `advance_policy`**：并行臂全完成才结束写 `"all"`；互斥分支汇到
  结束（每单只走一支）写 `"any"`。不要省略靠缺省值。

## 4. 找人四槽位与公式写法

人工节点（`user_task`）四个取人字段，每项都是 **CEL 表达式字符串**（公式，不是裸人名）：

| 业务意图 | 字段写法（JSON） | 行为 |
|---|---|---|
| 固定交给某一个人 | `"assignee": "'u_zhang'"` | 解析出恰好 1 人；解析出多人运行期会报错挂起 |
| 按发起人上级找 | `"assignee": "manager_of(initiator)"` | `initiator` 是发起人保留标识符，不用引号 |
| 多人一起办（会签） | `"assignees": ["'u_alice'", "'u_bob'"]` 配 `multi_instance` | 解析结果合进会签名单，逐项计票 |
| 一组人里谁认领谁办（候选池） | `"candidate_users": ["users_with_role('finance')"]` 或 `"candidate_groups": ["'role:finance'"]` | 不预指办理人，等人 `claim` 认领；组引用按认领时现场归属判定 |

- **引号铁律**：字符串字面量带内层单引号（`"'u_zhang'"`）；变量、保留标识符、函数调用**不加**内层引号
  （`"initiator"`、`"manager_of(initiator)"`）。数组里每个元素各自是一条 CEL 字符串。
- **函数前提**：`manager_of` / `users_with_role` 等组织函数来自 `procedo.contrib.cel_vocabulary(org)`，
  引擎必须配 `EngineConfig.org` 与 `expression_functions`（正式装配见 SKILL 与 `docs/manual/05-expression.md`）。
  `users_with_role(...)` 返回多人，应放进 `assignees` 或 `candidate_users`，不要单独塞进只收 1 人的 `assignee`。
- **找不到人的兜底**：取人结果为空（且候选池也空）时走 `no_participant_policy`——缺省 `"raise"`
  （挂起 + 故障单），或 `"to_admins"`（交给组织目录 `admins` 管理员兜底）。上级维护不准或会查不到时，
  在跟用户确认后配 `"no_participant_policy": "to_admins"` 并配好组织管理员。
- **自批开关**（用户提了才配）：`auto_pass_originator: true`（发起人命中名单时跳过并计一票同意）、
  `originator_to_manager: true`（原位换成发起人上级办）。

## 5. 多人会签出口公式与退回（别赌默认值）

`multi_instance` 结构：`"mode": "parallel"`（所有人同时有待办）或 `"sequential"`（前一人办完才出下一人的待办），
配两个 CEL 出口公式。公式里可用三计数：`task.item_count`（应办人数）、`task.approve_count`（同意票数）、
`task.disapprove_count`（否决票数）。

**缺省口径（极易踩）**：不写 `approve_exit` = **全员同意才过**；不写 `disapprove_exit` = **全员否决才退**。
「两人会签」若不写 `disapprove_exit`，一人同意一人反对时两侧出口都没到，会卡住甚至挂起出故障单。
**规则**：只要定了会签，两个出口公式都显式写出，并在场景测试里跑分裂票（有人同意有人反对）。

| 用户确认的口径 | `approve_exit`（同意出口） | `disapprove_exit`（否决出口） |
|---|---|---|
| 全票通过、一票否决 | `"task.approve_count >= task.item_count"` | `"task.disapprove_count >= 1"` |
| 严格过半通过、一票否决 | `"task.approve_count * 2 > task.item_count"` | `"task.disapprove_count >= 1"` |

百分比也一律用整数乘法避免浮点误差（如三分之二及以上：`"task.approve_count * 3 >= task.item_count * 2"`）。
自定义其它阈值组合时，必须检查「所有票都投完」会不会出现两侧公式都不成立的组合。

**关于 `disapprove_count >= 1` 的校验提醒**：它写法直观、也是手册第 6 章和内置 demo 的写法，但设计期
会报一条 WARNING `exit.bare_threshold`（该规则本意防 `approve_exit` 用裸人数如 `>= 2` 而实际解析人数不足，
顺带扫到了 `>= 1`）。发布只拦 ERROR 不拦这条 WARNING；`approve_exit` 的裸数字 WARNING 则要认真改相对式。

**退回重办写 `reject_target`，不画反向连线**：

- 在节点上写 `"reject_target": "apply"`（指向重做的 `user_task` 节点 code；不能指向 `wait` 节点，
  目标不存在设计期报错 `user_task.reject_target.missing`）。**不要**在 `flows` 里画一条审批节点指回
  提报节点的反向条件线来表达驳回——引擎的驳回回退由 `reject` 动作和 `reject_target` 驱动。
- 目标解析优先级：调用 `engine.task.reject(..., target=...)` 传入值 > 节点 `reject_target` > 令牌来源节点
  （`source_activity_code`）。分叉汇合后令牌来源可能是 `branch` 节点，所以「退回提报人重做」要**显式写**
  `reject_target`，别靠默认来源节点。
- 提报重填节点的经典做法：在 `start` 后放一个「提报确认/填写」`user_task`（`"assignee": "initiator"`），
  后续审批节点 `reject_target` 都指回它；它再沿正向连线流回分流/审批节点。
- 入口即否决：如果 `disapprove_exit` 写成了变量条件（如 `"amount < 0"`），进入节点时条件已成立会按驳回
  同样处理——退回 `reject_target`，而不是沿正常出线继续走。

## 6. 驳回、撤回、传阅、通知：四个常被混用的词

| 用户说的话 | 引擎机制 | 注意 |
|---|---|---|
| 不通过、退回重做、重新提交 | `reject` 动作 + 节点 `reject_target` | 回退目标重开新待办，原已办保留；只画正向连线 |
| 我批过了想收回来（撤回） | `withdraw`（已办收回） | 下游已办的会重跑、外部动作可能执行两次；用户明确要才开放 |
| 让他知情一下、抄送、备案、看看进度（不用他表态） | `cc_task` 节点，写 `recipients` | **进入即生成传阅件并立即往下走，不阻塞流程、不计票**；`recipients` 同样写 CEL 列表如 `["initiator", "'u_archive'"]` |
| 让主管把关、主管也要审批同意 | `user_task`（单人 `assignee` 或多人会签） | 需要人表态才决定走不走的，绝不能配成 `cc_task` |

判断口诀：**「他不点通过/同意，流程该不该停着等？」该停 → `user_task`；不该停、只是让他看到 → `cc_task`。**

## 7. 两个完整可跑的示例（可直接改）

示例一：「提报确认 → 金额二选一分流（大额两人会签、小额财务候选池）→ 结束」，显式会签公式与 `reject_target`，
互斥分支汇到 `end` 用 `any`：

```json
{
  "code": "ref_conditional_countersign",
  "name": "条件分流与会签（速查示例一）",
  "variables": [{"name": "amount", "type": "number", "label": "金额", "sample": 12000}],
  "nodes": [
    {"code": "start", "name": "发起", "kind": "start"},
    {"code": "apply", "name": "提报确认", "kind": "user_task", "assignee": "initiator"},
    {"code": "route", "name": "金额分流", "kind": "branch", "route_mode": "first_match"},
    {"code": "director", "name": "总监双人会签", "kind": "user_task", "assignees": ["'u_dir_a'", "'u_dir_b'"], "multi_instance": {"mode": "parallel", "approve_exit": "task.approve_count >= task.item_count", "disapprove_exit": "task.disapprove_count >= 1"}, "reject_target": "apply"},
    {"code": "finance", "name": "财务池认领复核", "kind": "user_task", "candidate_users": ["users_with_role('finance')"], "reject_target": "apply"},
    {"code": "end", "name": "结束", "kind": "end", "advance_policy": "any"}
  ],
  "flows": [
    {"source": "start", "target": "apply"},
    {"source": "apply", "target": "route"},
    {"source": "route", "target": "director", "name": "大额", "condition": "amount > 10000"},
    {"source": "route", "target": "finance", "name": "小额或兜底", "is_default": true},
    {"source": "director", "target": "end"},
    {"source": "finance", "target": "end"}
  ]
}
```

示例二：「复核节点办完后同时派给安全员和设备员两条并行线，两人都办完才到结束」，用普通节点两条无条件边分流、
目标节点显式 `advance_policy: "all"`：

```json
{
  "code": "ref_parallel_join",
  "name": "并行分流与全到齐汇合（速查示例二）",
  "nodes": [
    {"code": "start", "name": "发起", "kind": "start"},
    {"code": "owner", "name": "提报人提交", "kind": "user_task", "assignee": "initiator"},
    {"code": "safety", "name": "安全员处理", "kind": "user_task", "assignee": "manager_of(initiator)", "reject_target": "owner"},
    {"code": "device", "name": "设备员处理", "kind": "user_task", "assignee": "'u_dev'"},
    {"code": "end", "name": "全部办完结束", "kind": "end", "advance_policy": "all"}
  ],
  "flows": [
    {"source": "start", "target": "owner"},
    {"source": "owner", "target": "safety"},
    {"source": "owner", "target": "device"},
    {"source": "safety", "target": "end"},
    {"source": "device", "target": "end"}
  ]
}
```

## 8. 从业务草案到流程定义的固定五步

1. **写中文规则清单**（先不碰 JSON）：每一步叫什么 → 谁发起/谁办（已确认的组织找人规则）→ 一人直派 /
   多人认领池 / 会签怎么算过怎么算退 → 不通过退给哪个节点 → 分流条件读哪个变量、阈值多少、默认落哪 →
   谁是纯知情（传阅）。
2. **抄最近骨架改 JSON**：串行抄 `examples/01_simple_approval.json`；分流+会签抄
   `examples/02_countersign_branch.json`；全要素抄 `examples/04_expense_claim.json`；超时抄
   `examples/05_timeout_reassign.json`。按本文 §2–§6 检查路由模式、默认边、`advance_policy`、会签双公式、
   `reject_target`、变量声明与找人引号。
3. **校验定义（区分 ERROR 和 WARNING，别被裸 CLI 的假警告绕晕）**：
   - `procedo validate <定义.json>` 是纯文件校验：**不加载组织函数注册表**，且**有任何 WARNING 都返回退出码 1**。
     所以正式流程用了 `manager_of(...)`、`users_with_role(...)` 时，裸 CLI 必报 `expression.function.unknown`
     WARNING——这不是流程写错，别为了消它把组织函数删掉。
   - 正式校验用装配好组织的 `engine` 跑 Python（核对组织函数与参数）：注意**裸 `procedo deploy` 命令行本身也不装配 `org` / `expression_functions`**，只负责把定义快照存进库（实测带 `manager_of` 的定义裸 CLI 也能 deploy 成功）——但**运行时启动/办理流程的那个引擎必须配好 `org` 和 `cel_vocabulary`**，否则发起时找不到 `manager_of` 直接抛 `EngineExecutionError`。

     ```python
     from procedo.api import create_registry, load_definition_file

     definition = load_definition_file("flows/approval.json", create_registry())
     engine.repository.assert_deployable(definition)      # 有设计期 ERROR 直接抛 InvalidDefinition
     for issue in engine.repository.pre_deploy_issues(definition):
         print(issue.level.value, issue.rule, issue.message)   # 只剩 WARNING 提醒，逐条看懂确认
     ```

     目标：**ERROR 必须为 0**；`expression.function.unknown` 必须为 0（有就是引擎漏配 `cel_vocabulary` 或函数名写错）；
     其余 WARNING 逐条确认（如故意的一票否决 `>=1` 触发 `exit.bare_threshold` 属已知提醒）。
4. **写「正例 + 反例」场景剧本并跑验收**：格式抄 `examples/04_expense_scenario.json`。
   **注意裸 CLI `procedo scenario run <定义.json> <场景.json> --deploy` 内部建的是不挂 `org` 和 `cel_vocabulary` 的裸引擎**
   （`procedo/cli/scenario.py` 源码如此，命令行也没有传组织目录的参数）。纯写死人名的骨架可以直接用这条 CLI；
   一旦用了 `manager_of` / `users_with_role` 等组织函数，CLI 会在执行时报 `undeclared reference to 'manager_of'` 停在失败步（退出码 1）。
   正式流程改用装配好 `org` 与 `expression_functions=cel_vocabulary(org)` 的 `engine` 在 Python 里跑：

   ```python
   import json
   from pathlib import Path
   from procedo.api import run_scenario

   spec = json.loads(Path("flows/approval.json").read_text(encoding="utf-8"))
   script = json.loads(Path("flows/approval.scenario.json").read_text(encoding="utf-8"))
   report = run_scenario(engine, spec["code"], script, spec=spec)   # 底层走模拟实例，不进日常真实待办
   assert report.ok, (report.final_state, report.assertions, report.steps[-1:])
   ```

   剧本顶层务必显式写 `"start_user"`（组织里存在的测试发起人 id——省略时默认发起人不在组织里，按上级找人也会派不到人）与 `"variables"`。
   断言业务可见结果，而且 `steps` 里的 `by` 直接写「按规则该办这一步的人」：剧本定位待办按 `by` 匹配办理人/候选人，
   规则派错了人剧本就会失败，天然验证了「派对人没有」：
   - 条件分支：大于阈值、刚好等于阈值、小于阈值各跑一遍，验证落进预期分支而不是同时进两条。
   - 并行汇合：两条并行臂只办完一条时，断言另一条待办**还在**且实例**未完成**；两条都办完才到 `end`。
   - 会签：跑「一票反对」和「一同意一反对」票型，断言结果正是跟用户确认的通过/退回/继续等口径。
   - 退回：驳回后断言目标节点出现新待办、原节点已有已办记录未丢（配 `task` 类型 `outcome: "reject"` 断言）。
   测试红了先检查是不是自己对 `all_match` / `advance_policy` / 缺省公式理解有偏差，**不要为求绿把找人函数删成写死人名或把断言改成引擎的错行为**。
5. **主干与分支都验证通过后**，再按 SKILL「已有应用」第 5–7 步接进宿主的提交、待办和状态回写。

## 草稿、模拟、发布是三件不同的事（designer 面，2027-01-02 起）

给用户配「设计器里看/改/试流程」时别把三件事混成一件事：

1. **预览与草稿不进版本序列**：设计器内存里的 spec 与 `.drafts` 草稿文件都不是引擎的版本状态；`.drafts` 是 examples/web 示例的**服务器本地单机草稿存储**（发布成功即删文件），宿主要多副本/只读文件系统就换自己的草稿通道。
2. **模拟是真实数据库行但默认落在隔离会话库**：`simulate` / `scenarios/run` 产生的 `simulated=True` 实例与任务是真实行（默认业务查询会排除），宿主挂载形态下**默认走独立模拟会话引擎**（独立内存库，共享宿主注册表/词汇/目录/handler 名录）——不写宿主业务库；`simulation_engine=engine` 显式恢复直连（旧行为）。
3. **发布才进版本序列**：`POST /api/definitions/{code}/publish` 带 body `{"spec": ...}` 直发当前内存内容（不碰 `.drafts`，`?published_by=` 归因）；不带 body 走草稿通道。它与 CLI `procedo deploy`、宿主进程内 `engine.repository.deploy(...)` 是**同一条校验与版本判定管线**。
4. 验收口径不变：图形预览和模拟报告都不能替代挂 `org` 引擎的校验与 `run_scenario` 行为断言。剧本步骤 `by` 要填**实际待办办理人**——`manager_of` 命中的上级若配了组织委托，任务会落到受委托人手里（踩坑时看 `report.notes`，会直接报实际办理人是谁）。
5. **节点附加配置的官方位置与生效时机**：宿主/界面附加配置放节点 `properties`（引擎原样保存，不自动执行业务规则）；`properties` 属版本快照的一部分，随新版本**只对新发起实例生效**，在跑实例按发起时 `definition_snapshot` 执行——要求立即覆盖在跑任务的策略存宿主外部表实时读取，别混两条轨。
6. **给实例详情配图要取实例钉住的版本**：用实例的 `definition_major`/`definition_revision` 或 `definition_snapshot` 取图纸，不要拿「最新发布版」冒充；进度高亮用宿主映射器产出的纯视觉 `nodeDecorations`（示例 `examples/web/token_decorations.py`），实例处理动作仍走引擎命令面。
7. **Agent 对话协同的 seq 所有权在宿主会话**：权威 spec 与单调 seq 由宿主对话层保存，不归 designer 全局单例；Agent 每轮基于宿主给的最新 spec 产出**完整**流程 JSON 候选，并带它看到请求时的 `base_seq`（不是完整 JSON 的半截片段不采用）。人在画布手改经 `onSpecChange` 回写宿主并推进 `seq`；候选 `base_seq !== seq` 即过期（stale），默认拒绝采用以防盲盖手改，只有人显式勾选确认后才 `force=True` 覆盖，采用后 `seq` 再 +1（受控 `spec` 外部替换不回吐 `onSpecChange`）。Python 宿主参考 `examples/web/agent_session.py`（`AgentDraftSession` 与 `deploy_confirmed`），前端面板与纯函数见 `designer/README.md`「三种典型接入场景」。
