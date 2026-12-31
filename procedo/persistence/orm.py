"""SQLAlchemy ORM 唯一再出口（``from procedo.persistence.orm import XxxRow`` 不变）。

表定义按域分片在 ``procedo/persistence/tables/``（``base.py`` 持有共享 ``Base``）。
所有 15 张运行时表在此显式再导出，保证 ``Base.metadata`` 在导入 ``orm`` 时完整注册。
``variable_index.py`` 的索引同步逻辑留原位，本模块不放业务函数。
"""

from __future__ import annotations

from procedo.persistence.tables.base import Base as Base
from procedo.persistence.tables.definitions import (
    ProcessDefinitionRow as ProcessDefinitionRow,
)
from procedo.persistence.tables.events import (
    EventOutboxRow as EventOutboxRow,
)
from procedo.persistence.tables.incidents import (
    IncidentRow as IncidentRow,
)
from procedo.persistence.tables.instances import (
    ProcessInstanceRow as ProcessInstanceRow,
)
from procedo.persistence.tables.jobs import (
    JobRow as JobRow,
)
from procedo.persistence.tables.messages import (
    MessageBufferRow as MessageBufferRow,
)
from procedo.persistence.tables.messages import (
    MessageSubscriptionRow as MessageSubscriptionRow,
)
from procedo.persistence.tables.routing import (
    RouteDecisionRow as RouteDecisionRow,
)
from procedo.persistence.tables.tasks import (
    CcItemRow as CcItemRow,
)
from procedo.persistence.tables.tasks import (
    IdentityLinkRow as IdentityLinkRow,
)
from procedo.persistence.tables.tasks import (
    TaskHistoryRow as TaskHistoryRow,
)
from procedo.persistence.tables.tasks import (
    TaskRow as TaskRow,
)
from procedo.persistence.tables.tokens import (
    TokenRow as TokenRow,
)
from procedo.persistence.tables.variables import (
    VariableHistoryRow as VariableHistoryRow,
)
from procedo.persistence.tables.variables import (
    VariableIndexRow as VariableIndexRow,
)

__all__ = [
    "Base",
    "CcItemRow",
    "EventOutboxRow",
    "IdentityLinkRow",
    "IncidentRow",
    "JobRow",
    "MessageBufferRow",
    "MessageSubscriptionRow",
    "ProcessDefinitionRow",
    "ProcessInstanceRow",
    "RouteDecisionRow",
    "TaskHistoryRow",
    "TaskRow",
    "TokenRow",
    "VariableHistoryRow",
    "VariableIndexRow",
]
