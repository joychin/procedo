/** 候选稿 vs 当前画布的结构对比（纯函数，零依赖后端）。
 *
 * 给 Agent 对话协同用：宿主拿到 Agent 的候选 JSON 后，先 diffSpecs(当前, 候选)
 * 高亮差异，人决定「采用/丢弃」。只比结构与语义字段，layout 坐标不参与
 * （挪节点不触发差异，与引擎 content_hash 口径一致）。
 */

import type { Spec } from '../types'

export type DraftDiffEntry = {
  kind: 'meta' | 'node' | 'flow' | 'variable'
  action: 'added' | 'removed' | 'changed'
  /** 节点/变量 code、连线 `a->b`、meta 字段名 */
  key: string
  detail: string
}

export type DraftDiffSummary = {
  changed: boolean
  entries: DraftDiffEntry[]
}

const META_KEYS = ['code', 'name', 'input', 'deadline', 'start_on_message', 'response'] as const

/** 键序无关的规范化序列化（嵌套对象递归排序；undefined 键不参与比较——
 *  `properties: {}` 与缺省该键等价，与引擎 content_hash 的容忍口径一致） */
function canonical(value: unknown): string {
  if (value === null || value === undefined || typeof value !== 'object') {
    return JSON.stringify(value ?? null)
  }
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
  const record = value as Record<string, unknown>
  const keys = Object.keys(record).sort()
  return `{${keys
    .filter((k) => record[k] !== undefined)
    .map((k) => `${JSON.stringify(k)}:${canonical(record[k])}`)
    .join(',')}}`
}

function equal(a: unknown, b: unknown): boolean {
  return canonical(a) === canonical(b)
}

/** 结构化对比：nodes 按代码配对、flows 按端点配对、variables 按名字配对、meta 字段级对比。 */
export function diffSpecs(base: Spec | null, next: Spec): DraftDiffSummary {
  const entries: DraftDiffEntry[] = []

  for (const key of META_KEYS) {
    const before = base ? (base as Record<string, unknown>)[key] : undefined
    const after = (next as Record<string, unknown>)[key]
    if (!equal(before ?? null, after ?? null)) {
      entries.push({
        kind: 'meta',
        action: before === undefined ? 'added' : after === undefined || after === null ? 'removed' : 'changed',
        key,
        detail: `${key} 变更`,
      })
    }
  }

  const baseNodes = new Map((base?.nodes ?? []).map((n) => [n.code, n]))
  const nextNodes = new Map(next.nodes.map((n) => [n.code, n]))
  for (const [code, node] of nextNodes) {
    if (!baseNodes.has(code)) entries.push({ kind: 'node', action: 'added', key: code, detail: `新增节点 ${code}（${node.kind}）` })
    else if (!equal(baseNodes.get(code), node)) entries.push({ kind: 'node', action: 'changed', key: code, detail: `修改节点 ${code}` })
  }
  for (const [code] of baseNodes) {
    if (!nextNodes.has(code)) entries.push({ kind: 'node', action: 'removed', key: code, detail: `删除节点 ${code}` })
  }

  const flowKey = (f: { source: string; target: string }) => `${f.source}->${f.target}`
  const baseFlows = new Map((base?.flows ?? []).map((f) => [flowKey(f), f]))
  const nextFlows = new Map(next.flows.map((f) => [flowKey(f), f]))
  for (const [key, flow] of nextFlows) {
    if (!baseFlows.has(key)) entries.push({ kind: 'flow', action: 'added', key, detail: `新增连线 ${key}` })
    else if (!equal(baseFlows.get(key), flow)) entries.push({ kind: 'flow', action: 'changed', key, detail: `修改连线 ${key}` })
  }
  for (const [key] of baseFlows) {
    if (!nextFlows.has(key)) entries.push({ kind: 'flow', action: 'removed', key, detail: `删除连线 ${key}` })
  }

  const baseVars = new Map((base?.variables ?? []).map((v) => [v.name, v]))
  const nextVars = new Map((next.variables ?? []).map((v) => [v.name, v]))
  for (const [name, variable] of nextVars) {
    if (!baseVars.has(name)) entries.push({ kind: 'variable', action: 'added', key: name, detail: `新增变量 ${name}` })
    else if (!equal(baseVars.get(name), variable)) entries.push({ kind: 'variable', action: 'changed', key: name, detail: `修改变量 ${name}` })
  }
  for (const [name] of baseVars) {
    if (!nextVars.has(name)) entries.push({ kind: 'variable', action: 'removed', key: name, detail: `删除变量 ${name}` })
  }

  return { changed: entries.length > 0, entries }
}
