/** 公开面同形守卫（批 3）：运行时导出与 public-api.ts 声明面必须一一对应。
 *
 * public-api.ts 是纯类型入口（d.ts 由它生成，不挂运行时图）；本测试防
 * 「运行时加了公开函数、声明面忘了跟」与「声明面删了、运行时还导出着」
 * 两个方向的漂移。
 */

import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import * as embedRuntime from '../embed'
import * as flowEditorRuntime from '../FlowEditor'
import * as pkgEntry from '../pkg-entry'
import * as coreExports from './exports'

const here = dirname(fileURLToPath(import.meta.url))

/** public-api.ts 里 export 的运行时值名（declare 函数/常量） */
function declaredValueNames(): string[] {
  const text = readFileSync(join(here, '../public-api.ts'), 'utf-8')
  const block = text.slice(text.indexOf('export {'), text.indexOf('}\nexport type {'))
  return [...block.matchAll(/^\s{2}(\w+),?$/gm)].map((m) => m[1]!)
}

const RUNTIME_VALUES: [string, Record<string, unknown>][] = [
  ['embed', embedRuntime as Record<string, unknown>],
  ['FlowEditor', { FlowEditor: flowEditorRuntime.FlowEditor } as Record<string, unknown>],
  ['core/exports', coreExports as unknown as Record<string, unknown>],
]

describe('公开面同形（批 3 冻结）', () => {
  const declared = declaredValueNames()
  it('声明面非空且含核心入口', () => {
    expect(declared).toContain('mountProcedoDesigner')
    expect(declared).toContain('FlowEditor')
    expect(declared).toContain('diffSpecs')
  })

  it('声明面与运行时导出集合一致（双向不漂移）', () => {
    const runtime = new Set<string>()
    for (const [, mod] of RUNTIME_VALUES) {
      for (const key of Object.keys(mod)) {
        if (!key.startsWith('_')) runtime.add(key)
      }
    }
    expect([...runtime].sort()).toEqual([...new Set(declared)].sort())
    // 本地 npm 包 bundler 入口导出面也须与 public-api 完全一致
    expect(Object.keys(pkgEntry).filter((k) => !k.startsWith('_')).sort()).toEqual(
      [...new Set(declared)].sort(),
    )
  })

  it('FlowEditor 是可渲染的组件函数', () => {
    expect(typeof flowEditorRuntime.FlowEditor).toBe('object')
  })
})
