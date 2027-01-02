/** 编辑器实例上下文：核心组件经这里拿当前挂载的 store / adapter / capabilities。
 *
 * 拍板 1/2/5：状态按实例隔离、核心只调注入的 adapter、能力表统一守卫。
 * core/ 组件禁止再 import 模块级 store 或 designerConfig 单例（守卫
 * coreBoundary.test.ts 扫描源码文本）；写守卫统一读这里提供的能力表。
 */

import { createContext, useContext, useMemo, type ReactNode } from 'react'
import { useStore } from 'zustand'
import type {
  DesignerAdapter,
  DesignerCapabilities,
  PaletteKinds,
} from './contract'
import { hasEditCapability } from './contract'
import type { EditorStore, EditorStoreApi } from './editorStore'

/** 外壳注入槽：核心不认识外壳（模型/表单/三模式），这些渲染钩子由宿主装配传入 */
export type EditorShellSlots = {
  /** 节点属性面板扩展区（如表单绑定卡），渲染在内置 SchemaForm 之后 */
  nodePanel?: (ctx: { node: Record<string, unknown>; code: string; kind: string }) => ReactNode
  /** 流程设置面板扩展区（如所属模型 + 显式导入字段），渲染在名称字段之后 */
  processPanel?: (ctx: { code: string }) => ReactNode
  /** 流程 code → 所属模型名（打开对话框的归属标注；外壳预取） */
  flowModelNames?: Record<string, string>
  /** 画布快捷键门卫（三模式外壳下仅 flow 模式响应；缺省＝恒响应） */
  keyboardGate?: () => boolean
}

export type EditorContextValue = {
  store: EditorStoreApi
  adapter: DesignerAdapter
  capabilities: DesignerCapabilities
  paletteKinds?: PaletteKinds
  shell?: EditorShellSlots
}

const EditorContext = createContext<EditorContextValue | null>(null)

export function EditorProvider({
  value,
  children,
}: {
  value: EditorContextValue
  children: ReactNode
}) {
  const memo = useMemo(
    () => value,
    // 实例句柄按挂载稳定；宿主换 store 实例才重建
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [value.store, value.adapter],
  )
  return <EditorContext.Provider value={memo}>{children}</EditorContext.Provider>
}

function useEditorContext(): EditorContextValue {
  const ctx = useContext(EditorContext)
  if (!ctx) {
    throw new Error('FlowEditor 组件必须在 <EditorProvider> 内使用（实例级 store/adapter 由宿主装配）')
  }
  return ctx
}

/** 订阅当前实例 store 的切片（组件读状态的主入口；选择器收完整 store：状态+动作） */
export function useEditor<T>(selector: (state: EditorStore) => T): T {
  const { store } = useEditorContext()
  return useStore(store, selector)
}

/** 拿当前实例 store 本体（事件处理器/命令式场景的 getState/setState 入口） */
export function useEditorInstance(): EditorStoreApi {
  return useEditorContext().store
}

export function useEditorAdapter(): DesignerAdapter {
  return useEditorContext().adapter
}

export function useEditorCapabilities(): DesignerCapabilities {
  return useEditorContext().capabilities
}

/** 调色板 kind 白名单（未配置＝不限制） */
export function usePaletteKinds(): Set<string> | null {
  const { paletteKinds } = useEditorContext()
  return useMemo(() => (paletteKinds ? new Set(paletteKinds) : null), [paletteKinds])
}

/** 外壳注入槽（纯嵌入模式＝undefined，扩展区不渲染） */
export function useEditorShell(): EditorShellSlots | undefined {
  return useEditorContext().shell
}

/** 任一编辑能力开启＝进入写路径（组件按钮显隐与 store.mutate 咽喉同源） */
export function useCanEdit(): boolean {
  const caps = useEditorCapabilities()
  return hasEditCapability(caps)
}
