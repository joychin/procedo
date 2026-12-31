# 设计器后端参考示例（web）

设计器与审计面 FastAPI 后端，随 sdist 分发、不进 wheel。与 `designer/` 前端配套，定位为「可拷改的参考工程」：路由、草稿落盘、鉴权方式都按宿主需要改。

- 挂载到自己的引擎：`register_designer_routes(app, engine, definitions_dir=..., drafts_dir=...)`；独立起服务：`create_app()`。
- 草稿存储：文件型 `DraftStore`（`drafts.py`），根目录优先级 `drafts_dir` 参数 > `<definitions_dir>/.drafts` > 文件库同级 `.drafts` > 每实例临时目录；不写引擎表，发布成功即删草稿文件。
- 表达式函数词汇：经 wheel `procedo.contrib.vocabulary`（`PROCEDO_VOCABULARY` 环境变量 / 显式 `vocabulary=` / 目录默认词汇）。
- `/designer-lib`、`/designer-demo` 静态挂载：自动探测仓库 `designer/dist-lib`（仅本仓库内演示便利；拷到宿主项目无该目录时自动不挂载，宿主自行挂载前端产物）。
- 启动（仓库根）：`uv run uvicorn examples.web.app:app --port 8080`。

## 跑本示例测试

```bash
uv run pytest examples/web/tests
```
