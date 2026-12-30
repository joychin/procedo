"""插件兼容声明守卫（收尾批 5，openface-plugin-design §4）。

每个官方插件位（rest/mcp/web/hostkit + 两个词汇包）以 ``REQUIRES_PROCEDO_API``
声明依赖的门面契约版本，本测试断言 ≤ ``procedo.api.API_VERSION``——
门面升 major（删/改名符号）时红灯的插件须逐一升级声明并验证。
"""

from __future__ import annotations

import procedo.api
from procedo import contrib
from procedo.contrib import conformance, hostkit, rest, scaffold, web
from procedo.contrib import mcp as mcp_plugin
from procedo.contrib import numeric as numeric_plugin
from tests.version_tuple import version_tuple


def test_all_plugin_slots_declare_compatible_api_version() -> None:
    slots = {
        "contrib.rest": rest.REQUIRES_PROCEDO_API,
        "contrib.mcp": mcp_plugin.REQUIRES_PROCEDO_API,
        "contrib.web": web.REQUIRES_PROCEDO_API,
        "contrib.hostkit": hostkit.REQUIRES_PROCEDO_API,
        "contrib.conformance": conformance.REQUIRES_PROCEDO_API,
        "contrib.scaffold": scaffold.REQUIRES_PROCEDO_API,
        "contrib（词汇包 cel_vocabulary）": contrib.REQUIRES_PROCEDO_API,
        "contrib.numeric_vocabulary": numeric_plugin.REQUIRES_PROCEDO_API,
    }

    for name, required in slots.items():
        assert version_tuple(required) <= version_tuple(procedo.api.API_VERSION), (
            f"{name} 声明 REQUIRES_PROCEDO_API={required} > "
            f"API_VERSION={procedo.api.API_VERSION}——门面升 major 后须同步升级声明"
        )
