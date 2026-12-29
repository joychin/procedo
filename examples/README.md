# examples：可抄资产

四类资产，按「你要什么」取用。流程定义是 JSON 单一事实源（YAML 不支持）；
每个模板都可 `uv run procedo deploy examples/<模板>.json` 发布、
`uv run procedo graph examples/<模板>.json` 出图。

## 流程模板（deploy 直接用，配 org.yaml 组织）

| 模板 | 讲什么 |
|---|---|
| [01_simple_approval.json](01_simple_approval.json) | 串行审批（最小起步） |
| [02_countersign_branch.json](02_countersign_branch.json) | 条件分支 + 并行会签（严格过半出口公式） |
| [03_call_activity.json](03_call_activity.json) | 子流程（含多实例子流程） |
| [04_expense_claim.json](04_expense_claim.json) | 报销全要素：分支 + 会签 + 驳回回退 + 传阅 |
| [05_timeout_reassign.json](05_timeout_reassign.json) | 超时提醒 + 超时改派（配 [05_timeout_scenario.json](05_timeout_scenario.json) 可回归验证） |
| [org.yaml](org.yaml) | 组织目录示例（用户/部门/主管/委托/管理员），取人函数靠它解析 |

## 剧本资产（可执行验收，流程跑没跑通给证据）

- [04_expense_walkthrough.json](04_expense_walkthrough.json)：演练台剧本（`procedo walkthrough`，
  逐动作推进、每步打步单）
- [04_expense_scenario.json](04_expense_scenario.json) / [05_timeout_scenario.json](05_timeout_scenario.json)：
  场景回归脚本（`procedo scenario run`，断言 + 覆盖照明；虚拟时钟推进超时全兑现）

## 参考应用（AI/开发者抄改的起点）

- [todo_center/](todo_center/todo_center.py)：**待办中心单文件参考实现**——FastAPI + 内嵌页面，
  `uv run uvicorn examples.todo_center.todo_center:app --port 8021` 直接跑；六条契约与
  证据页见 [skills/procedo-integration/SKILL.md](../skills/procedo-integration/SKILL.md)。

## 引擎 API demo（扩展机制示范）

- [ai_review_demo.py](ai_review_demo.py)：自定义节点三步法（Spec + Behavior + 注册）
- [cel_poc.py](cel_poc.py)：CEL 表达式护栏探针

## pilot/（走查层资产）

`build_templates.py` 与 5 个走查模板，由 `tests/pilot/` 消费——引擎语义走查的
可重放载具，不是集成示例。
