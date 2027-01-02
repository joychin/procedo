/** 库构建（批 3 正式化：React 外置 + 本地 vendor + 单一 d.ts）。
 *
 * 与应用构建（vite.config.ts，index.html 开发态）并存；产物出 dist-lib/：
 * - procedo-designer.es.js / procedo-designer.css：主产物，文件名不变（旧挂载 HTML 兼容）。
 *   react / react-dom / jsx-runtime 外置，且经 rollup output.paths 重写为 `./vendor/*.js`
 *   相对路径——只读嵌入**零 HTML 改动**（dist-lib 目录整体拷走即可用，同源相对导入）。
 * - vendor/：esbuild splitting 预打包的 React 运行时（react 与 react/jsx-runtime 共享
 *   同一内部 chunk，杜绝双 React；见 scripts/build-vendor.mjs）。宿主扩展组件要共享
 *   同一 React 实例时，在页面加 import map 把裸名 react/react-dom/client/jsx-runtime
 *   映射到 vendor/ 对应文件（最终 URL 与主产物里的相对路径解析一致即同模块记录）。
 * - procedo-designer.es.d.ts：构建链最后一步由 dts-bundle-generator 从
 *   src/public-api.ts（公开类型单一入口）生成单一自包含声明文件——不暴露内部
 *   `@/` 别名与 zustand/@xyflow 类型，外部仅引用 react 类型。
 */

import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // 与应用构建同一别名：'@' = 表单设计器子树
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src/form', import.meta.url)) },
  },
  // React 18 CJS 包裹层的 process.env.NODE_ENV 在 lib 模式下不会被隐式替换——
  // 浏览器里裸 process 直接 ReferenceError;显式 define 钉成 production
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    lib: {
      entry: 'src/embed.tsx',
      name: 'ProcedoDesigner',
      formats: ['es'],
      fileName: () => 'procedo-designer.es.js',
    },
    rollupOptions: {
      // react 系全外置（antd 内部对 react 的引用同样解析到裸名 → 统一走 vendor）
      external: [/^react$/, /^react\//, /^react-dom$/, /^react-dom\//],
      output: {
        // 裸名 → vendor 相对路径：只读嵌入无需 import map；扩展作者经 import map
        // 把裸名映射到同一最终 URL 即共享同一 React 实例
        paths: {
          react: './vendor/react.js',
          'react/jsx-runtime': './vendor/jsx-runtime.js',
          'react-dom': './vendor/react-dom.js',
          'react-dom/client': './vendor/react-dom-client.js',
        },
      },
    },
    outDir: 'dist-lib',
    emptyOutDir: true,
    copyPublicDir: false,
    sourcemap: false,
    minify: true,
  },
})
