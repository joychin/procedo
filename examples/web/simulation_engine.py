"""独立模拟会话引擎装配（designer 框架化拍板 2：模拟与发布的副作用分库）。

设计器 API 挂在宿主生产引擎上时，**模拟不能默认共用生产库会话**——模拟的
``simulated=True`` 实例行/任务行是真实数据库行（默认业务查询会排除它们，
但行本身落库）。本模块给出辅助构造：新建一个引擎实例，独立会话库，
**共享**宿主的节点注册表、表达式词汇端口、组织目录与撤回重建策略，
并把宿主 handler 名录以桩实现带过来（模拟中 service_task 恒桩，
名录一致即保证设计器预演与部署期校验看到同一个世界）。

用法（宿主装配侧）::

    sim_engine = create_simulation_engine(engine, db_file=":memory:")
    # simulate / scenarios 路由走 sim_engine；validate / publish 仍走主 engine

副作用声明：``create_simulation_engine`` 只建库建表，不写任何业务行；
库文件位置由 ``db_file`` 决定（内存或宿主指定的专用临时文件，绝不写仓库根）。
"""

from __future__ import annotations

from pathlib import Path

from procedo.api import EngineConfig, ProcessEngine

__all__ = ["create_simulation_engine"]


def create_simulation_engine(
    engine: ProcessEngine,
    *,
    db_file: str | Path = ":memory:",
) -> ProcessEngine:
    """构造与宿主引擎共享能力、独立会话库的模拟引擎。

    共享（同一对象引用，配置漂移即同源可见）：
    - ``node_registry``：自定义节点 kind 与内置行为一致；
    - ``expression_functions``：宿主词汇端口（含 cel_vocabulary 组合端口）；
    - ``org``：组织目录对象（``manager_of`` 等取人公式解析一致）；
    - ``withdraw_strategies``：撤回重建策略注册表。

    独立：``db_file``（缺省内存 SQLite）；handler 名录逐名注册 no-op 桩
    （模拟运行桩化 service_task，名录仅供校验/面板展示对齐宿主）。
    """
    src = engine.config
    sim = ProcessEngine(
        EngineConfig(
            db_file=db_file,
            node_registry=src.node_registry,
            history_level=src.history_level,
            max_node_loops=src.max_node_loops,
            max_participants=src.max_participants,
            now=src.now,
            org=src.org,
            expression_functions=src.expression_functions,
            withdraw_strategies=src.withdraw_strategies,
        )
    )
    for name in engine.handlers.names():
        sim.register_handler(name, lambda **_kw: None)
    return sim
