/** 模型字段 → 流程变量（模型驱动）：流程挂在模型上时，流程里能引用的字段来自模型字段。
 *
 * 权责：字段定义唯一在模型上（名称/编码/类型）；流程的 `variables` 只是引擎设计器元数据
 * （条件点选 / 试运行样例的数据源），是模型字段的派生镜像——绑模型时生成、打开流程时对账。
 * 映射：数值→number、逻辑→boolean、附件/子表/复选/下拉多选/人员多选/部门多选→list、其余 string；
 * 系统字段（单据号/创建人/时间戳……）不进；同名变量已有的 sample 保留。
 */

import type { DataItem } from '@/spec/types'

export interface ModelFlowVar {
  name: string
  type: 'string' | 'number' | 'boolean' | 'list' | 'object'
  label?: string
  sample?: unknown
}

/** 数据项类型（DataItem.propertyType）→ 流程变量类型 */
const LIST_TYPES = new Set([6, 8, 13, 15, 51, 61]) // 附件 / 子表 / 复选 / 下拉多选 / 人员多选 / 部门多选

export function variableTypeOfField(propertyType: number): ModelFlowVar['type'] {
  if (propertyType === 2) return 'number'
  if (propertyType === 4) return 'boolean'
  if (LIST_TYPES.has(propertyType)) return 'list'
  return 'string'
}

/** 从模型字段派生流程变量表（非系统字段；保留同名旧变量的 sample） */
export function variablesFromModelFields(
  fields: readonly DataItem[],
  existing: readonly ModelFlowVar[] = [],
): ModelFlowVar[] {
  const sampleByName = new Map(existing.map((v) => [v.name, v.sample]))
  return fields
    .filter((field) => !field.isSystem)
    .map((field) => {
      const variable: ModelFlowVar = {
        name: field.code,
        type: variableTypeOfField(field.propertyType),
        label: field.name,
      }
      const sample = sampleByName.get(field.code)
      if (sample !== undefined && sample !== null) variable.sample = sample
      return variable
    })
}

/** 两份变量表是否一致（比 name/type/label；sample 不算差异——它是设计器样例） */
export function sameModelFlowVars(a: readonly ModelFlowVar[] | undefined, b: readonly ModelFlowVar[]): boolean {
  const left = a ?? []
  if (left.length !== b.length) return false
  return left.every(
    (v, i) =>
      v.name === b[i]!.name &&
      v.type === b[i]!.type &&
      (v.label ?? '') === (b[i]!.label ?? ''),
  )
}