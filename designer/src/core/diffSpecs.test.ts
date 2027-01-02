import { describe, expect, it } from 'vitest'
import { diffSpecs } from './diffSpecs'
import type { Spec } from '../types'

function spec(overrides: Partial<Spec> = {}): Spec {
  return {
    code: 'demo',
    name: '演示',
    nodes: [
      { code: 'start', name: '发起', kind: 'start' },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [{ source: 'start', target: 'end' }],
    layout: {},
    ...overrides,
  }
}

describe('diffSpecs（候选稿对比纯函数）', () => {
  it('layout 挪动不产生差异（与 content_hash 口径一致）', () => {
    const a = spec()
    const b = spec({ layout: { start: { x: 1, y: 2 }, end: { x: 3, y: 4 } } })
    expect(diffSpecs(a, b).changed).toBe(false)
  })

  it('节点增删改、连线增删、变量变更都报出来', () => {
    const base = spec({
      variables: [{ name: 'amount', type: 'number' }],
    })
    const next = spec({
      nodes: [
        { code: 'start', name: '发起', kind: 'start' },
        { code: 'check', name: '复核', kind: 'user_task', assignee: "'u_bob'" },
        { code: 'end', name: '结束', kind: 'end' },
      ],
      flows: [
        { source: 'start', target: 'check' },
        { source: 'check', target: 'end', condition: 'amount > 100' },
      ],
      variables: [{ name: 'amount', type: 'number', sample: 1 }],
    })
    const result = diffSpecs(base, next)
    const keys = result.entries.map((e) => `${e.kind}:${e.action}:${e.key}`)
    expect(keys).toContain('node:added:check')
    expect(keys).toContain('flow:added:start->check')
    expect(keys).toContain('flow:added:check->end')
    expect(keys).toContain('flow:removed:start->end')
    expect(keys).toContain('variable:changed:amount')
    expect(result.changed).toBe(true)
  })

  it('base 为 null（首次生成）= 全部按新增报', () => {
    const result = diffSpecs(null, spec())
    expect(result.changed).toBe(true)
    expect(result.entries.filter((e) => e.kind === 'node')).toHaveLength(2)
  })

  it('同名流程零差异 = changed false', () => {
    expect(diffSpecs(spec(), spec()).changed).toBe(false)
  })
})
