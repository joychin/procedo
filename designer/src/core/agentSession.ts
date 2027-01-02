/** Agent 对话协同的宿主会话状态机（纯函数、零 React 依赖）。
 *
 * 契约（方案 5.2）：
 * - 权威 `spec` 与单调递增 `seq` 归宿主会话持有，不归 designer 内部 store；
 * - Agent 每轮基于最新 spec 产出完整流程 JSON 作为候选提交，记录提交时刻的 `baseSeq` 与底稿；
 * - 用户在候选生成/审阅期间手改画布 → `applyCanvasEdit` 使 `seq` 前进，候选自动变为 stale；
 * - stale 候选默认拒绝采用（防静默覆盖手改）；只有显式 `force: true` 才人工确认覆盖。
 */

import type { Spec } from '../types'
import { diffSpecs, type DraftDiffSummary } from './diffSpecs'

export type AgentCandidate = {
  spec: Spec
  baseSeq: number
  /** 提交候选那一刻的权威 spec 快照（用于展示「生成期间人改了什么」） */
  baseSpec: Spec
  note?: string
}

export type AgentSessionState = {
  spec: Spec
  seq: number
  candidate: AgentCandidate | null
}

export type CandidateEvaluation = {
  status: 'none' | 'fresh' | 'stale'
  /** 候选与当前画布最新稿的差异（采用前预览） */
  diffFromCurrent: DraftDiffSummary
  /** stale 时：自候选底稿以来用户在画布上的改动 */
  editsSinceBase: DraftDiffSummary | null
}

function assertFlowSpecShape(spec: Spec, label: string): void {
  if (!spec || typeof spec !== 'object' || !spec.code || !Array.isArray(spec.nodes) || !Array.isArray(spec.flows)) {
    throw new Error(`${label} 不是完整流程 JSON（至少含 code、nodes 数组、flows 数组）`)
  }
}

export function createAgentSession(initial: Spec, initialSeq = 0): AgentSessionState {
  assertFlowSpecShape(initial, 'initial')
  return { spec: structuredClone(initial), seq: initialSeq, candidate: null }
}

/** Agent 交回一版完整候选 JSON；code 必须与当前会话一致（不允许拿另一流程冒充本流程修改稿） */
export function submitAgentCandidate(state: AgentSessionState, candidate: Spec, note?: string): AgentSessionState {
  assertFlowSpecShape(candidate, 'candidate')
  if (candidate.code !== state.spec.code) {
    throw new Error(`候选流程 code=${candidate.code} 与会话 code=${state.spec.code} 不一致`)
  }
  const item: AgentCandidate = {
    spec: structuredClone(candidate),
    baseSeq: state.seq,
    baseSpec: structuredClone(state.spec),
    ...(note !== undefined ? { note } : {}),
  }
  return { ...state, candidate: item }
}

/** 画布手改（onSpecChange）回写权威 spec 并推进 seq；内容完全未变时不重复推进 */
export function applyCanvasEdit(state: AgentSessionState, nextSpec: Spec): AgentSessionState {
  assertFlowSpecShape(nextSpec, 'nextSpec')
  if (JSON.stringify(nextSpec) === JSON.stringify(state.spec)) return state
  return { ...state, spec: structuredClone(nextSpec), seq: state.seq + 1 }
}

export function evaluateCandidate(state: AgentSessionState): CandidateEvaluation {
  if (!state.candidate) {
    return {
      status: 'none',
      diffFromCurrent: { changed: false, entries: [] },
      editsSinceBase: null,
    }
  }
  const stale = state.candidate.baseSeq !== state.seq
  return {
    status: stale ? 'stale' : 'fresh',
    diffFromCurrent: diffSpecs(state.spec, state.candidate.spec),
    editsSinceBase: stale ? diffSpecs(state.candidate.baseSpec, state.spec) : null,
  }
}

/** 采用候选：fresh 直接采用；stale 默认拒绝，force=true 表示人明确选择覆盖当前手改。 */
export function adoptCandidate(
  state: AgentSessionState,
  opts?: { force?: boolean },
): { state: AgentSessionState; adopted: boolean; reason?: string } {
  if (!state.candidate) return { state, adopted: false, reason: '当前没有待审候选' }
  const stale = state.candidate.baseSeq !== state.seq
  if (stale && !opts?.force) {
    return {
      state,
      adopted: false,
      reason: `候选基于 seq=${state.candidate.baseSeq} 生成，当前已是 seq=${state.seq}（画布期间被改过），未自动覆盖`,
    }
  }
  return {
    state: { spec: structuredClone(state.candidate.spec), seq: state.seq + 1, candidate: null },
    adopted: true,
  }
}

export function discardCandidate(state: AgentSessionState): AgentSessionState {
  return state.candidate ? { ...state, candidate: null } : state
}
