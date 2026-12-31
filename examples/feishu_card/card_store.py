# procedo-reference: feishu_card@0.4.0
"""发卡去重与发卡时间存储（按 (task_id, recipient) 持久化，进程重启不丢，不改内核迁移）。"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DeliveryStore:
    """轻量发卡台账。

    ``db_path`` 非空时使用独立 SQLite 文件持久化（适配器自带，不动引擎 schema）；
    为 ``None`` 时使用进程内字典（单测/临时实例）。外部调用前由适配器串行化泵入。
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = str(db_path) if db_path else None
        self._lock = threading.Lock()
        self._mem: dict[tuple[str, str], tuple[str, float]] = {}
        if self._db_path:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS card_deliveries (
                        task_id TEXT NOT NULL,
                        recipient TEXT NOT NULL,
                        msg_id TEXT NOT NULL,
                        sent_at REAL NOT NULL,
                        PRIMARY KEY (task_id, recipient)
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS ix_card_deliveries_msg ON card_deliveries (msg_id)"
                )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path or ":memory:", timeout=10.0)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def is_sent(self, task_id: str, recipient: str) -> bool:
        if self._db_path:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT 1 FROM card_deliveries WHERE task_id=? AND recipient=?",
                    (task_id, recipient),
                ).fetchone()
            return row is not None
        with self._lock:
            return (task_id, recipient) in self._mem

    def record_sent(self, task_id: str, recipient: str, msg_id: str, sent_at: float) -> None:
        if self._db_path:
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO card_deliveries "
                    "(task_id, recipient, msg_id, sent_at) VALUES (?, ?, ?, ?)",
                    (task_id, recipient, msg_id, sent_at),
                )
            return
        with self._lock:
            self._mem[(task_id, recipient)] = (msg_id, sent_at)

    def sent_at_of_message(self, msg_id: str) -> float | None:
        if self._db_path:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT sent_at FROM card_deliveries WHERE msg_id=? LIMIT 1",
                    (msg_id,),
                ).fetchone()
            return float(row[0]) if row is not None else None
        with self._lock:
            for mid, sent_at in self._mem.values():
                if mid == msg_id:
                    return sent_at
        return None
