"""REST 示例（examples.rest）独立装配 create_engine 的 PROCEDO_SETUP 测试。"""

from __future__ import annotations

from pathlib import Path

import pytest


def test_procedo_setup_rest_engine_shares_the_same_assembly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REST 独立进程同走 assembly：同一个 setup 在 /v2 面同样生效（缺口四收口）。"""
    module = tmp_path / "host_setup_b.py"
    module_name = "host_setup_b"
    module.write_text(
        "from procedo.api import ExpressionFunction, FunctionSignature\n"
        "from procedo.contrib._registry import FixedFunctions\n"
        "\n"
        "def vocabulary(org=None):\n"
        "    return FixedFunctions({'setup_fn': ExpressionFunction(\n"
        "        FunctionSignature(params=('one_user',), returns='one_user', label='setup 上级'),\n"
        "        lambda user: 'u_setup_boss',\n"
        "    )})\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PROCEDO_SETUP", module_name)

    from examples.rest.app import create_engine

    engine = create_engine(":memory:")
    assert "setup_fn" in engine.config.expression_functions.functions()
