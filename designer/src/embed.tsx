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
 * React 宿主可直接用组件形态：`import { FlowEditor } from '@procedo/designer'`。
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
import { configureDesigner, type DesignerMode } from './config'
import App from './App'
import { FlowEditor } from './FlowEditor'
import {
  readonlyCapabilities,
  type CapabilityOverrides,
  type DesignerAdapter,
  type DesignerHandle,
  type OnSpecChange,
  type PaletteKinds,
} from './core/contract'
import type { EditorShellSlots } from './core/EditorProvider'
import type { Spec } from './types'

export type MountOptions = {
  // —— 原有参数（保持兼容）——
  /** 引擎 API 前缀 = `/api` 之前的前缀（同域根路径留空；挂子路径如 '/designer'） */
  apiBase?: string
  /** edit(开发态全功能) | readonly(缺省,审计面:画布只读+无编辑动作) */
  mode?: DesignerMode
  /** 深链定义 code:挂载后直接打开(缺省=定义列表) */
  definitionCode?: string | null

  // —— 新增数据入口（spec 与 defaultSpec 二选一；给出时走 FlowEditor 核心）——
  /** 受控：权威 spec 在宿主；核心每次修改经 onSpecChange 吐回 */
  spec?: Spec
  /** 非受控：初始图纸；外部整份替换走 DesignerHandle.setSpec */
  defaultSpec?: Spec
  /** 受控回吐（与 spec 成对使用；同引用/同内容回传被回声抑制） */
  onSpecChange?: OnSpecChange

  // —— 新增框架配置（实例级；mode='edit' 缺省全开，可逐项覆盖）——
  /** 能力注入口；缺省按 apiBase 构造 HTTP adapter，两者皆缺＝纯内存模式 */
  adapter?: DesignerAdapter
  /** 平铺能力覆盖（拍板 5；旧 mode 参数映射为对应能力集合） */
  capabilities?: CapabilityOverrides
  /** 调色板 kind 白名单（纯展示过滤，无角色含义） */
  paletteKinds?: PaletteKinds
  /** 外壳注入槽（节点面板扩展/流程面板扩展/键盘门卫等） */
  shell?: EditorShellSlots
}

export function mountProcedoDesigner(el: HTMLElement | string, opts: MountOptions = {}): DesignerHandle {
  const host = typeof el === 'string' ? document.querySelector<HTMLElement>(el) : el
  if (!host) throw new Error('mountProcedoDesigner: 挂载点不存在')

  const hasSpecEntry = opts.spec !== undefined || opts.defaultSpec !== undefined
    || opts.onSpecChange !== undefined || opts.adapter !== undefined
    || opts.capabilities !== undefined || opts.paletteKinds !== undefined
    || opts.shell !== undefined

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
export type {
  CapabilityOverrides,
  DesignerAdapter,
  DesignerHandle,
  OnSpecChange,
  PaletteKinds,
  EditorShellSlots,
  Spec,
}
