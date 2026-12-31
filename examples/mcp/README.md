# MCP 传输壳参考示例（mcp）

MCP stdio 传输壳参考实现，随 sdist 分发、不进 wheel。21 个工具的定义、入参守卫与错误分类契约核留在 wheel（`procedo.contrib.mcp`），本示例只做 stdio 协议接入与 `CallToolResult(isError=True)` 包装。

- 为什么不进 wheel：与 `rest`/`web` 同理，MCP server 绑死 `mcp` SDK 且宿主常有自己的鉴权/传输/会话治理想法，拷 `server.py` 改比 monkey-patch 干净；`catalog.py` 传输无关且零 SDK 依赖，故契约单源留包内。
- 启动（stdio，仓库根）：`uv run python -m examples.mcp.server`（`PROCEDO_DB` / `PROCEDO_SETUP` 经 `assembly` 装配）。
- 依赖：`mcp` 已移出核心依赖，宿主自行安装：`pip install "mcp>=1.10.1,<2" anyio`。

## 跑本示例测试

```bash
uv run pytest examples/mcp/tests
```
