/** vendor 预打包（批 3）：esbuild splitting 把 React 运行时出成 dist-lib/vendor/ ESM。
 *
 * react 与 react/jsx-runtime 共享同一内部 chunk（杜绝双 React）；宿主扩展组件经
 * import map 把裸名映射到这些文件即可与主产物共享同一 React 实例。
 * 用法：`node scripts/build-vendor.mjs`（build:lib 链的一步）。
 */

import { build } from 'esbuild'
import { readFileSync, readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const designerDir = dirname(here)
const vendorSrc = join(designerDir, 'vendor-src')
const outdir = join(designerDir, 'dist-lib', 'vendor')

const entries = readdirSync(vendorSrc).filter((f) => f.endsWith('.js'))
if (!entries.includes('react.js') || !entries.includes('jsx-runtime.js')) {
  throw new Error('vendor-src 缺少 react.js / jsx-runtime.js 入口')
}

await build({
  entryPoints: entries.map((f) => join(vendorSrc, f)),
  outdir,
  bundle: true,
  format: 'esm',
  splitting: true,
  minify: true,
  sourcemap: false,
  define: { 'process.env.NODE_ENV': '"production"' },
  logLevel: 'info',
})

// 自检：vendor/ 下每个文件的相对 import 都能在同目录解析（hash chunk 引用完整性）
const files = readdirSync(outdir)
for (const name of files) {
  if (!name.endsWith('.js')) continue
  const text = readFileSync(join(outdir, name), 'utf-8')
  for (const m of text.matchAll(/from\s*"(\.\/[^"]+)"/g)) {
    const target = m[1].slice(2)
    if (!files.includes(target)) {
      throw new Error(`${name} 引用了不存在的 vendor chunk: ${m[1]}`)
    }
  }
}

// 自检 2：主产物（procedo-designer.es.js）对 vendor 的具名导入必须都有导出
// （批 3 实测坑：rc-util 用 react-dom 的 unstable_batchedUpdates，漏了就是浏览器
// SyntaxError 且只在线上炸——构建期必须拦住）
const esMain = readFileSync(join(designerDir, 'dist-lib', 'procedo-designer.es.js'), 'utf-8')
const exported = new Map()
for (const name of files) {
  const text = readFileSync(join(outdir, name), 'utf-8')
  const names = new Set()
  for (const m of text.matchAll(/export\s*{([^}]*)}/g)) {
    for (const part of m[1].split(',')) {
      // 压缩产物形如 `q as Children`：公开导出名取 as 之后那一段
      const seg = part.trim().split(/\s+as\s+/)
      const publicName = (seg[1] ?? seg[0]).trim()
      if (publicName && publicName !== 'default') names.add(publicName)
    }
  }
  exported.set(name, names)
}
const specToVendor = {
  react: 'react.js',
  'react/jsx-runtime': 'jsx-runtime.js',
  'react-dom': 'react-dom.js',
  'react-dom/client': 'react-dom-client.js',
}
for (const [spec, file] of Object.entries(specToVendor)) {
  const re = new RegExp('import\\s*(\\w+\\s*,\\s*)?{([^}]*)}\\s*from\\s*"\\./vendor/' + file + '"', 'g')
  const wanted = new Set()
  for (const m of esMain.matchAll(re)) {
    for (const part of m[2].split(',')) {
      const first = part.trim().split(/\s+as\s+/)[0].trim()
      if (first) wanted.add(first)
    }
  }
  const have = exported.get(file) ?? new Set()
  const missing = [...wanted].filter((n) => !have.has(n))
  if (missing.length) {
    throw new Error(`vendor/${file} 缺少主产物需要的导出: ${missing.join(', ')}（补进 vendor-src/${file} 的显式具名导出）`)
  }
}

// 自检 3：主产物所有 ./vendor/*.js 引用必须落在四个入口白名单内，且不得残留裸 react 引用
// （批 4a 复核加固：output.paths 未覆盖的新 react 子路径会导致浏览器裸标识符解析失败）
const allowedVendorSpecifiers = new Set(Object.values(specToVendor).map((f) => `./vendor/${f}`))
for (const m of esMain.matchAll(/(?:from|import)\s*['"]([^'"]+)['"]/g)) {
  const spec = m[1]
  if (spec.startsWith('./vendor/') && !allowedVendorSpecifiers.has(spec)) {
    throw new Error(`主产物引用了未白名单的 vendor 路径：${spec}（检查 vite.lib.config.ts output.paths）`)
  }
  if (/^react(?:-dom)?(?:\/|$)/.test(spec)) {
    throw new Error(`免构建主产物残留裸 react 说明符：${spec}（浏览器无 import map 会解析失败）`)
  }
}

// 自检 4：本地 npm 包 bundler 入口必须保留裸 react 外部引用，且不得引用 ./vendor/
// （否则宿主 React 渲染器调 vendor React hooks → 双 React Invalid hook call，批 4a 复核 P0）
const pkgPath = join(designerDir, 'dist-lib', 'procedo-designer.pkg.es.js')
const pkgMain = readFileSync(pkgPath, 'utf-8')
const pkgSpecs = [...pkgMain.matchAll(/(?:from|import)\s*['"]([^'"]+)['"]/g)].map((m) => m[1])
if (!pkgSpecs.some((s) => s === 'react' || s.startsWith('react/'))) {
  throw new Error('本地包入口缺少裸 react 外部引用（检查 vite.pkg.config.ts external）')
}
if (pkgSpecs.some((s) => s.startsWith('./vendor/'))) {
  throw new Error('本地包入口不应引用 ./vendor/（bundler 会打进第二份 React）')
}
console.log('本地包入口 bare react 外置自检通过')
console.log('vendor 导出面与主产物导入核对通过')

console.log('vendor 构建完成 → dist-lib/vendor/')
