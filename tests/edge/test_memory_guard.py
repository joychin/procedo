"""内存库连接守卫（第三十二轮重做：显式租约）。

修前用 RLock + checkin/reset 双事件释放：一次借出触发两次放锁，计数提前
归零——同线程嵌套会话还在用连接时另一线程就能进来（串行化失效，事务再次
交错）；且 RLock 在属主线程死亡后不会自动释放（跳过归还事件的异常路径
挂死他人）。现按 record.info 里的租约栈逐层借还，重复归还空操作，记录被
GC 时租约 __del__ 兜底。
"""

from __future__ import annotations

import gc
import threading

from flowork.api import EngineConfig, FlowBuilder, ProcessEngine
from flowork.persistence.db import _ConnectionGuard


def test_nested_leases_hold_until_all_released() -> None:
    guard = _ConnectionGuard()
    outer = guard.acquire()
    inner = guard.acquire()  # 同线程嵌套借出
    inner.release()

    entered = threading.Event()

    def other() -> None:
        lease = guard.acquire()
        entered.set()
        lease.release()

    thread = threading.Thread(target=other, daemon=True)
    thread.start()
    assert not entered.wait(0.15)  # 外层租约仍持有：另一线程必须排队
    outer.release()
    assert entered.wait(2.0)
    thread.join(2.0)


def test_release_is_idempotent() -> None:
    guard = _ConnectionGuard()
    lease = guard.acquire()
    lease.release()
    lease.release()  # 重复归还：空操作（修前 RLock 计数会被多减）

    got: list[object] = []
    thread = threading.Thread(target=lambda: got.append(guard.acquire()), daemon=True)
    thread.start()
    thread.join(2.0)
    assert got and not thread.is_alive()


def test_dropped_lease_releases_on_gc() -> None:
    """跳过 checkin 的分离/异常路径：租约随记录回收兜底解锁。"""
    guard = _ConnectionGuard()
    lease = guard.acquire()
    del lease
    gc.collect()

    got: list[object] = []
    thread = threading.Thread(target=lambda: got.append(guard.acquire()), daemon=True)
    thread.start()
    thread.join(2.0)
    assert got and not thread.is_alive()


def test_memory_engine_serializes_threads_across_nested_sessions() -> None:
    """引擎级：一个线程用嵌套会话占着连接时，另一个线程不得进入。

    修前的双事件释放会在嵌套关闭时把锁提前放掉（外层会话还在用连接），
    另一线程随即并发进入——本断言在修前必红。
    """
    engine = ProcessEngine(EngineConfig())
    engine.repository.deploy(
        FlowBuilder("guard_flow")
        .start()
        .user_task("a", assignee="'u_a'")
        .end()
        .connect("start", "a")
        .connect("a", "end")
        .build()
    )
    holder_inside = threading.Event()
    release_holder = threading.Event()

    def holder() -> None:
        with engine.session_factory() as outer:
            outer.connection().exec_driver_sql("SELECT 1")
            with engine.session_factory() as inner:
                inner.connection().exec_driver_sql("SELECT 1")
                holder_inside.set()
                release_holder.wait(5)

    holder_thread = threading.Thread(target=holder, daemon=True)
    holder_thread.start()
    assert holder_inside.wait(5.0)

    entered = threading.Event()

    def other() -> None:
        with engine.session_factory() as session:
            session.connection().exec_driver_sql("SELECT 1")
        entered.set()

    other_thread = threading.Thread(target=other, daemon=True)
    other_thread.start()
    assert not entered.wait(0.2)  # 嵌套会话仍占连接：另一线程排队
    release_holder.set()
    holder_thread.join(5.0)
    other_thread.join(5.0)
    assert entered.is_set()
    engine.close()
