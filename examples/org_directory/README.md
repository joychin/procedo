# 组织目录参考示例（org_directory）

本目录是**可参考、可拷改的宿主侧实现**，不在 wheel 内（随源码包 sdist 分发），演示如何只用 `procedo.api` 公开面实现一套带部门树、角色、委托和写审计的持久化目录。宿主有自己的组织架构、角色与管理层级时，可以照搬它的接缝改表结构和查询逻辑，而不必从零实现所有查询方法。

## 两种接法

1. **与引擎共用会话工厂（推荐，同事务）**

   ```python
   from examples.org_directory import DirectoryStore
   from procedo.api import ProcessEngine

   engine = ProcessEngine(...)
   store = DirectoryStore(engine.session_factory)  # 自动建 6 张目录表
   engine.config.org = store
   ```

   目录写会加入引擎当前命令事务（经公开面 `active_session_for` + `savepoint`），目录读在命令进行中复用当前命令会话（内存库 StaticPool 下不会另开会话把外层 flush 冲掉）。

2. **独立目录库（示例自带简化装配 `open_directory`）**

   ```python
   from examples.org_directory import open_directory

   store = open_directory("sqlite:///org.db")  # 或裸文件路径
   ```

   `open_directory` 只面向示例与本地单机：开 `foreign_keys`/`WAL`、自动建目录表，不带内核持久化的连接存活与锁超时守卫。

## 拷进自己的项目改

- 包内模块全部用**相对 import** 互相引用，内核依赖只 import `procedo.api`（及官方词汇包 `procedo import contrib`），整个 `org_directory/` 文件夹拷进宿主包即可运行。
- 引擎找人只依赖 `EngineConfig.org` 端口（`CoreOrgDirectory` 四方法），本示例的 `DirectoryStore` 是现成的 `RichOrgDirectory` 实现，替换为你自己的表结构时保持四方法语义即可。

## 跑本示例测试

```bash
uv run pytest examples/org_directory/tests
```
