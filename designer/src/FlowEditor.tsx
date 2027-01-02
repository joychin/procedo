/** 公开 React 组件 `<FlowEditor />`（拍板 1：与 mountProcedoDesigner 同一核心、同一默认规则）。
 *
 * 受控/非受控两种用法::
 *
 *     // 受控：权威 spec 在宿主，核心每次修改经 onSpecChange 吐回
 *     <FlowEditor spec={spec} onSpecChange={(next) => setSpec(next)} adapter={adapter} />
 *
 *     // 非受控：初始图纸 + 句柄取值
 *     const ref = useRef<DesignerHandle>(null)
 *     <FlowEditor ref={ref} defaultSpec={json} />
 *     ref.current.getSpec()
 *
 * 未传 adapter 时：给了 apiBase 走默认 HTTP adapter；两者都没给＝纯内存模式
 * （引擎能力显式缺席，界面如实降级，不假绿）。
 */

import { forwardRef, useMemo, useImperativeHandle, type Ref } from 'react'
import {
  createEditorStore,
  type EditorStoreApi,
} from './core/editorStore'
import {
  fullCapabilities,
  mergeCapabilities,
  type CapabilityOverrides,
  type DesignerAdapter,
  type DesignerCapabilities,
  type DesignerHandle,
  type OnSpecChange,
  type PaletteKinds,
} from './core/contract'
import { createHttpDesignerAdapter } from './core/httpAdapter'
import { EditorProvider, type EditorShellSlots } from './core/EditorProvider'
import { FlowEditorCore } from './core/FlowEditorCore'
import { ensureLayout } from './core/specIO'
import type { Spec } from './types'

export type FlowEditorProps = {
  /** 受控：权威 spec 在宿主（与 defaultSpec 互斥，同时传入直接抛错） */
  spec?: Spec
  /** 非受控：初始图纸（整份替换走 handle.setSpec） */
  defaultSpec?: Spec
  /** 受控回吐：核心每次有效修改调用一次；同引用/同内容回传会被回声抑制 */
  onSpecChange?: OnSpecChange
  /** 能力注入口；缺省按 apiBase 构造 HTTP adapter，两者皆缺＝纯内存模式 */
  adapter?: DesignerAdapter
  /** /api 之前的前缀（未显式传 adapter 时用） */
  apiBase?: string
  /** 平铺能力覆盖（拍板 5：编辑态默认全开，逐项覆盖） */
  capabilities?: CapabilityOverrides
  /** 调色板 kind 白名单（纯展示过滤） */
  paletteKinds?: PaletteKinds
  /** 外壳注入槽（节点面板扩展/流程面板扩展/键盘门卫等） */
  shell?: EditorShellSlots
}

/** 纯内存 adapter：全部方法缺席——引擎能力显式降级（校验/模拟/发布入口置灰或说明） */
export function createMemoryDesignerAdapter(): DesignerAdapter {
  return {}
}

export function resolveFlowEditorConfig(props: FlowEditorProps): {
  store: EditorStoreApi
  capabilities: DesignerCapabilities
  adapter: DesignerAdapter
} {
  if (props.spec !== undefined && props.defaultSpec !== undefined) {
    throw new Error('FlowEditor: spec（受控）与 defaultSpec（非受控）只能二选一')
  }
  const adapter = props.adapter ?? (props.apiBase !== undefined
    ? createHttpDesignerAdapter({ apiBase: props.apiBase })
    : createMemoryDesignerAdapter())
  const capabilities = mergeCapabilities(fullCapabilities(), props.capabilities)
  const defaultSpec = props.defaultSpec ? ensureLayout(structuredClone(props.defaultSpec)) : undefined
  const onSpecChange = props.onSpecChange
  const store = createEditorStore({
    adapter,
    capabilities,
    ...(defaultSpec ? { defaultSpec } : {}),
    ...(onSpecChange ? { onSpecChange } : {}),
  })
  return { store, capabilities, adapter }
}

export const FlowEditor = forwardRef(function FlowEditor(
  props: FlowEditorProps,
  ref: Ref<DesignerHandle>,
) {
  const { store, capabilities, adapter } = useMemo(() => resolveFlowEditorConfig(props), [])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const shell = useMemo(() => props.shell, [])
  const paletteKinds = useMemo(() => props.paletteKinds, [])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const specProp = props.spec

  useImperativeHandle(ref, () => ({
    getSpec: () => store.getState().spec,
    setSpec: (next: Spec) => store.getState().setSpecExternal(next),
    focusNode: (code: string) => store.getState().focusNode(code),
    unmount: () => {},
  }), [store])

  return (
    <EditorProvider value={{ store, adapter, capabilities, paletteKinds, shell }}>
      <FlowEditorCore store={store} spec={specProp} shell={shell} />
    </EditorProvider>
  )
})
