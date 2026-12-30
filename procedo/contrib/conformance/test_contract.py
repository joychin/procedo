"""pytest --pyargs 入口：每条判例一个测试项，未豁免 unavailable 即失败。"""

from __future__ import annotations

from typing import Any

import pytest

from procedo.contrib.conformance.cases_base import CaseSpec
from procedo.contrib.conformance.runner import CASES


@pytest.mark.parametrize("case_spec", CASES, ids=[c.id for c in CASES])
def test_conformance_case(conformance_report: Any, case_spec: CaseSpec) -> None:
    result = conformance_report.result_for(case_spec.id)
    assert result.status in ("pass", "skip") and (
        result.status == "pass" or result.skip_reason == "waived"
    ), f"{case_spec.id} {case_spec.title}: {result.detail}"
