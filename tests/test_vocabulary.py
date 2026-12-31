"""表达式函数词汇加载（contrib.vocabulary，wheel 内模块）测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from procedo.contrib.vocabulary import load_vocabulary


def test_vocabulary_env_module_spec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量形态：模块:工厂。用临时模块验证真能导入并调用。"""
    module = tmp_path / "host_vocab.py"
    module.write_text(
        "from procedo.api import ExpressionFunction, FunctionSignature\n"
        "from procedo.contrib._registry import FixedFunctions\n"
        "\n"
        "def build():\n"
        "    return FixedFunctions({'manager_of': ExpressionFunction(\n"
        "        FunctionSignature(params=('one_user',), returns='one_user', label='上级'),\n"
        "        lambda user: 'u_env_boss',\n"
        "    )})\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PROCEDO_VOCABULARY", "host_vocab:build")
    port, source = load_vocabulary()
    assert port is not None
    assert source == "PROCEDO_VOCABULARY=host_vocab:build"
    assert sorted(port.functions()) == ["manager_of"]


def test_vocabulary_env_bad_spec_is_loud(monkeypatch: pytest.MonkeyPatch) -> None:
    from procedo.api import ProcedoError

    monkeypatch.setenv("PROCEDO_VOCABULARY", "只写模块名没有工厂")
    with pytest.raises(ProcedoError, match="模块路径:工厂函数名"):
        load_vocabulary()


def test_vocabulary_rejects_non_port(monkeypatch: pytest.MonkeyPatch) -> None:
    from procedo.api import ProcedoError

    with pytest.raises(ProcedoError, match="ExpressionFunctions"):
        load_vocabulary(explicit=object())  # type: ignore[arg-type]
