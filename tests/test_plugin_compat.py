"""插件兼容声明守卫（收尾批 5，openface-plugin-design §4）。

每个 wheel 插件位（mcp 契约/hostkit/conformance/scaffold + 词汇包）以 ``REQUIRES_PROCEDO_API``
声明依赖的门面契约版本。口径（2027-01-01 review P2 定稿，见 ``tests/version_tuple.py``）：
**主版本必须与 ``procedo.api.API_VERSION`` 相同**、次版本不得更高——门面升 major（删/改名符号）
时全部插件红灯，须逐一升级声明并验证；只按 ``<=`` 比较会让旧 major 的声明永远绿
（批 0 把门面升到 3.0 时八处 ``"2.0"`` 声明就这么静默过了）。
"""

from __future__ import annotations

import pytest

import procedo.api
from procedo import contrib
from procedo.contrib import conformance, hostkit, scaffold
from procedo.contrib import mcp as mcp_plugin
from procedo.contrib import numeric as numeric_plugin
from tests.version_tuple import api_version_satisfies

# 新增插件位必须登记到这里（surrounding-delivery-design §3.4）；
# examples 侧的 rest / web 传输面各有自己的守卫（test_rest_api_surface / test_web_api_surface）。
SLOTS = {
    "contrib.mcp": mcp_plugin.REQUIRES_PROCEDO_API,
    "contrib.hostkit": hostkit.REQUIRES_PROCEDO_API,
    "contrib.conformance": conformance.REQUIRES_PROCEDO_API,
    "contrib.scaffold": scaffold.REQUIRES_PROCEDO_API,
    "contrib（词汇包 cel_vocabulary）": contrib.REQUIRES_PROCEDO_API,
    "contrib.numeric_vocabulary": numeric_plugin.REQUIRES_PROCEDO_API,
}


@pytest.mark.parametrize("name", sorted(SLOTS))
def test_plugin_slot_declares_current_api_major(name: str) -> None:
    required = SLOTS[name]
    assert api_version_satisfies(required, procedo.api.API_VERSION), (
        f"{name} 声明 REQUIRES_PROCEDO_API={required} 与 API_VERSION={procedo.api.API_VERSION} "
        "不兼容——门面升 major 后须逐一升级声明并验证；升 minor 后声明不得高于门面"
    )


@pytest.mark.parametrize(
    ("required", "actual", "ok"),
    [
        ("3.0", "3.0", True),
        ("3.0", "3.2", True),  # 同 major：声明不高于门面即可
        ("2.0", "3.0", False),  # 门面升 major：旧声明＝未验证，必须升级（修前 <= 会放过）
        ("3.3", "3.0", False),  # 声明比门面新
        ("", "3.0", False),
    ],
)
def test_api_version_satisfies_pins_major(required: str, actual: str, ok: bool) -> None:
    assert api_version_satisfies(required, actual) is ok
