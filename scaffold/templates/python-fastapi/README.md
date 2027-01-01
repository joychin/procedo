# {{project_name}}

由 `procedo scaffold new` 生成。

```bash
pip install "procedo[conformance]" "uvicorn[standard]"   # conformance extra 已含 fastapi；运行服务另需 uvicorn
uvicorn app.main:app --port 8000                       # 起服务（另开终端可跑契约）
procedo conformance run -c procedo-conformance.json    # 跑宿主契约（建议在测试库/副本上跑）
pytest tests/test_conformance.py                       # CI 内跑（自带临时库）
```

文件归属：`app/procedo_*.py`、`conformance/`、`procedo-conformance.json`、`tests/test_conformance.py` 为 E（engine-owned，随上游快进）；其余为 H（host-owned，你随便改）。

## 可选：只读设计器（流程图审阅）

`app/procedo_designer.py` 的 `mount_designer` 负责把设计器挂成独立子应用（`/designer`）、
挂前端产物（`/designer-lib`）并注册只读页面 `/designer-view?code=<定义 code>`。默认不启用；
启用两步：

1. 拷 `examples/web/` 进宿主，给 `create_app` 传设计器后端注册函数
   （`register_designer_routes`，与宿主引擎同源；路由/state/错误处理器隔离在 `/designer` 子树内）；
2. 把 `designer/dist-lib/`（`npm run build:lib` 或 sdist 预构建产物）放好，设
   `PROCEDO_DESIGNER_LIB=<该目录>`（或传 `designer_lib_dir=`）。

两者都就位后，待办详情页出现「查看流程图」入口（只读模式；模拟实例与 `readonly`
只是 UI 模式——设计器 API 的写端点零鉴权，凭据与拦截归你的网关）。
