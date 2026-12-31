"""assembly（contrib 装配，wheel 内）的四级优先与 PROCEDO_SETUP 四钩子测试。

设计器挂载与 REST create_engine 的端到端断言分别在外移后的示例测试目录。
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ORG_HOOK_MODULE = """
from examples.org_directory import open_directory


def org(db_file):
    store = open_directory(db_file)
    store.create_user("u_db_hook")
    return store
"""


def test_setup_priority_over_env_vocabulary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """词汇四级优先：setup.vocabulary > PROCEDO_VOCABULARY。"""
    module = tmp_path / "host_setup_c.py"
    module_name = "host_setup_c"
    module.write_text(
        "from procedo.api import ExpressionFunction, FunctionSignature\n"
        "from procedo.contrib._registry import FixedFunctions\n"
        "\n"
        "def vocabulary(org=None):\n"
        "    return FixedFunctions({'from_setup': ExpressionFunction(\n"
        "        FunctionSignature(params=(), returns='number', label='setup'),\n"
        "        lambda: 1,\n"
        "    )})\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PROCEDO_SETUP", module_name)
    monkeypatch.setenv("PROCEDO_VOCABULARY", "no_such_module:build")

    from procedo.contrib.assembly import assemble_engine

    engine, source = assemble_engine(":memory:")
    assert "from_setup" in engine.config.expression_functions.functions()
    assert module_name in source


def test_setup_org_hook_builds_db_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """setup.org(db_file) 把 DB 版目录带进独立进程装配（词汇在 org 之后解析）。

    修前只有 nodes/vocabulary/handlers 三钩子：数据库目录只能同进程 Python
    装配；独立进程（REST/MCP/designer）只有 YAML 一条路。
    """
    (tmp_path / "host_setup_org_a.py").write_text(_ORG_HOOK_MODULE, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PROCEDO_SETUP", "host_setup_org_a")
    monkeypatch.delenv("PROCEDO_ORG", raising=False)

    from examples.org_directory import DirectoryStore
    from procedo.contrib.assembly import assemble_engine

    db_path = str(tmp_path / "app.db")
    engine, _source = assemble_engine(db_path)
    assert isinstance(engine.config.org, DirectoryStore)
    assert engine.config.org.is_member("u_db_hook", "role:finance") is False
    # org 在词汇解析前生效：默认词汇按目录装配（manager_of 等四词汇可达）
    assert engine.config.expression_functions is not None
    assert {"manager_of", "users_with_role"} <= set(engine.config.expression_functions.functions())
    engine.close()


def test_env_yaml_org_wins_over_setup_org(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """优先级：FLWORK_ORG（部署配置）> setup.org（代码默认）——yaml 存在时不调钩子。"""
    (tmp_path / "host_setup_org_b.py").write_text(
        _ORG_HOOK_MODULE.replace(
            'store.create_user("u_db_hook")', "raise AssertionError('钩子不该被调用')"
        ),
        encoding="utf-8",
    )
    org_yaml = tmp_path / "org.yaml"
    org_yaml.write_text("users: {u_yaml: {}}\nadmins: [u_yaml]\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PROCEDO_SETUP", "host_setup_org_b")
    monkeypatch.setenv("PROCEDO_ORG", str(org_yaml))

    from procedo.contrib.assembly import assemble_engine

    engine, _source = assemble_engine(":memory:")
    assert engine.config.org.admins == ["u_yaml"]
    engine.close()


def test_explicit_org_wins_over_env_and_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """优先级最高：assemble_engine(org=...) 显式参数（嵌入形态直接传对象）。"""
    from procedo.api import StaticOrgDirectory
    from procedo.contrib.assembly import assemble_engine

    monkeypatch.delenv("FLWORK_ORG", raising=False)
    monkeypatch.delenv("PROCEDO_SETUP", raising=False)
    explicit = StaticOrgDirectory.from_dict({"users": {"u_explicit": {}}, "admins": ["u_explicit"]})
    engine, _source = assemble_engine(":memory:", org=explicit)
    assert engine.config.org is explicit
    engine.close()
