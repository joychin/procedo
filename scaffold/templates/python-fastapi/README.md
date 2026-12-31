# {{project_name}}

由 `procedo scaffold new` 生成。

```bash
pip install "procedo[conformance]" "uvicorn[standard]"   # conformance extra 已含 fastapi；运行服务另需 uvicorn
uvicorn app.main:app --port 8000                       # 起服务（另开终端可跑契约）
procedo conformance run -c procedo-conformance.json    # 跑宿主契约（建议在测试库/副本上跑）
pytest tests/test_conformance.py                       # CI 内跑（自带临时库）
```

文件归属：`app/procedo_*.py`、`conformance/`、`procedo-conformance.json`、`tests/test_conformance.py` 为 E（engine-owned，随上游快进）；其余为 H（host-owned，你随便改）。
