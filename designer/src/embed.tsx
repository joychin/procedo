/** 插件挂载入口(设计器插件计划批 C1):npm 包的公开面。
 *
 * 宿主三行代码嵌入只读审计视图（mode 缺省 readonly）::
 *
 *     import { mountProcedoDesigner } from '@procedo/designer'
 *     import '@procedo/designer/style.css'
 *     mountProcedoDesigner('#audit', { apiBase: '', mode: 'readonly', definitionCode: 'leave' })
 *
 * apiBase 是 `/api` **之前**的前缀（api.ts 里每个 URL 自带 `/api/...`）：同域根路径留空；
 * 宿主把设计器 API 挂在子路径（如 `app.mount('/designer', designer_app)`）时传 `'/designer'`，
 * 实际请求即 `/designer/api/...`。传 `'/api'` 会拼成 `/api/api/...`（configureDesigner 会告警）。
 */

// index.css 先于 App 引入：全局重置（.procedo-designer *）必须先于表单设计器样式注入，
// 同特异性后者胜（顺序反了会把 .fd-* 的 padding/margin 全清零）
import './index.css'
import { createRoot, type Root } from 'react-dom/client'
import { configureDesigner, type DesignerMode } from './config'
import App from './App'

export type MountOptions = {
  /** 引擎 API 前缀 = `/api` 之前的前缀（同域根路径留空；挂子路径如 '/designer'） */
  apiBase?: string
  /** edit(开发态全功能) | readonly(缺省,审计面:画布只读+无编辑动作) */
  mode?: DesignerMode
  /** 深链定义 code:挂载后直接打开(缺省=定义列表) */
  definitionCode?: string | null
}

export function mountProcedoDesigner(el: HTMLElement | string, opts: MountOptions = {}): { unmount: () => void } {
  configureDesigner(opts)
  const host = typeof el === 'string' ? document.querySelector<HTMLElement>(el) : el
  if (!host) throw new Error('mountProcedoDesigner: 挂载点不存在')
  const root: Root = createRoot(host)
  root.render(<App />)
  return { unmount: () => root.unmount() }
}

export { configureDesigner }
export type { DesignerMode }
