"""Agent 对话协同宿主会话辅助（批 4b / 定位 2 最小可运行参考，拷改或经 examples.web 引入）。

权威 `{spec, seq}` 放在宿主会话对象里，而不是 designer 的全局状态：

- Agent 每次产出**完整**流程 JSON 提交候选（``submit_candidate``），记录它看到的 ``base_seq``；
- 用户在候选生成或审阅期间手改画布，宿主把最新 spec 经 ``edit_from_canvas`` 回写，``seq`` 单调 +1；
- ``candidate_status`` 自动给出 ``fresh`` / ``stale``：过期候选 ``adopt_candidate`` 默认抛
  ``StaleCandidateError`` 拒绝静默覆盖，只有人显式确认后才传 ``force=True`` 覆盖；
- 发布与预览严格分离：``deploy_confirmed`` 只有 ``confirm=True`` 且带 ``published_by`` 才调用
  ``engine.repository.deploy``（与 CLI deploy、/publish 同一条校验与版本判定管线）。
  隔离模拟请调引擎 ``engine.runtime.simulate`` 或设计器 ``/api/definitions/{code}/simulate``
  （挂载形态默认走隔离会话引擎），不要把模拟库当业务库查询。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from procedo.api import ProcessEngine

from ._helpers import parse_spec

_HISTORY_LIMIT = 50


class StaleCandidateError(ValueError):
    """候选 base_seq 落后于会话当前 seq：拒绝盲盖用户在画布上的手改。"""


@dataclass
class _Candidate:
    spec: dict[str, Any]
    base_seq: int
    base_spec: dict[str, Any]
    note: str


def _check_spec(spec: dict[str, Any], expected_code: str | None = None) -> None:
    if not isinstance(spec, dict):
        raise ValueError("流程 spec 必须是 JSON 对象")
    code = spec.get("code")
    if not isinstance(code, str) or not code:
        raise ValueError("流程 spec 缺少非空 code")
    if expected_code is not None and code != expected_code:
        raise ValueError(f"spec.code={code} 与会话 code={expected_code} 不一致")
    if not isinstance(spec.get("nodes"), list) or not isinstance(spec.get("flows"), list):
        raise ValueError("流程 spec 必须包含完整 nodes 与 flows 数组（不能只回半截节点片段）")


class AgentDraftSession:
    """单流程对话会话：权威 ``spec`` + 单调 ``seq`` + 至多一版待审候选。"""

    def __init__(self, initial_spec: dict[str, Any], initial_seq: int = 0) -> None:
        _check_spec(initial_spec)
        self._code = str(initial_spec["code"])
        self._spec = copy.deepcopy(initial_spec)
        self._seq = initial_seq
        self._candidate: _Candidate | None = None
        self._history: dict[int, dict[str, Any]] = {initial_seq: copy.deepcopy(self._spec)}

    def _remember(self) -> None:
        self._history[self._seq] = copy.deepcopy(self._spec)
        while len(self._history) > _HISTORY_LIMIT:
            del self._history[min(self._history)]

    def snapshot(self) -> dict[str, Any]:
        """给宿主/前端读的会话快照（深拷贝，外部改返回值不污染会话）。"""
        cand = self._candidate
        return {
            "code": self._code,
            "spec": copy.deepcopy(self._spec),
            "seq": self._seq,
            "candidate_status": self.candidate_status(),
            "candidate": (
                None
                if cand is None
                else {
                    "spec": copy.deepcopy(cand.spec),
                    "base_seq": cand.base_seq,
                    "note": cand.note,
                }
            ),
        }

    def candidate_status(self) -> str:
        if self._candidate is None:
            return "none"
        return "stale" if self._candidate.base_seq != self._seq else "fresh"

    def edits_since_candidate_base(self) -> dict[str, Any]:
        """返回候选底稿与当前权威 spec 的手改对照数据（供前端 diff 或宿主打日志）。"""
        if self._candidate is None:
            raise ValueError("当前没有待审候选")
        return {
            "base_spec": copy.deepcopy(self._candidate.base_spec),
            "current_spec": copy.deepcopy(self._spec),
            "base_seq": self._candidate.base_seq,
            "seq": self._seq,
        }

    def submit_candidate(
        self,
        candidate_spec: dict[str, Any],
        *,
        base_seq: int | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        """提交 Agent 候选。

        ``base_seq`` 传 Agent 收到请求时的会话 seq（晚到回调也能正确判过期）。
        """
        _check_spec(candidate_spec, self._code)
        resolved_base = self._seq if base_seq is None else base_seq
        base_snapshot = self._history.get(resolved_base)
        if base_snapshot is None or resolved_base > self._seq:
            raise ValueError(
                f"base_seq={resolved_base} 不在本会话近期历史内"
                f"（范围 0..{self._seq}，最多保留最近 {_HISTORY_LIMIT} 版）"
            )
        self._candidate = _Candidate(
            spec=copy.deepcopy(candidate_spec),
            base_seq=resolved_base,
            base_spec=copy.deepcopy(base_snapshot),
            note=note,
        )
        return self.snapshot()

    def edit_from_canvas(self, next_spec: dict[str, Any]) -> dict[str, Any]:
        """人在画布手改经 onSpecChange 回写：更新权威 spec 并 seq+1。"""
        _check_spec(next_spec, self._code)
        self._spec = copy.deepcopy(next_spec)
        self._seq += 1
        self._remember()
        return self.snapshot()

    def adopt_candidate(self, *, force: bool = False) -> dict[str, Any]:
        """采用候选替换权威 spec（seq+1）；过期候选未传 force=True 一律拒绝。"""
        if self._candidate is None:
            raise ValueError("当前没有待审候选")
        if self.candidate_status() == "stale" and not force:
            raise StaleCandidateError(
                f"候选 base_seq={self._candidate.base_seq} 已落后于当前 seq={self._seq}，"
                "请让 Agent 基于最新 spec 重新生成，或经人显式确认后 force=True"
            )
        self._spec = copy.deepcopy(self._candidate.spec)
        self._seq += 1
        self._candidate = None
        self._remember()
        return self.snapshot()

    def discard_candidate(self) -> dict[str, Any]:
        self._candidate = None
        return self.snapshot()


def deploy_confirmed(
    engine: ProcessEngine,
    spec: dict[str, Any],
    *,
    published_by: str,
    confirm: bool = False,
) -> dict[str, Any]:
    """显式确认发布当前会话权威稿（或任何已定稿 spec）到引擎运行库。

    ``confirm`` 必须由人确认后传 True（不能让 Agent 自行传 True 完成闭环）；
    ``published_by`` 必须是非空操作人账号。校验不过抛 InvalidDefinition，不落库。
    """
    if not confirm:
        raise ValueError("发布必须经人显式确认（confirm=True）；预览稿与候选稿不等于已发布")
    if not isinstance(published_by, str) or not published_by.strip():
        raise ValueError("发布必须提供真实操作人归因 published_by（受信部署请从服务端会话取）")
    _check_spec(spec)
    definition = parse_spec(engine, copy.deepcopy(spec))
    verdict = engine.repository.deploy(definition, published_by=published_by.strip())
    return {
        "code": definition.code,
        "version": verdict.next_major,
        "revision": verdict.next_revision,
        "breaking": verdict.breaking,
        "identical_to": list(verdict.identical_to) if verdict.identical_to else None,
        "status": "published",
    }
