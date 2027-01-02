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
  EditorShellSlots,
  FieldOverrideMap,
  NodeDecorationMap,
  PaletteKinds,
  PropertySectionExtension,
} from './contract'
import { hasEditCapability } from './contract'

export type { EditorShellSlots } from './contract'
import type { EditorStore, EditorStoreApi } from './editorStore'

export type EditorContextValue = {
  store: EditorStoreApi
  adapter: DesignerAdapter
  capabilities: DesignerCapabilities
  paletteKinds?: PaletteKinds
  shell?: EditorShellSlots
  /** 实例级扩展面板（已归一化、id 已去重） */
  extensions?: PropertySectionExtension[]
  /** SchemaForm 字段控件覆盖（宿主优先于内置） */
  fieldOverrides?: FieldOverrideMap
  /** 只读进度装饰（纯视觉；宿主映射器产出） */
  nodeDecorations?: NodeDecorationMap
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

/** 实例级扩展面板清单（已归一化） */
export function useExtensions(): PropertySectionExtension[] {
  return useEditorContext().extensions ?? []
}

/** SchemaForm 字段控件覆盖（宿主优先于内置） */
export function useFieldOverrides(): FieldOverrideMap | undefined {
  return useEditorContext().fieldOverrides
}

/** 只读进度装饰（纯视觉） */
export function useNodeDecorations(): NodeDecorationMap | undefined {
  return useEditorContext().nodeDecorations
}

/** 任一编辑能力开启＝进入写路径（组件按钮显隐与 store.mutate 咽喉同源） */
export function useCanEdit(): boolean {
  const caps = useEditorCapabilities()
  return hasEditCapability(caps)
}
