/** 挂载入口（framework 化拍板 1：单一公开入口 mountProcedoDesigner，不设平行入口）。
 *
 * 三种用法（旧参数完全兼容，mode 缺省仍 readonly）::
 *
 *     // 1. 只读审计嵌入（原三行用法不变）
 *     mountProcedoDesigner('#audit', { apiBase: '', mode: 'readonly', definitionCode: 'leave' })
 *
 *     // 2. 编辑态挂载（apiBase 或自带 adapter）
 *     mountProcedoDesigner('#edit', { apiBase: '/designer', mode: 'edit' })
 *
 *     // 3. spec 直入（宿主持有 JSON：受控 / 非受控二选一）
 *     const h = mountProcedoDesigner('#preview', { spec, onSpecChange: (next) => save(next) })
 *     h.setSpec(newJson)        // 外部整份替换（重置撤销基线，不回吐）
 *     h.getSpec()               // 取当前画布 spec
 *
 * React 宿主（bundler 内）可直接用组件形态：`import { FlowEditor } from 'procedo-designer'`
 * （本地包默认入口保留裸 react 外部依赖，由宿主 bundler 解析同一份 React）。
 *
 * apiBase 是 `/api` **之前**的前缀（api.ts 里每个 URL 自带 `/api/...`）：同域根路径留空；
 * 宿主把设计器 API 挂在子路径（如 `app.mount('/designer', designer_app)`）时传 `'/designer'`，
 * 实际请求即 `/designer/api/...`。传 `'/api'` 会拼成 `/api/api/...`（configureDesigner 会告警）。
 */

// index.css 先于 App 引入：全局重置（.procedo-designer.designer 子树）必须先于其余样式注入，
// 同特异性后者胜（顺序反了会把编辑器内边距/间距全部清零）
import './index.css'
import { createRoot, type Root } from 'react-dom/client'
import { createRef } from 'react'
import { configureDesigner } from './config'
import App from './App'
import { FlowEditor } from './FlowEditor'
import { readonlyCapabilities, type DesignerHandle, type MountOptions } from './core/contract'

export type { MountOptions } from './core/contract'


export function mountProcedoDesigner(el: HTMLElement | string, opts: MountOptions = {}): DesignerHandle {
  const host = typeof el === 'string' ? document.querySelector<HTMLElement>(el) : el
  if (!host) throw new Error('mountProcedoDesigner: 挂载点不存在')

  const hasSpecEntry = opts.spec !== undefined || opts.defaultSpec !== undefined
    || opts.onSpecChange !== undefined || opts.adapter !== undefined
    || opts.capabilities !== undefined || opts.paletteKinds !== undefined
    || opts.shell !== undefined || opts.extensions !== undefined || opts.fieldOverrides !== undefined
    || opts.nodeDecorations !== undefined

  const unmountRef = createRef<DesignerHandle>()

  if (hasSpecEntry) {
    // spec/框架配置用法：走 FlowEditor 核心（ capabilities 拍板语义；mode 参数仅用于 readonly 总开关）
    const readonlyOnly = opts.mode === 'readonly' && opts.capabilities === undefined
    const root: Root = createRoot(host)
    root.render(
      <FlowEditor
        ref={unmountRef}
        {...(opts.spec !== undefined ? { spec: opts.spec } : {})}
        {...(opts.defaultSpec !== undefined ? { defaultSpec: opts.defaultSpec } : {})}
        {...(opts.onSpecChange !== undefined ? { onSpecChange: opts.onSpecChange } : {})}
        {...(opts.adapter !== undefined ? { adapter: opts.adapter } : {})}
        {...(opts.apiBase !== undefined ? { apiBase: opts.apiBase } : {})}
        {...(readonlyOnly ? { capabilities: readonlyCapabilities() } : opts.capabilities !== undefined ? { capabilities: opts.capabilities } : {})}
        {...(opts.paletteKinds !== undefined ? { paletteKinds: opts.paletteKinds } : {})}
        {...(opts.shell !== undefined ? { shell: opts.shell } : {})}
        {...(opts.extensions !== undefined ? { extensions: opts.extensions } : {})}
        {...(opts.fieldOverrides !== undefined ? { fieldOverrides: opts.fieldOverrides } : {})}
        {...(opts.nodeDecorations !== undefined ? { nodeDecorations: opts.nodeDecorations } : {})}
      />,
    )
    return {
      getSpec: () => unmountRef.current?.getSpec() ?? null,
      setSpec: (next) => unmountRef.current?.setSpec(next),
      focusNode: (code) => unmountRef.current?.focusNode(code),
      unmount: () => {
        unmountRef.current?.unmount()
        root.unmount()
      },
    }
  }

  // 旧用法（apiBase/mode/definitionCode）：配置单例 + 完整工作台 App（三模式/只读审计）
  configureDesigner(opts)
  const root: Root = createRoot(host)
  root.render(<App />)
  return {
    getSpec: () => null,
    setSpec: () => {
      throw new Error('setSpec 需要 spec/defaultSpec 用法（见 MountOptions）')
    },
    focusNode: () => {},
    unmount: () => root.unmount(),
  }
}

export { configureDesigner }
export { FlowEditor }
export { DefinitionManagerShell, mountDefinitionManager } from './shells/DefinitionManagerShell'
export { AgentCollabPanel, mountAgentCollabPanel } from './shells/AgentCollabPanel'
export type {
  DefinitionManagerHandle,
  DefinitionManagerShellProps,
} from './shells/DefinitionManagerShell'
export type {
  CapabilityOverrides,
  DesignerAdapter,
  DesignerHandle,
  OnSpecChange,
  PaletteKinds,
  EditorShellSlots,
} from './core/contract'
export type { Spec } from './types'
