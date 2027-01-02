import { describe, expect, it } from 'vitest'
import {
  adoptCandidate,
  applyCanvasEdit,
  createAgentSession,
  discardCandidate,
  evaluateCandidate,
  submitAgentCandidate,
} from './agentSession'
import type { Spec } from '../types'

function base(): Spec {
  return {
    code: 'leave',
    name: '请假',
    nodes: [
      { code: 'start', kind: 'start', name: '开始' },
      { code: 'end', kind: 'end', name: '结束' },
    ],
    flows: [{ source: 'start', target: 'end' }],
    layout: {},
  }
}

describe('agentSession 状态机（宿主 seq 防覆盖契约）', () => {
  it('同源候选 fresh 可采用；采用后 seq+1 且候选清空', () => {
    let s = createAgentSession(base())
    const cand = { ...base(), name: '请假（Agent 候选版）' }
    s = submitAgentCandidate(s, cand)
    expect(evaluateCandidate(s).status).toBe('fresh')
    expect(evaluateCandidate(s).diffFromCurrent.changed).toBe(true)
    const res = adoptCandidate(s)
    expect(res.adopted).toBe(true)
    expect(res.state.seq).toBe(1)
    expect(res.state.spec.name).toBe('请假（Agent 候选版）')
    expect(res.state.candidate).toBeNull()
  })

  it('生成候选期间画布手改推进 seq → 候选变 stale，默认拒绝且不覆盖手改', () => {
    let s = createAgentSession(base())
    s = submitAgentCandidate(s, { ...base(), name: 'Agent 版名字' })
    const handEdited: Spec = {
      ...s.spec,
      nodes: s.spec.nodes.map((n) => (n.code === 'end' ? { ...n, name: '人改过的结束' } : n)),
    }
    s = applyCanvasEdit(s, handEdited)
    expect(s.seq).toBe(1)
    const ev = evaluateCandidate(s)
    expect(ev.status).toBe('stale')
    expect(ev.editsSinceBase?.changed).toBe(true)

    const rejected = adoptCandidate(s)
    expect(rejected.adopted).toBe(false)
    expect(rejected.reason).toMatch(/未自动覆盖/)
    // 什么没发生：手改没有被候选覆盖，seq 没退、候选仍在
    expect(rejected.state.spec.nodes.find((n) => n.code === 'end')?.name).toBe('人改过的结束')
    expect(rejected.state.seq).toBe(1)

    const forced = adoptCandidate(s, { force: true })
    expect(forced.adopted).toBe(true)
    expect(forced.state.spec.name).toBe('Agent 版名字')
    expect(forced.state.seq).toBe(2)
  })

  it('内容相同的重复回声不推进 seq；跨 code 候选直接拒绝', () => {
    let s = createAgentSession(base())
    const again = applyCanvasEdit(s, structuredClone(s.spec))
    expect(again.seq).toBe(0)
    expect(() => submitAgentCandidate(s, { ...base(), code: 'other' })).toThrowError(/不一致/)
    s = discardCandidate(s)
    expect(s.candidate).toBeNull()
  })
})
