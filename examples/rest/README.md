# REST 传输面参考示例（rest）

FastAPI `/v2` 对外集成面参考实现，随 sdist 分发、不进 wheel。适合想复用现成 REST 契约、但鉴权/异常体/框架（或干脆换 Web 框架）要自己掌控的宿主：直接拷目录改。

- 装配：`from examples.rest import create_app`（独立进程）或 `register_rest_routes(app, engine)`（挂进既有 FastAPI）。
- 启动（仓库根）：`uv run uvicorn examples.rest.app:app --port 8000`。内置轮询 `PROCEDO_JOBS` 缺省 `on`：已装 `procedo[jobs]` 时后台跑 APScheduler；未装时降级为告警并跳过轮询、HTTP 照常启动（跑 `procedo tick` 或设 `PROCEDO_JOBS=off`）。
- 依赖约定：`PROCEDO_DB` / `PROCEDO_ORG` / `PROCEDO_SETUP`（四扩展钩子经 wheel 内 `procedo.contrib.assembly.assemble_engine` 生效）。
- 内核调用只经 `procedo.api`；游标编码、错误映射工具函数同包相对引用（`_common.py` 的状态码映射来自 wheel `procedo.contrib._http_errors`）。
- 包内互相引用全用相对 import；拷到宿主时可把 `examples.rest` 包名换成任意顶层名。FastAPI 与 uvicorn 已移出核心依赖，宿主自行安装：`pip install fastapi "uvicorn[standard]"`。

## 跑本示例测试

```bash
uv run pytest examples/rest/tests
```
