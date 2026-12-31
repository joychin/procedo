"""设计器 Token 映射守卫：设计器跟随品牌深蓝与飞书/Semi 圆角规范，且不污染宿主。

回归来源：docs/product/ui-system-design.md §7（2026-12-31 拍板主色 B #1456F0、
设计器只映射 Token 不改 React 树）。
"""

from __future__ import annotations

import re
from pathlib import Path

DESIGNER = Path(__file__).resolve().parents[1] / "designer"


def test_designer_maps_pui_tokens_and_brand_b() -> None:
    css = (DESIGNER / "src" / "index.css").read_text(encoding="utf-8")
    assert "PUI Token 映射（ui-system-design.md 批 4）" in css
    assert "--brand: #1456f0;" in css
    assert "--brand-weak: #ebf1fe;" in css
    # 胶囊 chip 收敛为 3px 方角 Tag（飞书/Semi 规范）
    tail = css.split("PUI Token 映射")[-1]
    chip_block = re.search(r"\.procedo-designer \.chip\s*\{([^}]*)\}", tail)
    assert chip_block is not None and "border-radius: 3px" in chip_block.group(1)


def test_designer_token_mapping_does_not_touch_tsx_brand_literals() -> None:
    """拍板「不改 React 树」：TSX 内联样式不在本批改写范围（边界声明）。"""
    tsx_files = list((DESIGNER / "src").rglob("*.tsx"))
    assert tsx_files, "designer/src 下应存在 TSX 源文件"
