"""批 5 engine 8 子包布局守卫：顶层不再平铺业务模块，8 个按层子包全部就位。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SUBPACKAGES = {
    "pipeline",
    "flow",
    "services",
    "records",
    "commands",
    "subprocess",
    "withdraw",
    "simulation",
}


def test_engine_top_level_only_has_init_and_eight_subpackages() -> None:
    eng = ROOT / "procedo" / "engine"
    top_py = {p.name for p in eng.glob("*.py")}
    assert top_py == {"__init__.py"}, top_py
    subs = {
        p.name
        for p in eng.iterdir()
        if p.is_dir() and (p / "__init__.py").exists() and p.name != "__pycache__"
    }
    assert subs == EXPECTED_SUBPACKAGES, subs
