# 数据库组织目录参考示例（examples/org_directory）

这是一个可以直接拷走改的**数据库版组织通讯录**：自带部门树、用户、角色与角色授权、人员委托（代理审批）、写操作审计，共 **6 张 `org_*` 表**，完整实现了引擎的丰富目录协议 `RichOrgDirectory` / `OrgDirectoryLike`。

它随源码包（sdist）分发，**不在 pip 安装的 `procedo` wheel 包里**。如果你的系统已经有自己的用户/部门/角色库，推荐参照它的写法写一个适配类挂到 `EngineConfig.org`，而不是把员工数据同步进这 6 张表。

## 1. 两种打开方式

### 方式一：和引擎共用数据库连接、并开启组织公式词汇（完整推荐写法，已实测）

**注意一个非常容易踩的坑**：只写一句 `engine.config.org = store` 就想让流程里 `manager_of` 能用是不行的——实测只改 `config.org` 时，内核查人/委托会读它，但**公式里并没有 `manager_of` 函数**，会报 `undeclared reference to 'manager_of'`（未声明的函数）。必须同时提供 `expression_functions=cel_vocabulary(store)`（写在构造时的 `EngineConfig` 里最清楚；在构造后把 `config.org` 和 `config.expression_functions` 两行一起赋值也已实测生效）。

正确做法是**先建好数据库会话工厂和 `store`，再一次性把它们传进 `EngineConfig`**：

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from procedo.api import EngineConfig, ProcessEngine
from procedo.contrib import cel_vocabulary  # 在 procedo.contrib，不在 procedo.api
from examples.org_directory import DirectoryStore

url = "sqlite:///./app.db"  # 用文件库路径，两边指向同一个库文件
sa_engine = create_engine(url)
store = DirectoryStore(sessionmaker(bind=sa_engine))  # 构造时自动建齐 6 张 org_* 表

engine = ProcessEngine(
    EngineConfig(
        db_url=url,
        org=store,  # 引擎内核取人、委托、兜底管理员用它
        expression_functions=cel_vocabulary(store),  # CEL 公式里的 manager_of 等函数靠它注册
    )
)
```

上面这段写法已实测：给部门 `d1` 配好负责人 `m1` 后，节点写 `assignee: "manager_of(initiator)"`、发起人传 `u1`（属于 `d1`），发起的审批任务准确落到 `m1` 名下。`cel_vocabulary(store)` 返回的是 `ExpressionFunctions` 的实现类，可直接传给 `EngineConfig.expression_functions`。

（如果只想在引擎外面临时验证某个组织函数本身返回什么，也可以直接调 `cel_vocabulary(store).functions()["manager_of"].fn`，不需要先跑流程。）

- 事务与时钟说明：目录读取在引擎命令内复用当前会话；宿主在代码外面直接调 `store.create_user(...)` 等写方法时用真实墙钟时间并独立提交。引擎内部走委托判断用的是 `EngineConfig.now` 时钟（注入测试假时钟时要注意这点差异，见 `docs/integration.md` 墙钟清单）。

### 方式二：独立目录库（示例自带的简化装配 `open_directory`）

```python
from examples.org_directory import open_directory

store = open_directory("sqlite:///org.db")  # 也可以直接传裸文件路径如 "org.db"
```

`open_directory` 会打开外键约束、启用 SQLite WAL 并自动建表，适合本地单机示例和测试。它**不带**内核持久化层的锁超时与连接保活加固，生产环境更推荐方式一。

## 2. 接口速查：`DirectoryStore` 的方法与签名

### 内核最低要求（`CoreOrgDirectory`，4 个成员）

引擎找人只强制要求下面 4 个成员，少实现哪个，用到对应功能时就会报错：

| 成员 | 类型与签名 | 含义 |
|---|---|---|
| `is_member` | 方法 `(user: str, group: str) -> bool` | 某人是否属于某个候选组（如角色编码 `finance` 或组名），认领和候选任务查询靠它判断 |
| `snapshot` | 方法 `(subject: str) -> dict` | 办理人身份快照（本实现返回 `{"department": "<部门编码>"}`；用户没设部门时返回 `{}`） |
| `delegation_of` | 方法 `(user_id: str, when: datetime \| None = None) -> str \| None` | 某人在指定时间是否把审批委托给了别人（有代理人返回代理人 id，否则 `None`） |
| `admins` | **只读属性**（不是方法，取值 `store.admins`）`-> list[str]` | 兜底管理员名单。本实现返回**拥有角色编码 `"admin"` 的所有用户**（`users_with_role("admin")`）；注意和静态 YAML 目录区分——YAML 目录的名单直接读顶层 `admins: [...]` 列表 |

### 丰富查询与写维护方法（`RichOrgDirectory` 额外 8 个查询方法 + 维护接口）

内核或官方取人词汇在需要时还会用到下面 8 个查询方法（`Core 4 成员 + 这 8 个方法 = 12 个协议成员`）：

- `user_exists(user_id) -> bool`：用户是否存在；
- `users_in_department(department, *, recursive=False) -> list[str]`：部门成员列表（`recursive=True` 含下级部门）；
- `manager_of(user_id) -> str | None`：直属上级用户 id；
- `department_of(user_id) -> str | None`、`department_head(department) -> str | None`、`parent_department(department) -> str | None`：部门归属、部门负责人、上级部门；
- `users_with_role(role, *, within=None) -> list[str]`：拥有某角色的用户（可限定在部门范围内）；
- `subjects_in(group) -> list[str]`：把一个候选组展开成用户 id 列表。

写维护方法（都带 `acted_by` 参数记操作审计）：

```python
store.create_org_unit(
    "d_fin", name="财务部", parent_code=None, manager_user_id="u_boss", acted_by="admin"
)
store.create_user(
    "u_alice", name="张三", org_unit_code="d_fin", acted_by="admin"
)  # 参数名是 name / org_unit_code
store.create_role("finance", name="财务审批", acted_by="admin")  # 首参名是 code
store.create_role("admin", name="兜底管理员", acted_by="admin")
store.assign_role("u_alice", "finance", acted_by="admin")  # 给 alice 挂 finance 角色
store.assign_role("u_boss", "admin", acted_by="admin")  # 这样 store.admins 才会包含 u_boss
store.set_org_unit_manager("d_fin", manager_user_id="u_boss", acted_by="admin")  # 指定部门负责人
```

完整精确签名：

- `create_user(user_id, *, name="", org_unit_code=None, status="active", acted_by="system") -> UserInfo`
- `create_org_unit(code, *, name="", parent_code=None, manager_user_id=None, acted_by="system") -> OrgUnitInfo`
- `set_org_unit_manager(code, *, manager_user_id, acted_by="system") -> None`（参数名是 `code`，第二个参数强制关键字传参）
- `create_role(code, *, name="", default_scope_org_unit=None, acted_by="system") -> None`
- `assign_role(user_id, role_code, *, org_unit_code=None, acted_by="system") -> None`

委托相关三个方法签名：

- `create_delegation(delegate_from, delegate_to, *, since=None, until=None, reason="", acted_by="system") -> DelegationInfo`：新建一条从 `delegate_from` 到 `delegate_to` 的委托（不能自己委托给自己；`since`/`until` 限定生效窗口，都不传视为不限）；
- `revoke_delegation(delegate_from, delegate_to, *, acted_by="system") -> int`：撤销该方向最新一条未撤销的委托（标记撤销时间并留痕，返回撤销条数）；
- `delegations_of(user_id) -> list[DelegationInfo]`：查某人名下的全部委托记录（含已撤销的，按时间倒序，供管理页面展示）。

### 独立进程（REST / MCP / 设计器）怎么接数据库目录

独立服务的环境变量 `PROCEDO_ORG` 接的是**静态 YAML 目录**（`assembly.py` 里构建的是 YAML 目录实现，不是数据库 `DirectoryStore`）。如果你的独立服务想用这个数据库目录，写一个 `PROCEDO_SETUP` 模块，在 `org()` 钩子里返回 `store`，在 `vocabulary(org)` 钩子里返回 `cel_vocabulary(org)`，启动时用 `PROCEDO_SETUP=你的模块` 加载即可（两个钩子分开写也能保证引擎 `org` 和公式函数指向同一个目录实例——若 `store` 需要在 `org()` 里构造一次再被 `vocabulary(org)` 复用，直接利用 `vocabulary(org)` 收到的 `org` 参数最稳妥）：

```python
# my_org_setup.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from examples.org_directory import DirectoryStore


def org():
    return DirectoryStore(sessionmaker(bind=create_engine("sqlite:////var/app/org.db")))


def vocabulary(org):
    from procedo.contrib import cel_vocabulary

    return cel_vocabulary(org)
```

## 3. 拷进自己的项目改

- 本目录内模块之间全部用**相对 import** 互相引用，对引擎的依赖只 import `procedo.api`（及官方词汇包 `procedo.contrib`）。把整个 `org_directory/` 文件夹拷进你自己的 Python 包里就能直接跑，建议同步修改顶层包名引用。
- 6 张表名：`org_unit`、`org_user`、`org_role`、`org_role_assignment`、`org_delegation`、`org_directory_audit`。它们用独立的 SQLAlchemy `Base` 建表，**不会进** `procedo` 内核的 `Base.metadata` 和 Alembic 迁移链（内核只建 15 张 `wf_*` 表）——升级引擎不需要迁移这 6 张表，表结构改由你维护。
- 静态 YAML 目录（`examples/org.yaml`）适合流程简单、人数固定的场景；用户/部门变动频繁、有现成 HR/权限系统时，用数据库目录或你自己的适配类。

## 4. 跑本示例测试

```bash
.venv/bin/pytest examples/org_directory/tests      # 或 uv run pytest examples/org_directory/tests
```
