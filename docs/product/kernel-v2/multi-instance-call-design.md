# 多实例子流程设计稿（A9，v2.3 第四批）

> **阅读说明（2027-01-02 对照代码补注）**：按人 / 按数据（`items`）多实例展开均已落地。后续 2027-01-01
> 同步/异步收口批给 `call_activity` 改了配置模型：删掉了 `is_synchronous` 和定义顶层 `invocation`，
> 改为 `wait_for_completion`（默认 true）与 `independent`（默认 false）两属性，「不等 + 非独立」组合在定义期报错（MI + 不等组合保留允许）。
> `child_total` / `child_completed` / `child_failed` 三个标识符**只在 `completion` 位点可用**。
> 现行参数与校验以 `docs/manual/08-async.md`、`03-definition.md` 和 `docs/manual/06-tasks.md` 为准。

| | |
|---|---|
| 状态 | **已实施（v2.3 第十三轮）**——契约三件套+失败语义+validator 全落地，见 spec 附录 B 第十三轮；**按数据展开（items）已实施（2026-12-30，第三十七轮）**——见文末「按数据展开」节 |
| 依据 | [delta-industry-benchmark.md §9](./delta-industry-benchmark.md)（Zeebe 契约定稿） |

## 字段与语义（Zeebe inputCollection/outputCollection 契约）

`CallActivitySpec.multi_instance: CallInstanceConfig | None`（新文件 definitions/call_instance.py，守 builtin.py 行数红线）：

```python
class CallInstanceConfig(BaseModel):
    subjects: list[str] = []        # 按人展开：取人表达式（CEL，复用 resolver：查无传播/上限护栏）
    items: list[str] = []           # 按数据展开：CEL 表达式，每个须返回数组、按序拼接（2026-12-30）
    completion: str = "all"          # "all" | CEL（注入 child_total/child_completed/child_failed）
    output_mode: str = "collect"    # collect=index 对齐聚合 list / merge=逐子覆写（仅单子）
```

`subjects` 与 `items` **二选一**（都空＝ERROR `call_mi.source_missing`，同时配＝ERROR
`call_mi.source_conflict`；原 `call_mi.subjects_empty` 退役）。

- **fan-out**：subjects 逐个解析（取人语义），每人一个子实例；**输入映射按子求值**
  且注入保留标识符 `subject`（catalog 入册，位点 mapping_input）——
  `input_mappings={"dept": "subject"}` 即每子拿自己的切片。
- **index 对齐**：子实例行新增 `parent_index` 列（迁移 0003）——第 k 个 subject 的
  子实例输出落聚合列表第 k 位；**未写 → `null` 占位**（下标稳定，并行完成序无关）；
  **空集合 → 节点立即完成**（等价 skip，显式成功不报错——Zeebe 同款）。
- **completion 只做「提前收工」不做失败机制**（C7 教训：提前完成丢失「谁反对」）：
  公式命中时终止剩余 running 子实例（直接置 cancelled+留事件，v1 不嵌套命令）；
  suspended 子不终止（管理员域）。缺省 `"all"`＝全员结算（completed+failed+terminated
  ==total）。
- **失败语义**：suspended/paused 子阻塞父（等待批已修：结算=终态四态）；提前收工的
  失败计数 `child_failed`∈{terminated,cancelled,failed} 供公式表达「任一失败即整体
  失败」（`child_failed > 0` 阻断）或「忽略失败」（`child_completed == child_total`）。
- **merge 仅限单子**（validator ERROR 拦 MI+merge——多子逐子覆写=last-wins 顺序
  不可控，正是 Zeebe 之前的 C7 公开痛点）。

## 目录与位点

catalog 新增：`subject`（type=subject，位点 mapping_input）；`child_total/child_completed/
child_failed`（type=int，新位点 completion——iter_expression_positions 对 MI completion
公式按该 kind 产出，静态检查表驱动接入）。

## 不做（本轮边界）

MI 内动态加实例（Zeebe 也不支持 add）；串行模式（N 个串联 call_activity 更直白）；
行级触发 isSheetTrigger（等 business_object/M-B）。

**验收**：三人三子全完（collect 对齐+null 占位）/ 空集即完 / 提前收工终止剩余 /
suspended 阻塞 / child_failed 公式两形态 / merge+MI 被拦 / 单子回归不变 / 模拟试跑
递归（simulated 子实例自动完成）。

## 按数据展开（items）【2026-12-30 增补，spec 第三十七轮】

针对「清单长度不固定、每一条都要走同一套步骤（可含审批/等待）、每条单独追踪」——飞书 aPaaS
「列表循环」对拍确认的唯一真缺口（典型：离职交接逐项资产确认）。不新增节点：

- `multi_instance.items`：CEL 表达式列表，每个须返回数组、按书写顺序拼接；**数据不去重**
  （两条一样的明细就是两项——与按人展开不同）；空数组＝节点立即完成（同 skip 语义）。
- 输入映射按子求值时注入 **`item`**（当前这一条）与 **`index`**（序号，从 0 起、与 collect
  聚合下标一致）——与 `subject` 同列 catalog@mapping_input。子流程要用就经
  `input_mappings` 传：`input_mappings={"asset": "item", "seq": "index"}`、
  `output_mappings={"receipts": "asset.code"}`（结果按条目顺序收回）。
- 展开/汇聚/聚合机制原样复用：`parent_index` 记序、collect 对齐、null 占位、completion
  三计数公式。某条出错其余照跑；整体成败交给 completion（如 `child_failed > 0` 即提前收工）。
- 条数上限复用 `EngineConfig.max_participants`（拒绝而非截断）；items 求值错 / 结果不是数组 /
  超上限＝技术故障（挂起 + 故障单；首节点直接整笔回滚）。
- 词汇/位点：`item` / `index` 入 catalog（保留标识符，13 个），只在子流程输入映射位可用；
  按人注入 `subject`、按数据注入 `item`/`index`，交叉引用设计期 ERROR
  （`expression.subject_without_mi` / `expression.item_without_items`）；`items` 表达式本身走
  新位点 `mi_items`（规则组 `call_mi.items.*`，父实例上下文求值、引用不到按子注入词）。
- **实施踩坑**：① 展开原来「建一个、激活一个」——子流程不含人工节点时首个子实例同步跑完会
  立刻唤醒父节点做汇聚判定，兄弟行还没建，父节点被判成「全员结算」、聚合只剩第一条（按人/
  按数据都有；改「先建全部行、再逐个激活」，展开逻辑独立 `engine/subprocess_fanout.py`）；
  ② Mermaid 导出遇多实例子流程节点崩（标注只认会签的 `mode`，已修）；③ 变量类型补 `object`
  （「当前这一条」多是 JSON 对象）。
- 验收：`tests/semantics/test_mi_items.py`、`tests/suite/test_mi_items.py`（覆盖矩阵
  `subprocess.mi_items`）、`tests/test_skill_recipes.py` 实跑 Skill 示例、自动完成子流程回归
  （按人/按数据各一）、Mermaid 回归（见测试清单）。
