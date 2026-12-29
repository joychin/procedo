"""设计器样式作用域（第三十二轮）：npm 嵌入形态不得污染宿主页面。

index.css 的每条顶层规则都必须挂在容器类 ``.procedo-designer`` 下
（``:root`` / ``body`` / ``html`` / ``#root`` / ``*`` 已在作用域化时改为容器）；
``@keyframes`` 例外——只登记动画名，不产生选择器作用域。
"""

from __future__ import annotations

from pathlib import Path

DESIGNER = Path(__file__).resolve().parents[1] / "designer"
CSS = DESIGNER / "src" / "index.css"
APP = DESIGNER / "src" / "App.tsx"
ROOT = ".procedo-designer"


def _top_level_selectors(css: str) -> list[str]:
    selectors: list[str] = []
    i, n = 0, len(css)
    while i < n:
        while i < n and css[i].isspace():
            i += 1
        if i >= n:
            break
        if css.startswith("/*", i):
            i = css.index("*/", i) + 2
            continue
        end = css.index("{", i)
        header = css[i:end].strip()
        depth, j = 0, end
        while j < n:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if not header.startswith("@keyframes"):
            for part in header.split(","):
                selectors.append(part.strip())
        i = j + 1
    return selectors


def test_every_top_level_rule_is_container_scoped() -> None:
    offenders = [
        selector
        for selector in _top_level_selectors(CSS.read_text(encoding="utf-8"))
        if not selector.startswith(ROOT)
    ]
    assert offenders == [], f"未作用域化的顶层选择器（会污染宿主页）：{offenders}"


def test_app_root_carries_container_class() -> None:
    assert ROOT.lstrip(".") in APP.read_text(encoding="utf-8")
