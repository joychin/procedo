"""变异清单的静态守卫（方法论第四步的配套）。

探针本身按需跑（`.venv/bin/python scripts/mutation_probe.py run ...`），不进提交门禁；
这里只做秒级的静态检查——代码改动导致某条变异的旧串找不到、或出现多次时，这个测试会红，
提醒把变异清单一起更新（否则探针会在没人注意的时候失效）。

清单在 `scripts/mutation_probe.py`，共 52 条，每条对应《引擎测试方法论》里的一条业务规则。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "scripts" / "mutation_probe.py"


def _load():
    spec = importlib.util.spec_from_file_location("mutation_probe", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mutation_catalogue_is_verifiable() -> None:
    """每条变异的旧串必须在对应文件里恰好出现一次；不一致就把问题逐条列出来。"""
    problems = _load().verify()
    assert problems == [], "变异清单与代码不一致：\n" + "\n".join(problems)


def test_mutation_catalogue_is_well_formed() -> None:
    """每条变异都要有规则描述、替换必须真的改动代码、只改内核文件；编号不能重复。"""
    mutants = _load().MUTANTS
    assert len(mutants) == 52
    for mid, (rule, rel, old, new) in mutants.items():
        assert rule.strip(), f"{mid} 缺规则描述"
        assert old != new, f"{mid} 替换与原串相同"
        assert rel.startswith("procedo/"), f"{mid} 只应改内核文件：{rel}"
