"""GitHub Actions workflow YAML 语法守卫。

来源：0.5.0 发布走查（2026-12-31）——`5da177c` 在 `gates.yml` 步骤名里写了未加引号的
`: `，本地全量测试发现不了，push 后 GitHub 在解析阶段报 `mapping values are not allowed here`
直接零 job 失败。用 PyYAML 解析全部 workflow 文件把这类纯语法错误拦在提交门禁内。
"""

from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOWS = sorted((_ROOT / ".github" / "workflows").glob("*.yml"))


@pytest.mark.parametrize("path", _WORKFLOWS, ids=lambda p: p.name)
def test_workflow_yaml_parses(path: Path) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and "jobs" in data and data["jobs"], path
