# procedo-reference: org_directory@0.6.0
"""可参考组织目录示例（不在 wheel 内）：部门树/角色/委托/审计 + OrgDirectory 查询面。

两种接法：
- 与引擎同库同事务：``DirectoryStore(engine.session_factory)``（随引擎一起建目录表）；
- 独立目录库：``open_directory("sqlite:///org.db")``（示例自带 ``open_directory`` 装配）。

复制本目录进宿主项目即可改表结构与角色规则；引擎只经 ``procedo.api`` 消费目录端口。
"""

from .db import open_directory
from .delegation import DelegationInfo
from .orm import (
    DelegationRow,
    DirectoryAuditRow,
    OrgUnitRow,
    OrgUserRow,
    RoleAssignmentRow,
    RoleRow,
)
from .store import DirectoryError, DirectoryStore, OrgUnitInfo, UserInfo

__all__ = [
    "DelegationInfo",
    "DelegationRow",
    "DirectoryAuditRow",
    "DirectoryError",
    "DirectoryStore",
    "OrgUnitInfo",
    "OrgUnitRow",
    "OrgUserRow",
    "RoleAssignmentRow",
    "RoleRow",
    "UserInfo",
    "open_directory",
]
