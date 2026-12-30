"""conformance 执行器与报告模型（三态 pass / fail / skip(waived|unavailable)）。"""

from __future__ import annotations

import contextlib
import re
import time
from dataclasses import dataclass, field
from typing import Any

from procedo.contrib.conformance.cases_action import ACTION_CASES
from procedo.contrib.conformance.cases_audit import AUDIT_CASES
from procedo.contrib.conformance.cases_base import (
    CaseContext,
    CaseFail,
    CaseResult,
    CaseSpec,
    CaseUnavailable,
)
from procedo.contrib.conformance.cases_card import CARD_CASES
from procedo.contrib.conformance.cases_todo import TODO_CASES
from procedo.contrib.conformance.config import ConformanceConfig
from procedo.contrib.conformance.coverage import resolve_world_dir
from procedo.contrib.conformance.oracle import (
    OracleCapabilityError,
    build_oracle,
)
from procedo.contrib.conformance.transport import HostClient, Transport, UrllibTransport


def _sort_key(spec: CaseSpec) -> int:
    m = re.match(r"^C(\d+)", spec.title)
    return int(m.group(1)) if m else 999


CASES: list[CaseSpec] = sorted(
    [*ACTION_CASES, *TODO_CASES, *AUDIT_CASES, *CARD_CASES], key=_sort_key
)


@dataclass
class ConformanceReport:
    cases: list[CaseResult] = field(default_factory=list)
    hidden_actions: list[str] = field(default_factory=list)
    waivers: dict[str, str] = field(default_factory=dict)
    unused_waivers: list[str] = field(default_factory=list)
    cleanup_errors: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> int:
        return sum(1 for c in self.cases if c.status == "pass")

    @property
    def failed(self) -> list[CaseResult]:
        return [c for c in self.cases if c.status == "fail"]

    @property
    def waived(self) -> list[CaseResult]:
        return [c for c in self.cases if c.status == "skip" and c.skip_reason == "waived"]

    @property
    def unwaived_unavailable(self) -> list[CaseResult]:
        return [c for c in self.cases if c.status == "skip" and c.skip_reason != "waived"]

    @property
    def ok(self) -> bool:
        """全部判例 pass 或显式 waiver 的 skip，且无 fail，才算契约通过。"""
        return not self.failed and not self.unwaived_unavailable

    def result_for(self, case_id: str) -> CaseResult:
        for c in self.cases:
            if c.id == case_id:
                return c
        raise KeyError(case_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "summary": {
                "total": len(self.cases),
                "pass": self.passed,
                "fail": len(self.failed),
                "waived": len(self.waived),
                "unwaived_unavailable": len(self.unwaived_unavailable),
            },
            "hidden_actions": list(self.hidden_actions),
            "waivers": dict(self.waivers),
            "unused_waivers": list(self.unused_waivers),
            "cleanup_errors": list(self.cleanup_errors),
            "meta": self.meta,
            "cases": [c.to_dict() for c in self.cases],
        }

    def render_text(self) -> str:
        lines = [
            "procedo 宿主契约套件（conformance）",
            f"  hidden_actions = {self.hidden_actions}（显式隐藏动作，报告固定打印）",
            f"  waivers = {self.waivers or '{}'}",
        ]
        for c in self.cases:
            if c.status == "pass":
                badge = "[PASS]"
            elif c.status == "fail":
                badge = "[FAIL]"
            elif c.skip_reason == "waived":
                badge = "[SKIP:waiver 未覆盖（已豁免）]"
            else:
                badge = "[SKIP:unavailable 未覆盖]"
            lines.append(f"  {badge} {c.id} {c.title} —— {c.detail}")
        for cid in self.unused_waivers:
            lines.append(f"  [WARN] 未使用到的 waiver：{cid}（对应判例实际已覆盖或不存在）")
        for err in self.cleanup_errors:
            lines.append(f"  [WARN] 收尾清理 best-effort 未净：{err}")
        s = self.to_dict()["summary"]
        lines.append(
            f"结论：{'通过' if self.ok else '未通过'} —— pass {s['pass']}/fail {s['fail']}/"
            f"waived 未覆盖 {s['waived']}/未豁免 unavailable {s['unwaived_unavailable']}"
        )
        return "\n".join(lines)


def run_conformance(
    config: ConformanceConfig,
    *,
    transport: Transport | None = None,
    oracle: Any | None = None,
) -> ConformanceReport:
    """跑全部判例并做 best-effort 清理。``transport``/``oracle`` 仅供测试注入（如 TestClient）。"""
    world_dir = resolve_world_dir(config.world.dir)
    client = HostClient(config.app, transport or UrllibTransport())
    active_oracle = oracle or build_oracle(config, world_dir, transport)
    meta: dict[str, Any] = {"engine_mode": config.oracle.mode, "world_dir": str(world_dir)}

    codes: list[str] = []
    try:
        try:
            codes = active_oracle.deploy_world(world_dir)
        except OracleCapabilityError as exc:
            meta["world_note"] = str(exc)
        report = ConformanceReport(
            hidden_actions=list(config.hidden_actions),
            waivers=dict(config.waivers),
            meta=meta,
        )
        used_waivers: set[str] = set()
        for spec in CASES:
            ctx = CaseContext(
                config=config,
                client=client,
                oracle=active_oracle,
                world_dir=world_dir,
            )
            t0 = time.perf_counter()
            try:
                detail = spec.run(ctx)
                result = CaseResult(spec.id, spec.title, "pass", detail=detail)
            except (CaseUnavailable, OracleCapabilityError) as exc:
                reason = str(exc)
                if spec.id in config.waivers:
                    used_waivers.add(spec.id)
                    result = CaseResult(
                        spec.id,
                        spec.title,
                        "skip",
                        detail=f"{reason}（waiver：{config.waivers[spec.id]}）",
                        skip_reason="waived",
                    )
                else:
                    result = CaseResult(
                        spec.id, spec.title, "skip", detail=reason, skip_reason="unavailable"
                    )
            except CaseFail as exc:
                result = CaseResult(spec.id, spec.title, "fail", detail=str(exc))
            except Exception as exc:  # 未预期异常按判例失败如实暴露，不中断后续判例
                result = CaseResult(
                    spec.id, spec.title, "fail", detail=f"{type(exc).__name__}: {exc}"
                )
            result.duration_ms = (time.perf_counter() - t0) * 1000
            report.cases.append(result)

            for iid in reversed(ctx.cleanup_ids):
                try:
                    active_oracle.cleanup_instance(iid)
                except Exception as exc:
                    report.cleanup_errors.append(f"{iid}: {exc}")

        report.unused_waivers = sorted(set(config.waivers) - used_waivers)
        return report
    finally:
        if codes:
            with contextlib.suppress(Exception):
                active_oracle.purge_world(codes)
        if oracle is None:
            with contextlib.suppress(Exception):
                active_oracle.close()
