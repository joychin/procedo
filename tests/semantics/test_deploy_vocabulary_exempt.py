"""L4 目录实体检查豁免展开型词汇参数（全仓 review 2026-12-28 K3）。

`users_with_role('eng_lead')` / `users_in_org('d_eng')` 的字符串字面量是角色名/
部门码，不是人。修前 L4 把它们交 `subject_exists`/`user_exists` 判定，strict
部署校验下升 ERROR，推荐写法反而发不出去。
"""

from __future__ import annotations

from procedo import contrib
from procedo.api import EngineConfig, FlowBuilder, MultiInstance, ProcessEngine
from procedo.participants.org_directory import OrgDirectory

ORG = OrgDirectory.from_dict(
    {
        "users": {"u_lead": {"roles": ["eng_lead"], "department": "d_eng"}},
        "departments": {"d_eng": {"head": "u_lead"}},
    }
)


def _engine() -> ProcessEngine:
    return ProcessEngine(
        EngineConfig(
            org=ORG,
            expression_functions=contrib.cel_vocabulary(ORG),
            strict_deploy_validation=True,
        )
    )


def _flow(code: str, expression: str):
    return (
        FlowBuilder(code)
        .start()
        .user_task(
            "review",
            assignees=[expression],
            multi_instance=MultiInstance(mode="parallel"),
        )
        .end()
        .connect("start", "review")
        .connect("review", "end")
        .build()
    )


def test_strict_deploy_allows_role_expansion_vocabulary() -> None:
    engine = _engine()
    engine.repository.deploy(_flow("l4_role", "users_with_role('eng_lead')"))
    engine.close()


def test_strict_deploy_allows_department_expansion_vocabulary() -> None:
    engine = _engine()
    engine.repository.deploy(_flow("l4_org", "users_in_org('d_eng')"))
    engine.close()
