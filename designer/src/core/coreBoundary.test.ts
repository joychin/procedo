/** core/ 分层边界守卫（拍板 1/2：核心不 import 全局单例与外壳装配）。
 *
 * 扫描 src/core 源码文本，禁止出现：
 * - 模块级 store 单例（../store、../shellStore、workspaceStore）
 * - 全局配置单例 designerConfig（apiBase/mode 必须经 provider 注入）
 * - 表单子树与外壳组件（form/、FormMode、ModelMode、shellStore）
 * - 直接 import ../api（HTTP 传输面由 httpAdapter 承担并显式收 apiBase）
 */

import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

const BANNED_PATTERNS: { pattern: RegExp; why: string }[] = [
  { pattern: /from\s+['"](\.\.\/)*store['"]/u, why: 'core 禁止 import 模块级 useStore 单例（实例 store 经 EditorProvider 注入）' },
  { pattern: /from\s+['"](\.\.\/)*shellStore['"]/u, why: 'core 禁止 import 三模式外壳 shellStore（模式切换是外壳职责）' },
  { pattern: /workspaceStore/u, why: 'core 禁止 import 表单工作区 workspaceStore（外部数据走薄 props 注入）' },
  // 只匹配 import 语句与成员调用，注释里提到 "designerConfig" 这个词不算
  { pattern: /^import\s[^;]*\bdesignerConfig\b|designerConfig\s*\./mu, why: 'core 禁止 import 全局 designerConfig（apiBase/mode/capabilities 经 provider 注入）' },
  { pattern: /from\s+['"][^'"]*\/api['"]/u, why: 'core 禁止直接 import api.ts（HTTP 传输面由 adapter 注入）' },
  { pattern: /from\s+['"][^'"]*\/form\//u, why: 'core 禁止 import 表单子树（src/form）' },
]

function listFiles(dir: string): string[] {
  const out: string[] = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...listFiles(full))
    else if (/\.(ts|tsx)$/u.test(name) && !/\.test\.(ts|tsx)$/u.test(name)) out.push(full)
  }
  return out
}

describe('core 分层边界（framework 化拍板 1/2）', () => {
  const coreDir = join(__dirname)
  const files = listFiles(coreDir)

  it('core 目录存在且有源码文件', () => {
    expect(files.length).toBeGreaterThan(0)
  })

  for (const pattern of BANNED_PATTERNS.map((b) => b.pattern)) {
    it(`禁止 ${pattern.source}`, () => {
      for (const file of files) {
        const text = readFileSync(file, 'utf-8')
        expect({ file: file.split('/').pop(), hit: pattern.test(text) }).toEqual({
          file: file.split('/').pop(),
          hit: false,
        })
      }
    })
  }
})
