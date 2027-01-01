# examples：可抄资产

按「你要什么」取用。流程定义是 JSON 单一事实源（YAML 不支持）；
每个流程模板都可 `uv run procedo deploy examples/<模板>.json` 发布、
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

以下参考工程均随 sdist 分发、不进 wheel；推荐 `procedo scaffold new <目录> --with <选项>` 拷入宿主
`reference/` 后再改（`--with` 支持 `todo-center` / `org-directory` / `rest` / `web` / `mcp`）：

- [todo_center/](todo_center/todo_center.py)：**待办中心单文件参考实现**——FastAPI + 内嵌页面，
  `uv run uvicorn examples.todo_center.todo_center:app --port 8021` 直接跑；六条宿主契约与
  证据页见 [docs/manual/13-surrounding-assets.md](../docs/manual/13-surrounding-assets.md)。
- [org_directory/](org_directory/store.py)：**DB 版组织目录参考实现**——6 张独立 org 表，
  用 `from examples.org_directory import open_directory` 打开独立目录库，或 `DirectoryStore(engine.session_factory)`
  与引擎共用会话工厂；也可 `scaffold --with org-directory` 拷入（见目录内 README）。
- [rest/](rest/app.py)：**对外 REST `/v2` 参考实现**——自装 `fastapi` / `uvicorn` 后
  `uv run uvicorn examples.rest.app:app --port 8900`（内置 Job 轮询需另装 `procedo[jobs]`，缺依赖时降级只跑 HTTP）。
- [web/](web/app.py)：**设计器后端与文件草稿参考实现**——自装 `fastapi` / `uvicorn` 后
  `PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app --port 8901`（草稿写文件，不写运行时库）。
- [mcp/](mcp/server.py)：**MCP stdio 服务壳参考实现**——自装 `mcp>=1.10.1,<2` 后
  `python -m examples.mcp.server` 启动 stdio 服务（21 工具契约核在 wheel 的 `procedo.contrib.mcp`）。

## 引擎 API demo（扩展机制示范）

- [ai_review_demo.py](ai_review_demo.py)：自定义节点三步法（Spec + Behavior + 注册）
- [cel_poc.py](cel_poc.py)：CEL 表达式护栏探针

## pilot/（走查层资产）

`build_templates.py` 与 5 个走查模板，由 `tests/pilot/` 消费——引擎语义走查的
可重放载具，不是集成示例。
