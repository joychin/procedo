"""业务单据表（H＝host-owned）：单据与 instance_id 一对一，改这里接你的真实业务库。"""

from __future__ import annotations

import threading
from typing import Any

_LOCK = threading.Lock()
_CLAIMS: dict[str, dict[str, Any]] = {}
_SEQ = {"n": 0}


def create_claim_record(instance_id: str, applicant: str, amount: float, reason: str) -> dict[str, Any]:
    with _LOCK:
        _SEQ["n"] += 1
        claim_no = f"BX-{_SEQ['n']:04d}"
        row = {
            "claim_no": claim_no,
            "instance_id": instance_id,
            "applicant": applicant,
            "amount": amount,
            "reason": reason,
        }
        _CLAIMS[claim_no] = row
        return row


def get_by_instance(instance_id: str) -> dict[str, Any] | None:
    with _LOCK:
        return next((r for r in _CLAIMS.values() if r["instance_id"] == instance_id), None)
