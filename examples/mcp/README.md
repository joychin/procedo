# MCP 服务壳参考示例（examples/mcp）

这是把 procedo 的 **21 个 MCP 工具**通过 MCP 标准 stdio（标准输入输出）协议暴露给 AI 客户端（Claude Desktop、Cursor 等）的最小参考服务。

分工边界：

- **契约核留在 pip 安装的 wheel 里**（`procedo/contrib/mcp/`）：21 个工具的清单、参数模型、参数校验、错误分类都在 `catalog.py` 与执行器里，**不依赖 `mcp` SDK**，方便单元测试和二次封装。
- **stdio 传输壳在本目录 `server.py`**：负责连上 `mcp` Python SDK、处理 stdio 消息收发，以及把引擎返回包装成 MCP 的 `CallToolResult`（出错时 `isError=True`）。随源码包（sdist）分发、不进 wheel——宿主想换传输协议（如 HTTP/SSE）或加鉴权/限流/审计时，拷这个文件去改比改包内代码干净。

## 安装依赖与启动

`mcp` 不在核心依赖里，需要自己装（同时建议装 `anyio`）：

```bash
pip install procedo "mcp>=1.10.1,<2" anyio
```

> 在仓库源码目录里跑还要能 import 到 `examples.mcp`（直接在仓库根目录跑，或把 `examples/mcp` 拷成你项目里的包并相应调整 `python -m <你的包>.server`）。

启动 stdio 服务（**日志只能写 stderr，绝不能往 stdout 打印普通日志**，否则客户端 JSON-RPC 解析会被污染）：

```bash
PROCEDO_DB=/tmp/mcp-procedo.db python -m examples.mcp.server
```

支持的进程级环境变量（在 `server.py` 里通过 `procedo.contrib.assembly.assemble_engine` 统一装配）：

| 环境变量 | 作用 | 默认值 |
|---|---|---|
| `PROCEDO_DB` | 引擎连接库（SQLite 文件路径或 SQLAlchemy URL） | `./procedo.db`（在运行目录生成） |
| `PROCEDO_ORG` | 组织目录 YAML 路径（配了它，流程里 `manager_of` 等组织函数可用） | 不配则无组织目录 |
| `PROCEDO_SETUP` | 自定义装配模块（提供 `nodes` / `org` / `vocabulary` / `handlers` 钩子函数） | 不配 |
| `PROCEDO_VOCABULARY` | 追加自定义表达式函数，格式 `模块:工厂函数` | 不配 |

AI 工具调 `start_instance` / `complete_task` 等会改数据的工具时，和人工办理走**同一套任务与状态机规则**，操作人同样记 `acted_by`。MCP 工具层**不做身份鉴权**——接入公网或团队共享环境时，在宿主网关或外层封装里限制谁能调用写工具。

## 21 个工具清单（与 `procedo.contrib.mcp.TOOL_NAMES` 一致）

按功能分成四组共 **21** 个（与 wheel 里 `procedo.contrib.mcp.TOOL_NAMES` 完全一致）：

| 分组 | 数量 | 工具名 |
|---|---|---|
| 流程定义与预演 | 5 | `validate_spec`、`deploy`、`list_definitions`、`dry_run`、`definition_drift` |
| 实例、消息与生命周期 | 9 | `start_instance`、`query_instance`、`signal_instance`、`publish_message`、`update_instance_variables`、`pause_instance`、`resume_instance`、`terminate_instance`、`cancel_instance` |
| 故障单查看与处理 | 2 | `list_incidents`、`resolve_incident` |
| 待办查询与任务办理 | 5 | `list_my_tasks`、`claim_task`、`complete_task`、`reject_task`、`anticipate_task` |

下面按字母表列出全部 21 个名字，方便检索核对：

1. `anticipate_task`
2. `cancel_instance`
3. `claim_task`
4. `complete_task`
5. `definition_drift`
6. `deploy`
7. `dry_run`
8. `list_definitions`
9. `list_incidents`
10. `list_my_tasks`
11. `pause_instance`
12. `publish_message`
13. `query_instance`
14. `reject_task`
15. `resolve_incident`
16. `resume_instance`
17. `signal_instance`
18. `start_instance`
19. `terminate_instance`
20. `update_instance_variables`
21. `validate_spec`

## 跑本示例测试

在仓库根目录执行（示例测试不在默认 pytest 收集范围内，需显式指定路径）：

```bash
.venv/bin/pytest examples/mcp/tests      # 或 uv run pytest examples/mcp/tests
```
