# 设计器后端参考示例（web）

设计器与审计面 FastAPI 后端，随 sdist 分发、不进 wheel。与 `designer/` 前端配套，定位为「可拷改的参考工程」：路由、草稿落盘、鉴权方式都按宿主需要改。

- 挂载到自己的引擎（推荐独立子应用，路由/state/错误处理器隔离在挂载子树内）：
  `app.mount('/designer', create_designer_app(engine, definitions_dir=..., drafts_dir=...))`；
  直接挂宿主 app 的旧形态：`register_designer_routes(app, engine, ...)`；独立起服务：`create_app()`。
- 前端 `apiBase` 配挂载前缀（同域根路径留空；挂在 `/designer` 就传 `'/designer'`，实际请求 `/designer/api/...`）。
- 草稿存储：文件型 `DraftStore`（`drafts.py`），根目录优先级 `drafts_dir` 参数 > `<definitions_dir>/.drafts` > 文件库同级 `.drafts` > 每实例临时目录；不写引擎表，发布成功即删草稿文件。
- 表达式函数词汇：经 wheel `procedo.contrib.vocabulary`（`PROCEDO_VOCABULARY` 环境变量 / 显式 `vocabulary=` / 目录默认词汇）。
- `/designer-lib`、`/designer-demo` 静态挂载：前端产物目录**显式**给（`designer_lib_dir=` 参数或 `PROCEDO_DESIGNER_LIB` 环境变量，指向 `npm run build:lib` 的 `designer/dist-lib` 或 sdist 内预构建产物）；不按文件位置猜仓库根，目录不存在直接报错。
- 启动（仓库根）：`uv run uvicorn examples.web.app:app --port 8080`；要看 `/designer-demo` 加
  `PROCEDO_DESIGNER_LIB=./designer/dist-lib`。

## 跑本示例测试

```bash
uv run pytest examples/web/tests
```
