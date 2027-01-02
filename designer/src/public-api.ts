/** procedo designer 公开 API（批 3 冻结面；.es.d.ts 由本文件经 dts-bundle-generator 生成）。
 *
 * 本文件是**纯类型入口**：不 import 任何运行时模块（除类型），保证生成的单一
 * 声明文件自包含（外部仅引用 react 类型，不泄漏内部 store / zustand / @xyflow /
 * `@/` 别名）。运行时导出面在 embed.tsx / FlowEditor.tsx / core/exports.ts——
 * publicApiSurface.test.ts 守卫「运行时导出与这里的声明同形」。
 */

import type {
  CapabilityOverrides,
  DesignerAdapter,
  DesignerCapabilities,
  DesignerHandle,
  FlowEditorProps,
  MountOptions,
} from './core/contract'
import type { ForwardRefExoticComponent, RefAttributes } from 'react'
import type { DraftDiffSummary } from './core/diffSpecs'
import type { Spec } from './types'

// ── 挂载与组件 ──────────────────────────────────────────────

/** 单一公开挂载入口（旧三行用法兼容；spec/defaultSpec 用法见 MountOptions） */
declare function mountProcedoDesigner(el: HTMLElement | string, opts?: MountOptions): DesignerHandle

/** React 宿主直接使用的组件形态（与 mountProcedoDesigner 同一核心与默认规则） */
declare const FlowEditor: ForwardRefExoticComponent<FlowEditorProps & RefAttributes<DesignerHandle>>

/** 模式配置单例（embed 用法共享；每次调用从缺省值复位） */
declare function configureDesigner(
  opts?: { apiBase?: string; mode?: 'edit' | 'readonly'; definitionCode?: string | null },
): void

// ── 能力表函数（拍板 5） ────────────────────────────────────

declare function fullCapabilities(): DesignerCapabilities
declare function readonlyCapabilities(): DesignerCapabilities
declare function capabilitiesForMode(mode: 'edit' | 'readonly'): DesignerCapabilities
declare function hasEditCapability(caps: DesignerCapabilities): boolean
declare function mergeCapabilities(
  base: DesignerCapabilities,
  overrides?: CapabilityOverrides,
): DesignerCapabilities

/** 纯内存 adapter：全部方法缺席——引擎能力显式降级（纯 spec 预览模式用） */
declare function createMemoryDesignerAdapter(): DesignerAdapter

// ── 候选稿结构对比（纯函数，前端本地计算） ────────────────────

declare function diffSpecs(base: Spec | null, next: Spec): DraftDiffSummary

export {
  mountProcedoDesigner,
  FlowEditor,
  configureDesigner,
  fullCapabilities,
  readonlyCapabilities,
  capabilitiesForMode,
  hasEditCapability,
  mergeCapabilities,
  createMemoryDesignerAdapter,
  diffSpecs,
}
export type {
  CapabilityOverrides,
  DesignerAdapter,
  DesignerCapabilities,
  DesignerHandle,
  EditorShellSlots,
  FieldOverride,
  FieldOverrideMap,
  FlowEditorProps,
  MountOptions,
  NodeDecoration,
  NodeDecorationMap,
  NodePanelProps,
  OnSpecChange,
  PaletteKinds,
  PropertySectionExtension,
  PublishOptions,
  SectionPlacement,
  SimulateInput,
  SpecChangeMeta,
  SpecChangeSource,
  VersionSummary,
} from './core/contract'
export type { DraftDiffEntry, DraftDiffSummary } from './core/exports'
export type {
  ProcessVariable,
  SequenceFlow,
  Spec,
  SpecNode,
  ValidateIssue,
} from './types'
