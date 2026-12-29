"""PyPI README 链接改写守卫：scripts/pypi_readme.py 的改写逻辑与工作流接线。

来源：2026-12-29 发布 0.3.1 后发现 PyPI 渲染项目描述不改写相对链接——README 里的
docs/…、skills/… 在 PyPI 页全是死链（0.3.0 起就存在）。修法＝publish 工作流在
`uv build` 前原位改写（仓库 README 保持相对链接，GitHub 渲染需要）。这里钉住：
改写规则本身、幂等性、围栏代码块豁免、工作流接线不被移除、以及对真实 README
改写后不再残留相对链接。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "pypi_readme.py"
_WORKFLOW = _ROOT / ".github" / "workflows" / "publish.yml"


def _load():
    spec = importlib.util.spec_from_file_location("pypi_readme", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_relative_link_becomes_github_absolute() -> None:
    rewritten = _load().rewrite("[手册](docs/manual/README.md)")
    assert rewritten == "[手册](https://github.com/joychin/procedo/blob/main/docs/manual/README.md)"


def test_anchor_and_absolute_links_untouched() -> None:
    text = "[跳转](#quick-start) 与 [GitHub](https://example.com/x) 保持原样"
    assert _load().rewrite(text) == text


def test_link_with_fragment_keeps_anchor() -> None:
    rewritten = _load().rewrite("[API](docs/API.md#四服务)")
    assert rewritten == "[API](https://github.com/joychin/procedo/blob/main/docs/API.md#四服务)"


def test_rewrite_is_idempotent() -> None:
    once = _load().rewrite("[手册](docs/manual/README.md)")
    assert _load().rewrite(once) == once


def test_fenced_code_blocks_are_exempt() -> None:
    text = "```text\n看这个 [x](docs/y.md)\n```\n[真链接](docs/z.md)"
    rewritten = _load().rewrite(text)
    assert "[x](docs/y.md)" in rewritten  # 代码块内不动
    assert "](https://github.com/joychin/procedo/blob/main/docs/z.md)" in rewritten


def test_real_readme_has_no_relative_links_left_after_rewrite() -> None:
    import re

    text = _load().rewrite((_ROOT / "README.md").read_text(encoding="utf-8"))
    outside_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    leftovers = [
        target
        for target in re.findall(r"\]\(([^)\s]+)\)", outside_fences)
        if not re.match(r"^(https?://|mailto:|#)", target)
    ]
    assert not leftovers, f"改写后仍残留相对链接：{leftovers}"


def test_publish_workflow_runs_the_rewrite_before_build() -> None:
    workflow = _WORKFLOW.read_text(encoding="utf-8")
    assert "scripts/pypi_readme.py" in workflow
    assert workflow.index("pypi_readme.py") < workflow.index("uv build")
