# 05 表达式与取人

本章讲引擎里所有「公式」怎么写：一门语言（CEL）、一份内置词汇目录、
找人的四种写法（含候选认领制）、以及宿主怎么注册自己的函数。

## 一门语言：CEL

引擎里所有表达式位——连线条件、取人、传阅、超时改派、子流程映射、会签出口——
都用同一种语言：**CEL**（Common Expression Language）。语法要点：

```text
amount > 5000                        比较
amount > 5000 && level != 'C'        与/或/非：&& || !
level in ['A', 'B']                  成员判断
title.size() > 0                     字符串/列表长度
amount > 5000 ? 'big' : 'small'      三元
null                                 空值，判空用 x != null
```

四件护栏 + 一条错误语义：公式最长 2048 字符；二元运算链 ≤256 项；变量序列化
≤1MB；求值异常统一抛 `FormulaError`（它是 `ConditionError` 的子类，消息截断防泄漏；进入命令管线后按技术故障处理）。**求值出错＝技术
故障**——实例挂起 + 故障单等人处理，绝不静默走默认边（语义细节见第 7 章
故障处理）。

想独立试一条公式的值（比如做表单试算），宿主可以直接调：

```python
from procedo.api import evaluate_formula_value

evaluate_formula_value(
    "amount > 5000 && level != 'C'",
    variables={"amount": 8000, "level": "B"},   # True
)
```

### 整数与小数可以直接混算

标准 CEL 把整数和小数当两种类型，两边不同型就不给算——`amount * 0.5`、`amount > 1.5`
会报「no matching overload」，要自己写成 `double(amount) * 0.5`。procedo 把这道坎抹平了：
**整数和小数放进同一个公式直接算**；比较时按精确数值大小比（不先把大整数截断成浮点），算术结果为小数。

```text
amount * 0.5           折扣：amount 是 21，算出 10.5
minutes / 60.0         以小时计：90 分钟算出 1.5
amount > 1000.5        大小比较、== / !=、in 数值列表，都可以直接比
```

三条边界，都是「宁可报错，不悄悄算错」：

| 写法 | 结果 | 说明 |
|---|---|---|
| `amount / 2` | 整数除法（21 → 10） | 两边都是整数时保持 CEL 的整数语义。要小数就让一侧写成小数：`amount / 2.0` 得 10.5，`minutes / 60` 得 1 而 `minutes / 60.0` 得 1.5 |
| `x / 0`、`x / 0.0` | 报错 | 除零一律报错（小数除零在原生 cel-python 里会得到无穷大，procedo 改成报错） |
| `amount % 0.5` | 报错 | 取余只用于整数；带小数的取余原生会悄悄算出 0，procedo 改成报错 |

**大整数（>2^53）边界**：`==`/`!=`/`<`/`<=`/`>`/`>=`/`in` 在整数与 double 混比时按精确数学值比较——
`9007199254740993 == 9007199254740992.0` 为 `false`、`>` 为 `true`，不会把 `9007199254740993` 四舍五入成浮点后误判相等。
但**算术运算**（`+ - * /`）结果仍是 double（64 位浮点），超过 2^53（`9007199254740992`）的整数经算术运算会有精度舍入
（如 `9007199254740993 - 0.0` 得 `9007199254740992.0`）——雪花 ID、数据库 bigint 主键做相等/白名单比较时直接比原值，不要先加减小数中转。

这条规则只在引擎的公式求值入口生效——Python 调用、设计器试算、模拟试跑走的是同一个入口。
把同一份公式拿到别的 CEL 实现上跑时，记得这是 procedo 相对标准 CEL 的一处差异。

## 内置词汇目录

公式里除了你声明的流程变量，还有一批引擎注入的**保留标识符**——不用声明、
拿起来就用。它们不许声明成同名变量（`variables` 段、input 契约字段、映射
目标名三处同查，设计期 ERROR），也不许经任何写入口写入（发起变量、办理
同意/驳回携带的变量、等待节点回调载荷、`update_variables` 运行期一律拒收
`InputContractError`）——同名变量会遮蔽引擎注入值。完整目录可以用 API 枚举：

```python
from procedo.api import identifier_entries, engine_functions, port_function_entries

for entry in identifier_entries():   # 13 个保留标识符
    print(entry.name, entry.label, entry.positions)
list(engine_functions())             # 引擎注入函数：node
# 宿主经 EngineConfig.expression_functions 注册的函数同样进目录——
# 条目从签名推导（中文标签取 FunctionSignature.label，位点按返回类型：
# 取人族→取人位、谓词→条件/出口位、值类型→任意位），设计器连线编辑器
# 的点选列表与校验器看的就是同一份
port_function_entries(engine.config.expression_functions)
```

速查表（「位点」＝哪些表达式位可用）：

| 词汇 | 类型 | 含义 | 位点 |
|---|---|---|---|
| `initiator` | string（人 id） | 发起人 id（如 `'u_zhang'`，就是发起时传的 `start_user`，不是字典） | 全部 |
| `instance` | map | `instance.id` / `instance.started_at` / `instance.business_key` | 全部 |
| `now` | 时间 | 求值时刻（统一时钟）；一次求值钉一个时刻 | 全部 |
| `prev_task` | map | 上一站：最近一条**真实表决**（agree/reject 的审批行；协办、咨询、传阅、转办人行、auto_pass 都不算一站） | 条件 `condition` / 取人 `subjects` / 等待关联键 `wait_correlation` / 响应 `response` / 赋值 `assign` / 出错条件 `error_condition` / 出错映射 `error_mapping`（共 7 个位点） |
| `task` | map | 同名两方言：`reassign` 位＝当前任务快照；`exit`（退出条件）位＝三计数（见第 6 章） | `reassign`（改派） / `exit`（退出条件） |
| `node("code")` | 函数 | 点名查任意节点事实：已结束轮数 `runs`、最近一条有效审批表决的人物与意见、当前/最近令牌票数 | 7 个位点：连线条件 `condition`、取人 `subjects`（含候选槽）、等待关联键 `wait_correlation`、响应映射 `response`、赋值 `assign`、出错连线条件 `error_condition`、出错变量映射 `error_mapping` |
| `wait` | map | 等待节点的结果（`wait.result` ＝ matched / elapsed） | 等待节点出边条件 |
| `subject` | 人 | 多实例子流程按人展开的第 k 个主体 | 子流程输入映射 |
| `item` | 任意 | 按数据展开时的「当前这一条」（一个对象或值） | 子流程输入映射 |
| `index` | int | 按数据展开时的序号（从 0 起，与结果列表下标一致） | 子流程输入映射 |
| `child_total` / `child_completed` / `child_failed` | int | 多实例子流程三计数（`child_failed` 统计状态属于 `terminated`/`cancelled`/`failed` 的子实例——包含被取消或终止的，不等于业务 `outcome=failure`） | 完成公式 `completion`（仅多实例子流程） |
| `error` | map | 节点出错被接住那一刻的错误：`error.code`（handler 抛 `NodeError` 的码，其它异常取类名）/ `error.message` | 出错连线条件 `error_condition` / `error_mapping` |

### 13 个表达式位点（`ALL_POSITIONS`）到底叫什么

校验器和 `identifier_entries()` 用的位点代码名共 **13 个**：`assign`（赋值）、`completion`（多实例子流程完成公式）、
`condition`（连线/路由条件）、`error_condition`（出错连线条件）、`error_mapping`（出错变量映射）、
`exit`（会签通过/否决出口公式）、`mapping_input`（子流程输入映射）、`mapping_output`（子流程输出映射）、
`mi_items`（多实例子流程 `items` 数据源）、`reassign`（改派/升级目标及候选人表达式等取人位——候选槽位点名为 `subjects`）、
`response`（流程响应映射）、`subjects`（人员/候选组主体位）、`wait_correlation`（等待关联键）。

拿不准某条公式能不能用 `task` / `prev_task` / `node()` / `error`，直接查代码目录：

```python
from procedo.api import identifier_entries, engine_functions
for item in identifier_entries():
    if item.name in ("task", "prev_task", "error", "child_total", "wait"):
        print(item.name, sorted(item.positions))
print(sorted(engine_functions()["node"].positions))  # node() 可用的 7 个位点
```

两个常用示例：

```text
条件：prev_task != null && prev_task.outcome == 'agree'   上一次有效审批表决是同意才走这条边
条件：node("risk_check").runs >= 1                        风控节点已经办完过至少一轮
```

**`prev_task` 的准确口径**：它是整个实例里最近一条**未被撤回的有效审批表决**（`task_type="approval"`
且 `outcome` 是 `"agree"` 或 `"reject"`）。它的 `outcome` 字段是 **`"agree"` 或 `"reject"`，不是 `"complete"`**；
`auto_pass`（自动通过）、协办/咨询交回、转办记录都不算「上一站表决」。如果撤回了某人的票，那一票会从 `prev_task`
候选里排除。字段有 `assignee` / `outcome` / `comment` / `finished_at` / `used_time`。

- `prev_task` 查无（例如流程刚发起、前面还没有任何有效审批表决）时：引擎在条件位点做预检，引用它的条件按**不满足**
  处理、取人位贡献为空，不会挂起出故障单。注意手写无预检的复杂嵌套表达式时仍建议显式判空。
- `node("某节点code")` 查无（流程从没到过该节点）时返回固定空形状：`runs` 等计数为 `0`，`assignee` / `outcome` /
  `comment` / `finished_at` / `used_time` 为 `null`。对 `null` 做数值比较（如 `used_time > ...`）会报错，需先判空。

**`node("x").runs` 数的是「已经结束的令牌轮数」**（代码统计该节点所有 `finished_at` 非空的令牌数），
不是「一进入就 +1 的激活次数」：

- 某节点正常办完第一次、令牌走到下一条连线时，`runs` 是 `1`；被驳回重做后第二次办完走到下一条连线时，`runs` 是 `2`。
  所以经典回退环路写法是 `node("apply").runs < 2`：第一次做完往外走为真，重做一次后再出来 `runs == 2` 就转到别处。
- 在这个节点**自己的待办还没办完时**，当前这一轮还没结束，**不计入 `runs`**；被驳回前已结束的上一轮仍会算进 `runs`。
- 正常办结、驳回、跳过导致的已结束轮都会计入 `runs`。如果你只想数「干净的业务通过轮次」，用一个自定义变量在条件满足时累加更直观。

## 找人：四种写法

人工节点的四个取人槽位（第 3 章列过字段），这里是行为语义：

### 1. 单人：`assignee`

一个表达式，解析出**恰好一个人**。解析出多人是设计错误（想多人会签就用 `assignees`
或子流程），部署后的运行期会直接报错挂起。

### 2. 会签名单：`assignees`

表达式列表，每项解析出的人进会签池，配合 `multi_instance`（第 6 章细讲）。

### 3/4. 候选池：`candidate_users` 与 `candidate_groups`

任务生成时**不指定办理人**，一个候选池等认领（claim）：

- `candidate_users`：表达式求值出的人的集合，如 `'u_fin1'` 或
  `users_with_role('finance')`；
- `candidate_groups`：**组引用**（如 `'role:finance'`、`'org:d_eng'`）——
  注意组引用在候选槽是**保留引用、不展开**的：认领时按组织目录现场判归属，
  所以「明天才入组的人，能认领明天池子里的待办」，名单不会在建任务时定格。

一个完整的候选认领例子（实测跑通，注意第 5 行的委托现象）：

```python
from procedo import contrib
from procedo.api import EngineConfig, FlowBuilder, ProcessEngine, StaticOrgDirectory

org = StaticOrgDirectory.from_yaml("examples/org.yaml")
engine = ProcessEngine(
    EngineConfig(org=org, expression_functions=contrib.cel_vocabulary(org))
)

definition = (
    FlowBuilder("claim_demo", "候选认领演示")
    .start("start", "发起")
    .user_task("lead", "直属上级审批", assignee="manager_of(initiator)")
    .user_task("finance", "财务复核（候选池）", candidate_groups=["'role:finance'"])
    .end("end", "结束")
    .connect("start", "lead").connect("lead", "finance").connect("finance", "end")
    .build()
)
engine.repository.deploy(definition)

instance_id = engine.runtime.start_process("claim_demo", start_user="u_zhang")

lead = engine.task.list_tasks(instance_id=instance_id)[0]
print(lead.assignee)        # u_dave —— u_zhang 的上级是 u_bob，但 org.yaml 里
                            # u_bob 把办理权委托给了 u_dave，解析时委托替换生效
engine.task.complete(lead.id, actor="u_dave")

mine = engine.task.list_tasks(instance_id=instance_id, candidate="u_fin1")
claimed = engine.task.claim(mine[0].id, "u_fin1")   # 从池里认领
engine.task.complete(claimed.id, actor="u_fin1")
```

查询口径（容易踩坑，第 12 章 FAQ 有展开）：

- `list_tasks(candidate="u_fin1")`＝「与我相关的候选」，**默认含已被他人认领的任务**
  （「还在池里没被抢走的」要组合 `assignee=""` 查）；
- 认领成功后任务的 `assignee` 变成认领人；`unclaim` 可以退回池里。

### 取人解析的兜底顺序

取人表达式解析结果为空（查无此人、函数返回空）时：**声明了候选槽且求出人**
就以池子等认领（不走兜底）；候选槽求值**也空**才回兜底——按节点的
`no_participant_policy`：`raise`（挂起+故障单，缺省）或 `to_admins`
（交给目录的 admin 角色兜底）。

**发起人自己出现在审批名单里怎么办**——四种处理，都是节点上的开关：

| 想要的效果 | 写法 | 发起人那一席 |
|---|---|---|
| 自己批自己不管 | 什么都不配 | 照常建待办 |
| 不让人自批，直接跳过 | `auto_pass_originator: true` | 跳过并计一票同意 |
| 不让人自批，交给上级办 | `originator_to_manager: true` | 换成上级，上级真办这一票 |
| 走过一遍的人不再批 | `auto_pass_previous` / `auto_pass_participated` | 跳过并计一票同意 |

`originator_to_manager` 在名单里**原位顶替**（发起人排第几棒，上级就接第几棒，
串行会签照旧）；上级查无或已经在名单里，这一席就撤销——名单因此全空时走上面
的兜底。它需要组织目录能取上级（`manager_of`），没配目录的话发布时有 WARNING、
运行期是技术故障，不会悄悄变成发起人自批。

## 组织目录与词汇插件

上面用到的 `manager_of` / `manager_chain` / `manager_at` / `users_with_role` /
`users_in_org` / `has_role` 六个函数**不在内核里**——内核不内置组织模型。它们来自
官方词汇插件 `contrib.cel_vocabulary`，需要配一个组织目录才有数据：

```python
from procedo import contrib
from procedo.api import EngineConfig, ProcessEngine, StaticOrgDirectory

org = StaticOrgDirectory.from_yaml("examples/org.yaml")   # YAML 静态目录
engine = ProcessEngine(
    EngineConfig(
        org=org,                                        # 目录挂进引擎
        expression_functions=contrib.cel_vocabulary(org) # 词汇注册（全位点生效）
    )
)
```

目录的 YAML 形状（users / departments / delegations / admins 四段）：

```yaml
users:
  u_zhang: {manager: u_bob, department: d_eng, roles: [developer]}
  u_fin1:  {manager: u_ceo, department: d_fin, roles: [finance]}
departments:
  d_eng: {head: u_bob, parent: d_all}
delegations:
  - {from: u_bob, to: u_dave, until: "2099-12-31"}
admins: [u_admin]
```

- `delegations` 段是**委托**：窗口期内 `u_bob` 的待办解析给 `u_dave` 代办
  （单跳、不递归、撤销留痕）——上面例子中 `manager_of(u_zhang)` 落到 `u_dave`
  就是它的效果。
- `manager_of` 只取一级上级。要多级（「请假三天以上须二级领导审批」）用
  `manager_chain` / `manager_at`：它们沿目录的 `manager_of` 逐级上溯，自指与
  成环按组织顶端截断。设组织链是 `u_e → u_m1 → u_m2 → u_ceo`：

  | 写法 | 含义 | 结果 |
  |---|---|---|
  | `manager_chain(initiator, 2)` | 第 1~2 级上级（列表，可做会签名单） | `['u_m1', 'u_m2']` |
  | `manager_chain(initiator, -1)` | 一直取到顶层 | `['u_m1', 'u_m2', 'u_ceo']` |
  | `manager_at(initiator, 2)` | 只要第 2 级；链不够长得 `null`（查无传播） | `'u_m2'` |

  起点须是人：`manager_chain('org:d_eng', 2)` 设计期就拦下，要从部门负责人
  起步写 `manager_at(manager_of('org:d_eng'), 1)`；层数写 0（或给 `manager_at`
  负数）是技术故障，不会静默返回空。
- 生产环境一般不用 YAML 静态目录，而是实现 `OrgDirectoryLike` 协议对接自己的
  组织系统，或用 DB 版 `DirectoryStore`（第 10 章）。协议里**引擎内核消费四个
  方法**：`is_member`（候选组归属判定）/ `snapshot`（办理人身份定格）/
  `delegation_of`（取人期委托替换）/ `admins`（无人兜底的管理员名单）——
  `subjects_in` / `manager_of` 由上面的词汇函数消费，宿主实现时这六个都要给。
- 查无一律返回空值不抛异常（None/空传播）；组织词汇在挂载时就要传目录
  （`cel_vocabulary(org)`），表达式求值期目录自身抛错＝技术故障。

另一个官方插件 `contrib.numeric_vocabulary()` 补六个数值/字符串散件
（`split` / `abs` / `max` / `min` / `sort` / `sum`），挂法相同。

## 注册你自己的函数

宿主自定义函数实现 `ExpressionFunctions` 协议——一个只有 `functions()` 方法的最小类，
返回「函数名 → ExpressionFunction」的表；每个函数用 `FunctionSignature` 声明参数与
返回类型（设计期校验据此检查函数名与元数）：

```python
from procedo.api import (
    EngineConfig, ExpressionFunction, FlowBuilder, FunctionSignature, ProcessEngine,
)

class VipVocabulary:
    def functions(self):
        def vip_level(user: str) -> str:
            return "gold" if user == "u_ceo" else "normal"
        return {
            "vip_level": ExpressionFunction(
                FunctionSignature(("one_user",), "string", label="客户等级"),
                vip_level,
            )
        }

engine = ProcessEngine(EngineConfig(expression_functions=VipVocabulary()))
```

之后条件与取人位都能写 `vip_level(initiator) == 'gold'`——发起人是 `u_ceo` 时走
专属审批臂，其他人走默认边直达终点（实测跑通）。两个注意点：

- 函数要**纯读**（不写变量、无副作用）——路由决策只属于引擎+条件求值；
- 返回 Python 原生值即可，注册面会统一抬升成 CEL 值；但参数侧收到的已是 CEL 值，
  null 要先判空再喂给自己的逻辑。

未注册的函数在设计期校验就报 ERROR（有注册表时）——图纸不会带着拼错的函数名上生产。

## 本章小结

- 一门语言 CEL、十三个保留标识符、一个 `node()` 函数——条件与取人共用同一套词汇。
- 整数与小数直接混算（`amount * 0.8`、`amount > 1000.5`）；混型比较按精确值（>2^53 不失真），算术返回 double；整数相除仍是整数除法，除零与小数取余报错。
- 找人四槽：单人 `assignee`、会签 `assignees`、候选 `candidate_users` / `candidate_groups`；
  候选池不指定办理人，等认领；组引用保留不展开、认领时现场判归属。
- 组织词汇是插件不是内核：`contrib.cel_vocabulary(org)` 一行挂上；委托在取人解析时替换生效。
- 宿主自定义函数走 `ExpressionFunctions` 注册，纯读、声明签名。

下一章讲任务办理的完整动作面：办结、驳回、会签、加签、协作与超时。
