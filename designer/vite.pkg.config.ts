/** 本地 npm 包（bundler 消费）构建：bare react 外置，不改写 vendor 路径。
 *
 * 与 `vite.lib.config.ts`（免构建 script 标签产物 procedo-designer.es.js）并存：
 * - procedo-designer.es.js：script 标签/纯静态 HTML 直开，`react` 系经 output.paths
 *   指向 `./vendor/*.js` 相对路径（零 import map）。
 * - procedo-designer.pkg.es.js：本地 npm 包（`npm install ./designer` / `file:`）
 *   入口，`react` 系保持裸说明符由宿主 bundler 解析 peerDependencies 的同一份
 *   React，避免宿主 React 渲染器调用 vendor React hooks（Invalid hook call）。
 *
 * `emptyOutDir: false`：在 vite.lib.config.ts 之后追加构建，不清掉 vendor/ 与既有产物。
 */

import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src/form', import.meta.url)) },
  },
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    lib: {
      entry: 'src/pkg-entry.ts',
      name: 'ProcedoDesignerPkg',
      formats: ['es'],
      fileName: () => 'procedo-designer.pkg.es.js',
      cssFileName: 'procedo-designer',
    },
    rollupOptions: {
      external: [/^react$/, /^react\//, /^react-dom$/, /^react-dom\//],
    },
    outDir: 'dist-lib',
    emptyOutDir: false,
    copyPublicDir: false,
  },
})
