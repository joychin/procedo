/** 元数据下发缓存（原 src/options.ts 迁入 core；数据源从 api.ts 改为实例 adapter）。
 *
 * SchemaForm 的取人/动作字段据此渲染 datalist——把「未注册 handler/拼错人」
 * 消灭在选择时。未配置目录时按无目录降级（只建议 handler 与空列表）。
 * adapter 未接入相应方法时同样降级（纯内存模式不假装有候选）。
 * 取人位是 CEL 公式:用户建议值带引号(`` 'u_zhang' ``)才是可填形态;
 * candidate_groups 是合法的组引用位(`` 'role:finance' ``)。
 */

import { useEffect, useState } from 'react'
import type { DesignerAdapter } from './contract'

export type Suggestion = { value: string; label: string }

type Options = {
  handlers: string[]
  users: { id: string; department: string | null; roles: string[] }[]
  departments: { code: string; name: string; parent: string | null }[]
  roles: string[]
  configured: boolean
}

const EMPTY_OPTIONS: Options = {
  handlers: [],
  users: [],
  departments: [],
  roles: [],
  configured: false,
}

// 每个 adapter 实例一份缓存（实例隔离：不同挂载的 adapter 各自拉各自的元数据）
const cacheByAdapter = new WeakMap<DesignerAdapter, Promise<Options>>()

function loadOptions(adapter: DesignerAdapter): Promise<Options> {
  let cached = cacheByAdapter.get(adapter)
  if (!cached) {
    cached = (async () => {
      if (!adapter.listHandlers && !adapter.directorySummary) return EMPTY_OPTIONS
      try {
        const [h, d] = await Promise.all([
          adapter.listHandlers?.() ?? Promise.resolve([]),
          adapter.directorySummary?.() ??
            Promise.resolve({ configured: false, users: [], departments: [], roles: [] }),
        ])
        return {
          handlers: h,
          users: d.users,
          departments: d.departments,
          roles: d.roles,
          configured: d.configured,
        }
      } catch {
        return EMPTY_OPTIONS
      }
    })()
    cacheByAdapter.set(adapter, cached)
  }
  return cached
}

/** 取人位建议:用户字面量(带 CEL 引号),label 附部门/角色翻译 */
async function userSuggestions(adapter: DesignerAdapter): Promise<Suggestion[]> {
  const opts = await loadOptions(adapter)
  const deptName = (code: string | null) =>
    opts.departments.find((d) => d.code === code)?.name ?? code
  return opts.users.map((u) => ({
    value: `'${u.id}'`,
    label: `${u.id} · ${deptName(u.department)}${u.roles.length ? `(${u.roles.join('/')})` : ''}`,
  }))
}

/** candidate_groups 位建议:role:/org: 组引用(该位合法的组语义) */
async function groupSuggestions(adapter: DesignerAdapter): Promise<Suggestion[]> {
  const opts = await loadOptions(adapter)
  if (!opts.configured) return []
  const roleItems = opts.roles.map((r) => ({ value: `'role:${r}'`, label: `${r} · 角色` }))
  const orgItems = opts.departments.map((d) => ({ value: `'org:${d.code}'`, label: `${d.name} · 部门` }))
  return [...roleItems, ...orgItems]
}

function handlerSuggestions(adapter: DesignerAdapter): Promise<Suggestion[]> {
  return loadOptions(adapter).then((opts) => opts.handlers.map((h) => ({ value: h, label: h })))
}

const EMPTY: Suggestion[] = []

/** 字段建议(按字段名分发;非建议字段恒空,不发请求) */
export async function suggestionsFor(adapter: DesignerAdapter, field: string): Promise<Suggestion[]> {
  switch (field) {
    case 'action':
      return handlerSuggestions(adapter)
    case 'assignee':
    case 'assignees':
    case 'recipients':
    case 'subjects':
    case 'candidate_users':
    case 'reassign_to':
      return userSuggestions(adapter)
    case 'candidate_groups':
      return groupSuggestions(adapter)
    default:
      return EMPTY
  }
}

/** 建议钩子:SchemaField 内取当前字段的 datalist 项(异步到达,缓存共享) */
export function useSuggestions(adapter: DesignerAdapter, field: string): Suggestion[] {
  const [items, setItems] = useState<Suggestion[]>(EMPTY)
  useEffect(() => {
    let alive = true
    void suggestionsFor(adapter, field).then((s) => {
      if (alive && s.length) setItems(s)
    })
    return () => {
      alive = false
    }
  }, [adapter, field])
  return items
}
