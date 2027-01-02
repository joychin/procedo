/** Spec 纯工具：从 store.ts 抽出的无状态函数（store 与核心组件共用，可独立单测）。 */

import type { NodeKindMeta, Spec } from '../types'

/** 未占用的节点编码:kind, kind_2, kind_3 … */
export function nextNodeCode(spec: Spec, kind: string): string {
  const codes = new Set(spec.nodes.map((n) => n.code))
  let code = kind
  for (let i = 2; codes.has(code); i++) code = `${kind}_${i}`
  return code
}

/** 单例 kind(引擎 ui.singleton,如 start)已在画布上:禁止再加。
 *  调色板/连线快捷菜单的置灰与各直写方法的兜底守卫共用同一判据——
 *  与校验 structure.start.count(恰好一个)同源,界面在源头就断掉第二次添加。 */
export function singletonTaken(spec: Spec | null, metaByKind: Record<string, NodeKindMeta>, kind: string): boolean {
  if (!singletonKind(metaByKind, kind)) return false
  return (spec?.nodes.filter((n) => n.kind === kind).length ?? 0) >= 1
}

/** 单例 kind 且画布上只剩一个:最后一个不可删(删完流程没有起点)。
 *  多余实例(旧数据/手工 JSON)放行删除——硬拦会让非法状态无从修复。 */
export function singletonLast(spec: Spec | null, metaByKind: Record<string, NodeKindMeta>, kind: string): boolean {
  if (!singletonKind(metaByKind, kind)) return false
  return (spec?.nodes.filter((n) => n.kind === kind).length ?? 0) <= 1
}

export function singletonKind(metaByKind: Record<string, NodeKindMeta>, kind: string): boolean {
  return !!metaByKind[kind]?.ui.singleton
}

export function singletonLabel(metaByKind: Record<string, NodeKindMeta>, kind: string): string {
  return metaByKind[kind]?.ui.name ?? kind
}

/** 推进策略推断：≥2 入边且未显式设置的节点自动落字段（用户显式选择优先，只填空不覆盖）。
 *  入边全为无条件 → all（并行汇合，等齐）；含条件/默认边 → any（分支合并，任一到达即开始）。 */
export function inferAdvancePolicies(spec: Spec): void {
  const incoming: Record<string, Spec['flows']> = {}
  for (const f of spec.flows) {
    ;(incoming[f.target] ??= []).push(f)
  }
  for (const node of spec.nodes) {
    const edges = incoming[node.code]
    if (!edges || edges.length < 2) continue
    if (node.advance_policy != null) continue
    node.advance_policy = edges.every((f) => !f.condition && !f.is_default) ? 'all' : 'any'
  }
}

export function ensureLayout(spec: Spec): Spec {
  spec.layout = spec.layout ?? {}
  layoutSpec(spec, { force: false })
  return spec
}

/** BFS 分层布局:层级 → x,同层内居中分布 → y。
 *  force=false 只补缺失坐标(打开定义时);force=true 全部重排(「整理布局」按钮)。 */
export function layoutSpec(spec: Spec, { force }: { force: boolean }): void {
  if (!force && spec.nodes.every((n) => spec.layout[n.code])) return
  if (force) spec.layout = {}
  const byCode = Object.fromEntries(spec.nodes.map((n) => [n.code, n]))
  const outgoing = Object.fromEntries(spec.nodes.map((n) => [n.code, [] as string[]]))
  for (const f of spec.flows) {
    if (outgoing[f.source] && byCode[f.target]) outgoing[f.source].push(f.target)
  }
  const start = spec.nodes.find((n) => n.kind === 'start')
  const levelOf: Record<string, number> = {}
  const queue = start ? [start.code] : spec.nodes.slice(0, 1).map((n) => n.code)
  for (const code of queue) levelOf[code] = 0
  while (queue.length) {
    const cur = queue.shift()!
    for (const nxt of outgoing[cur]) {
      if (levelOf[nxt] === undefined) {
        levelOf[nxt] = levelOf[cur] + 1
        queue.push(nxt)
      }
    }
  }
  // 分层收集后按层布点;不可达节点排最后两层兜底
  const levels = new Map<number, string[]>()
  for (const node of spec.nodes) {
    const level = levelOf[node.code] ?? 0
    if (!levels.has(level)) levels.set(level, [])
    levels.get(level)!.push(node.code)
  }
  const GAP_X = 260
  const GAP_Y = 130
  const sortedLevels = [...levels.keys()].sort((a, b) => a - b)
  // 长链蛇形折行(压测观察①):层数超过 8 层的一维图会宽到 fitView 失效(minZoom 卡底)、
  // 两端节点无法同屏 —— 自动按 8 列换行成二维网格,奇数行反向行走
  const MAX_COLS = 8
  if (sortedLevels.length > MAX_COLS) {
    for (const level of sortedLevels) {
      const codes = levels.get(level)!
      const row = Math.floor(level / MAX_COLS)
      const col0 = level % MAX_COLS
      const col = row % 2 === 1 ? MAX_COLS - 1 - col0 : col0
      codes.forEach((code, i) => {
        spec.layout[code] = { x: 60 + col * GAP_X, y: 120 + row * (GAP_Y + 40) + i * 40 }
      })
    }
    return
  }
  for (const level of sortedLevels) {
    const codes = levels.get(level)!
    const height = (codes.length - 1) * GAP_Y
    codes.forEach((code, i) => {
      spec.layout[code] = { x: 60 + level * GAP_X, y: 200 - height / 2 + i * GAP_Y }
    })
  }
}

/** 最小可编辑空流程（新建入口共用同一份骨架） */
export function emptySpec(code: string, name: string): Spec {
  return {
    code,
    name,
    nodes: [
      { code: 'start', name: '发起', kind: 'start' },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [{ source: 'start', target: 'end' }],
    layout: {},
  }
}

/** 轻量内容相等（回声抑制的兜底判据；对象键序无关） */
export function specJsonEqual(a: Spec, b: Spec): boolean {
  try {
    return (
      JSON.stringify(a, Object.keys(a).sort()) === JSON.stringify(b, Object.keys(b).sort())
    )
  } catch {
    return false
  }
}

/** 流程变量 → dry-run / 公式试算用的样例值表（sample 优先，否则按类型给安全默认） */
export function sampleVariables(variables: { name: string; type: string; sample?: unknown }[] | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const v of variables ?? []) {
    if (v.sample !== undefined && v.sample !== null) {
      out[v.name] = v.sample
      continue
    }
    out[v.name] =
      v.type === 'number' ? 0 : v.type === 'boolean' ? false : v.type === 'list' ? [] : v.type === 'object' ? {} : ''
  }
  return out
}
