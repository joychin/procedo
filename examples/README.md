# examples：可以直接抄走、改改就用的现成资产

这个目录放两类东西：
1. **流程模板与验收剧本**（JSON 文件）：用 `procedo deploy` / `procedo graph` / `procedo scenario` / `procedo walkthrough` 直接跑。
2. **五个参考工程**（Python 包）：待办中心、组织目录库、REST 接口、设计器后端、MCP 服务。它们随源码包（sdist）分发，**不在 pip 安装的 `procedo` wheel 包里**——通过 `procedo assets fetch` 下载解包后，直接拷目录改。

> **格式约定**：流程定义只接受 **JSON**，不支持 YAML。`org.yaml` 那个 YAML 文件是组织通讯录，不是流程定义。
>
> **命令里的 `--db`**：多数命令默认写当前目录 `./procedo.db`（根目录残留 `procedo.db*` 会触发本仓库 `tests/conftest.py` 的 fail-fast 拦截）。自己试跑时建议像下面示例一样显式指定一个临时库路径；`procedo walkthrough` 不带 `--db` 时默认用内存库，跑完即弃。

## 一、流程模板（5 个，都在本目录）

下面命令在仓库根目录执行（已安装 `.venv` 时可把 `uv run procedo` 换成 `.venv/bin/procedo`）：

| 文件 | 流程编码（`code`）与节点走向 | 讲什么 |
|---|---|---|
| [01_simple_approval.json](01_simple_approval.json) | `simple_approval`：`start` → `manager`（`user_task`，办理人 `'u_manager'`）→ `finance`（`user_task`，办理人 `'u_finance'`）→ `end` | 最小串行审批。**指定具体字符串的办理人不查组织目录**，所以不配置组织也能跑通 |
| [02_countersign_branch.json](02_countersign_branch.json) | `countersign_branch`：`start` → `manager` → `route`（`branch` 条件分支）→ `director`（并行会签 `user_task`，`approve_exit` 为 `task.approve_count * 100 >= task.item_count * 50`，即**达到 50%** 就通过）/ `notify`（`cc_task` 抄送）→ `end` | 条件分支 + 并行会签过半出口公式 + 抄送通知 |
| [03_call_activity.json](03_call_activity.json) | `call_activity_demo`：`start` → `manager`（`user_task`）→ `sub_check`（`call_activity`，`process_code` 为 **`compliance_check`**，输入映射 `{amount: amount}`、输出映射 `{compliance_result: compliance_result}`）→ `end` | 主流程调子流程（需要目标子流程已发布，见下方说明） |
| [04_expense_claim.json](04_expense_claim.json) | `expense_claim`：`start` → `submit` → `manager` → `route`（`branch`）→ `finance` / `cfo`（`cfo` 为并行会签，`approve_exit` 为 `task.approve_count * 100 > task.item_count * 50`，**严格过半**）/ `notify`（`cc_task`）→ `end` | 报销全要素：分支、会签、驳回回退、传阅 |
| [05_timeout_reassign.json](05_timeout_reassign.json) | `approval_timeout`：`start` → `submit` → `manager` → `cfo` / `notify` → `end`，配节点超时时限（`deadline`） | 超时提醒 + 超时改派；配 [05_timeout_scenario.json](05_timeout_scenario.json) 用虚拟时钟测超时 |
| [org.yaml](org.yaml) | 顶层含 `users`（如 `u_zhang` 的上级是 `u_bob`）、`departments`、`delegations`（`u_bob` 委托给 `u_dave`）、`admins`（`[u_admin]`） | 静态组织目录示例。流程公式里写 `manager_of(initiator)` 这类组织函数时，要把它配给引擎（设环境变量 `PROCEDO_ORG=examples/org.yaml` 给参考服务用，或在代码里传给 `EngineConfig(org=...)`） |

### 运行 03 子流程示例前：先发布编码为 `compliance_check` 的子流程

`03_call_activity.json` 的 `sub_check` 节点按编码 `compliance_check` 找已发布的子流程定义——**仓库里没有单独放 `compliance_check.json` 这个文件**，所以直接 deploy 03 后跑到子流程节点会因为找不到目标而失败（若 03 的子流程绑定配置在部署期校验需要目标已发布，deploy 阶段就会报出来）。先准备一个 `code` 为 `compliance_check` 的定义发布到**同一个库**即可。

最小可用的子流程 JSON（保存为 `/tmp/compliance_check.json`，已通过引擎装载验证）：

```json
{
  "code": "compliance_check",
  "name": "合规检查子流程",
  "version": 1,
  "status": "published",
  "nodes": [
    {"code": "start", "kind": "start"},
    {"code": "end", "kind": "end"}
  ],
  "flows": [{"source": "start", "target": "end"}]
}
```

连线的起止字段是 `source` 和 `target`（不是 `from`/`to`）。文件顶层的 `version` 字段会被 `load_definition` 忽略，`status` 写 `"published"`（写 `"draft"` 也会被当作已发布处理），真正发什么版本号由 `deploy` 命令决定。然后：

```bash
procedo deploy /tmp/compliance_check.json --db /tmp/p_demo.db
procedo deploy examples/03_call_activity.json --db /tmp/p_demo.db
procedo graph examples/03_call_activity.json     # 输出 Mermaid 流程图
```

## 二、验收剧本与演练台剧本（跑通给证据）

| 文件 | 类型 | 怎么跑（仓库根目录） |
|---|---|---|
| [04_expense_walkthrough.json](04_expense_walkthrough.json) | 演练台剧本（逐步推进真实实例，打印路由、变量变化和事件） | `procedo walkthrough examples/04_expense_claim.json --script examples/04_expense_walkthrough.json`（注意**第一个位置参数是流程模板 JSON**，剧本通过 `--script` 传；缺省 `--script` 进入交互模式） |
| [04_expense_scenario.json](04_expense_scenario.json) | 场景回归脚本（写操作步骤与断言，可断言覆盖的节点数） | `procedo scenario run examples/04_expense_claim.json examples/04_expense_scenario.json --deploy --db /tmp/p_s04.db -v` |
| [05_timeout_scenario.json](05_timeout_scenario.json) | 超时场景回归脚本（`clock` 步推进虚拟时钟，超时自动兑现） | `procedo scenario run examples/05_timeout_reassign.json examples/05_timeout_scenario.json --deploy --db /tmp/p_s05.db -v` |

`scenario run` 参数顺序是 **`{流程定义 JSON} {场景脚本 JSON}`**（定义在前、场景在后）。加 `--deploy` 会先按该文件内容部署再跑；退出码 `0` 全绿、`1` 断言失败、`2` 脚本或引擎错误。场景步支持的三种形状：`{"node":"节点code","action":"complete","by":"用户"}`、`{"wait":"等待消息名","result":"..."}`、`{"clock":{"advance_minutes":60}}`（或 `{"clock":{"advance_to_next_event":true}}`）。

## 三、五个参考工程（宿主拿来改的起点）

推荐不要直接往 pip 包目录里找它们（wheel 里没有）。两种正规获取方式：

1. **用脚手架生成项目并附带参考代码**（下载与已装版本一致的 sdist 后执行）：

   ```bash
   # 下载并解包 sdist 到指定空目录（只解包不安装，可指定 --index-url 国内镜像）
   procedo assets fetch --dest ./procedo-src --version 0.6.0
   # --with 合法值共 6 个：todo-center / designer / org-directory / rest / web / mcp（可写多次或逗号分隔）
   procedo scaffold new ./myapp --from ./procedo-src --with org-directory --with rest
   ```

   `--with org-directory / rest / web / mcp` 会把对应参考工程拷到生成项目的 `reference/<目录>/`（**不含它们的 tests**，避免和宿主自己的测试同名冲突），归属标为宿主（host），你随便改。`--with todo-center` 把 `todo_center` 参考实现拷到 `reference/todo_center/` 作对照——**注意：默认模板的主应用 `/` 和手机端 `/m` 本来就已经内置了完整待办中心页面，不需要再加 `--with todo-center` 才有待办页**。`--with designer` 不会替你下载源码，只把当前 designer 版本号写进锁文件并打印获取 `designer/` 源码和 `dist-lib` 构建产物的指引（详见脚手架 README）。

2. **直接在仓库根目录运行参考工程**（自装对应依赖后）：

   - **[todo_center/](todo_center/todo_center.py)：可挂载的待办中心参考实现**
     文件分工：纯 JSON 待办路由在 `procedo_host.py`（`build_router(..., api_prefix="/api")` 只返回 FastAPI `APIRouter`）；宿主业务与登录壳在 `todo_center.py`（`create_app()` 工厂，登录是 `?as=<用户>` 演示假登录）；设计器挂载辅助在 `procedo_designer.py`；外置页面在 `static/todo-center/`（桌面四视图 + `/m` 移动端）。
     启动：
     ```bash
     uv run uvicorn examples.todo_center.todo_center:app --port 8021
     ```
     待办宿主六条契约、证据接口与挂载方式见 [docs/manual/13-surrounding-assets.md](../docs/manual/13-surrounding-assets.md)。`procedo_host.py`、`procedo_designer.py` 和 `static/todo-center/` 与脚手架模板里的同名文件有逐字节一致性守卫——**要改页面或路由请先改脚手架模板再同步副本**。
   - **[org_directory/](org_directory/store.py)：6 张表的数据库组织目录**——`DirectoryStore` / `open_directory`，支持部门树、角色、委托与审计。详见 [org_directory/README.md](org_directory/README.md)。
   - **[rest/](rest/app.py)：REST `/v2` 接口面**（40 个路径模板 / 41 个操作）——自装 `fastapi`、`uvicorn[standard]`，跑 `uv run uvicorn examples.rest.app:app --port 8000`（超时轮询需 `procedo[jobs]`，默认 `PROCEDO_JOBS=on`，缺依赖只告警跳过轮询、HTTP 照跑）。详见 [rest/README.md](rest/README.md)。
   - **[web/](web/app.py)：设计器后端**（草稿/流程/表单/模型 JSON 文件接口）——自装 `fastapi`、`uvicorn[standard]`，跑 `PROCEDO_DEFINITIONS_DIR=./examples uv run uvicorn examples.web.app:app --port 8901`。详见 [web/README.md](web/README.md)。
   - **[mcp/](mcp/server.py)：MCP stdio 服务壳**——自装 `mcp>=1.10.1,<2`，跑 `python -m examples.mcp.server`（21 个工具的契约核在 wheel 里的 `procedo.contrib.mcp`）。详见 [mcp/README.md](mcp/README.md)。

## 四、引擎 API 演示脚本（扩展机制）

- [ai_review_demo.py](ai_review_demo.py)：自定义节点三步走（定义 Spec + 行为 Behavior + 注册进 Registry）。跑：`uv run python examples/ai_review_demo.py`。
- [cel_poc.py](cel_poc.py)：CEL 表达式沙箱护栏探针（测试哪些写法允许、哪些被拦）。
- `pilot/`：引擎语义走查用的流程模板与生成脚本（`build_templates.py` 与 5 个走查模板，由 `tests/pilot/` 消费），是内部测试载具，不是业务集成示例。

> 目录里如果出现本地的 `forms/`、`models/` 子目录，可能是运行设计器测试时生成的临时表单/模型记录目录（被 git 忽略），不属于正式发布的示例模板清单。
