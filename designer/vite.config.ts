import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 后端源可经环境变量覆盖(默认 8901;多副本/隔离冒烟用 PROCEDO_API_ORIGIN 指向其他端口)
const apiOrigin = process.env.PROCEDO_API_ORIGIN ?? 'http://127.0.0.1:8901'

export default defineConfig({
  plugins: [react()],
  // '@' 指向表单设计器子树(自 procedo 重写版迁移,保留其内部导入路径零改写);
  // 流程设计器代码不用 '@',互不干扰
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src/form', import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: apiOrigin, changeOrigin: true },
    },
  },
  // 表单设计器随迁的单元测试(vitest);流程设计器暂无用例
  test: {
    environment: 'jsdom',
    setupFiles: ['src/form/test/setup.ts'],
    include: ['src/form/**/*.test.{ts,tsx}'],
    css: false,
  },
})
