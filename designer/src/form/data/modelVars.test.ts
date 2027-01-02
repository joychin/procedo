import { describe, expect, it } from 'vitest'
import type { DataItem } from '@/spec/types'
import { sameModelFlowVars, variablesFromModelFields, variableTypeOfField } from './modelVars'

const field = (code: string, propertyType: number, extra: Partial<DataItem> = {}): DataItem => ({
  code,
  schemaCode: 'expense',
  name: code,
  propertyType: propertyType as DataItem['propertyType'],
  isSystem: false,
  ...extra,
})

describe('模型字段 → 流程变量（模型驱动派生）', () => {
  it('类型映射：数值→number、逻辑→boolean、附件/子表/复选/多选→list、其余 string', () => {
    expect(variableTypeOfField(2)).toBe('number')
    expect(variableTypeOfField(4)).toBe('boolean')
    for (const listType of [6, 8, 13, 15, 51, 61]) {
      expect(variableTypeOfField(listType)).toBe('list')
    }
    expect(variableTypeOfField(0)).toBe('string')
    expect(variableTypeOfField(3)).toBe('string')
    expect(variableTypeOfField(28)).toBe('string')
  })

  it('派生变量表：系统字段不进；名称/编码/类型来自模型字段', () => {
    const out = variablesFromModelFields([
      field('sequence_no', 0, { isSystem: true }),
      field('amount', 2, { name: '报销金额' }),
      field('reason', 0, { name: '报销事由' }),
      field('items', 8, { name: '明细' }),
    ])
    expect(out).toEqual([
      { name: 'amount', type: 'number', label: '报销金额' },
      { name: 'reason', type: 'string', label: '报销事由' },
      { name: 'items', type: 'list', label: '明细' },
    ])
  })

  it('同名旧变量的样例值保留；新字段没有样例', () => {
    const out = variablesFromModelFields(
      [field('amount', 2), field('reason', 0)],
      [{ name: 'amount', type: 'number', sample: 3000 }],
    )
    expect(out[0]).toEqual({ name: 'amount', type: 'number', label: 'amount', sample: 3000 })
    expect(out[1]).toEqual({ name: 'reason', type: 'string', label: 'reason' })
  })

  it('sameModelFlowVars：只比 name/type/label，sample 不算差异', () => {
    const a = [{ name: 'amount', type: 'number' as const, label: '报销金额', sample: 1 }]
    const b = [{ name: 'amount', type: 'number' as const, label: '报销金额', sample: 9 }]
    expect(sameModelFlowVars(a, b)).toBe(true)
    expect(sameModelFlowVars(a, [{ name: 'amount', type: 'string', label: '报销金额' }])).toBe(false)
    expect(sameModelFlowVars(a, [])).toBe(false)
    expect(sameModelFlowVars(undefined, [])).toBe(true)
  })
})