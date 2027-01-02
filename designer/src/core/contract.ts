/** Designer 公开契约（批 0 冻结；framework 化拍板 2027-01-02）。
 *
 * 本文件是流程编辑器核心对宿主的全部类型面：adapter / capabilities / 扩展点 /
 * 装饰 / 受控 spec 回调。只放类型与纯函数，禁止 import 任何运行时单例
 * （守卫见 coreBoundary.test.ts）——宿主拿到的类型必须自洽，不把内部
 * store/config 泄漏进公开签名。
 *
 * 分层规则：core/ 组件可以 import 本文件；本文件不 import core/ 其它模块
 * （只 import ../types 的引擎同构类型）。
 */

import type { ComponentType, ReactNode } from 'react'
import type {
  Catalog,
  DefinitionDetail,
  DefinitionFile,
  DefinitionSummary,
  DiffResult,
  DirectorySummary,
  DryRunResult,
  NodeKindMeta,
  PublishResult,
  RuntimeInfo,
  SimulationReport,
  Spec,
  SpecNode,
  ValidateIssue,
  VerdictPreview,
} from '../types'

/* ── 挂载模式（config.ts 兼容引用此定义） ─────────────────────── */

export type DesignerMode = 'edit' | 'readonly'

/* ── 平铺能力开关（拍板 5：无角色预设） ───────────────────────── */

/** 平铺技术开关：编辑态默认全开（fullCapabilities），readonly 总开关关闭全部写类项。
 *  只管 UI 与前端 store 写守卫；真实安全由宿主后端/网关鉴权保证。 */
export type DesignerCapabilities = {
  /** 增删节点、连线、改接端点、移动节点改布局 */
  editTopology: boolean
  /** 编辑节点名称、取人、超时与 Schema 属性 */
  editNodeProperties: boolean
  /** 编辑连线条件、默认边、出错边 */
  editEdgeConditions: boolean
  /** 编辑流程变量与入参契约 */
  editVariables: boolean
  /** 编辑流程级设置（名称、deadline、消息启动、响应契约等） */
  editFlowSettings: boolean
  /** 编辑并应用 Spec JSON Tab */
  editRawJson: boolean
  /** 调用 adapter.saveDraft（含快捷键保存） */
  saveDraft: boolean
  /** 进入发布预检/确认与调用 adapter.publish */
  publish: boolean
  /** dry-run / simulate / scenario 试运行 */
  simulate: boolean
  /** 查看版本列表 */
  viewVersions: boolean
  /** 查看 diff 面板 */
  viewDiff: boolean
}

const CAPABILITY_KEYS = [
  'editTopology',
  'editNodeProperties',
  'editEdgeConditions',
  'editVariables',
  'editFlowSettings',
  'editRawJson',
  'saveDraft',
  'publish',
  'simulate',
  'viewVersions',
  'viewDiff',
] as const satisfies readonly (keyof DesignerCapabilities)[]

/** 编辑态默认全开（拍板 5：显式进入编辑用法时给全量技术特性） */
export function fullCapabilities(): DesignerCapabilities {
  return Object.fromEntries(CAPABILITY_KEYS.map((k) => [k, true])) as DesignerCapabilities
}

/** 只读总开关：全部关闭（旧 mode: 'readonly' 的缺省安全面） */
export function readonlyCapabilities(): DesignerCapabilities {
  return Object.fromEntries(CAPABILITY_KEYS.map((k) => [k, false])) as DesignerCapabilities
}

/** 旧 mode 参数 → 能力集合的兼容映射（旧入口缺省仍 readonly） */
export function capabilitiesForMode(mode: DesignerMode): DesignerCapabilities {
  return mode === 'edit' ? fullCapabilities() : readonlyCapabilities()
}

/** 任一编辑能力开启＝进入写路径（mutate 咽喉与按钮显隐共用这一判据） */
export function hasEditCapability(caps: DesignerCapabilities): boolean {
  return (
    caps.editTopology ||
    caps.editNodeProperties ||
    caps.editEdgeConditions ||
    caps.editVariables ||
    caps.editFlowSettings ||
    caps.editRawJson ||
    caps.saveDraft ||
    caps.publish
  )
}

/** Partial 覆盖：宿主逐项覆盖默认全量（MountOptions.capabilities 的入参形状） */
export type CapabilityOverrides = Partial<DesignerCapabilities>

export function mergeCapabilities(base: DesignerCapabilities, overrides?: CapabilityOverrides): DesignerCapabilities {
  return { ...base, ...overrides }
}

/** 调色板 kind 过滤（通用展示过滤，无角色含义；与后端 ui.palette 叠加生效） */
export type PaletteKinds = string[]

/* ── DesignerAdapter（拍板 2：核心只调注入的 adapter） ──────────── */

export type SimulateInput = {
  variables?: Record<string, unknown>
  /** 模拟控制面：decisions / stubs / waits / clock（语义与引擎一致） */
  controls?: Record<string, unknown>
  start_user?: string
}

export type PublishOptions = {
  /** 发布归因操作人；受信部署中宿主网关应以服务端会话身份为准 */
  published_by?: string
}

export type FormulaPreviewResult = { ok: boolean; result?: unknown; error?: string }

export type ScenarioDetail = { file: string; name: string; script: Record<string, unknown> }

export type ScenarioRunReport = {
  scenario: string
  instance_id: string
  final_state: string
  ok: boolean
  steps: { index: number; kind: string; node?: string; action?: string; detail?: unknown }[]
  assertions: {
    type: string
    ok: boolean
    actual: unknown
    expected: Record<string, unknown>
    message: string
  }[]
  coverage: {
    nodes?: { covered: string[]; missing: string[]; total: number }
    edges?: { covered: string[]; missing: string[]; total: number }
  }
  notes: string[]
  advanced_minutes: number
}

/** 版本列表项（GET .../versions 行形状，与后端同构） */
export type VersionSummary = {
  major: number
  revision: number
  breaking: boolean
  published_at: string | null
  published_by: string | null
  [key: string]: unknown
}

/**
 * 引擎与传输能力的注入口。全部方法可选——方法缺失＝当前环境未接入该能力，
 * UI 显式置灰并说明原因，绝不假绿。核心所有 validate/diff/verdict/simulate
 * 都显式接收当前内存 spec，不隐式回退服务端旧稿。
 */
export interface DesignerAdapter {
  // 元数据与环境
  listNodeKinds?(): Promise<NodeKindMeta[]>
  getCatalog?(): Promise<Catalog>
  listHandlers?(): Promise<string[]>
  directorySummary?(): Promise<DirectorySummary>
  describeEnvironment?(): Promise<RuntimeInfo>
  previewFormula?(formula: string, variables: Record<string, unknown>): Promise<FormulaPreviewResult>

  // 引擎计算 / 校验（显式接收当前内存 spec）
  validate?(spec: Spec, opts?: { deploy?: boolean }): Promise<{ ok: boolean; issues: ValidateIssue[] }>
  verdict?(spec: Spec): Promise<VerdictPreview>
  dryRun?(
    spec: Spec,
    variables: Record<string, unknown>,
    assumptions?: Record<string, string>,
  ): Promise<DryRunResult>
  simulate?(spec: Spec, input: SimulateInput): Promise<SimulationReport>

  // 对比与版本
  diffWithPublished?(spec: Spec): Promise<DiffResult>
  listVersions?(code: string): Promise<VersionSummary[]>
  getVersion?(code: string, major: number, revision?: number): Promise<Spec>
  /** 取定义（草稿或已发布版）；readonly 打开按 published 取，不偷换版本 */
  loadDefinition?(code: string, opts?: { published?: boolean }): Promise<DefinitionDetail>

  // 定义集合与文件面（工作台外壳/管理壳用；纯内存模式可不实现）
  listDefinitions?(): Promise<DefinitionSummary[]>
  listFiles?(): Promise<{ dir: string; files: DefinitionFile[] }>
  getFile?(fileName: string): Promise<{ file: string; spec: Spec; dir: string }>
  saveFile?(fileName: string, spec: Spec): Promise<{ file: string; code: string; issues: ValidateIssue[] }>

  // 草稿与发布（持久化目标由 adapter 实现决定并自行声明副作用）
  saveDraft?(code: string, spec: Spec): Promise<{ code: string; version: number; status: string }>
  publish?(spec: Spec, opts?: PublishOptions): Promise<PublishResult>

  // 场景回归
  getScenario?(code: string): Promise<ScenarioDetail>
  runScenario?(code: string, script: Record<string, unknown>, spec?: Spec): Promise<ScenarioRunReport>
}

/* ── 受控 spec 往返（4.4 同步协议的类型面） ─────────────────────── */

export type SpecChangeSource = 'canvas' | 'json' | 'extension'

export type SpecChangeMeta = { source: SpecChangeSource; editSeq: number }

export type OnSpecChange = (next: Spec, meta: SpecChangeMeta) => void

/* ── 命令式句柄（mountProcedoDesigner 返回） ─────────────────────── */

export type DesignerHandle = {
  getSpec: () => Spec | null
  /** 外部整份替换：重置撤销基线，不触发 onSpecChange */
  setSpec: (next: Spec) => void
  focusNode: (code: string) => void
  unmount: () => void
}

/* ── 实例级扩展点（批 3 落地实现；类型先行冻结） ────────────────── */

/** 扩展属性面板收到的 props。readOnly 由核心按 capabilities 算好。 */
export interface NodePanelProps {
  node: SpecNode
  spec: Spec
  readOnly: boolean
  /** 对当前节点 properties 做一层浅合并；值严格为 undefined 的键从结果删除 */
  updateProperties: (patch: Record<string, unknown>) => void
  updateNode: (patch: Partial<SpecNode>) => void
}

/** SchemaForm 字段控件覆盖（键为字段点路径，与 SchemaForm basePath/labels 规则一致：
 *  顶层如 `process_code`，嵌套对象如 `timeout.action`，数组条目如 `deadlines[].rule`） */
export type FieldOverride = (ctx: { value: unknown; onChange: (v: unknown) => void }) => ReactNode

export type FieldOverrideMap = Record<string, FieldOverride>

export type SectionPlacement = 'beforeBuiltin' | 'afterBuiltin'

/**
 * 实例级扩展面板。component 必须是组件类型（核心以 <Ext /> 渲染并按
 * `${id}:${node.code}` 给 key），不收裸 render(ctx) 函数——独立 hooks 边界，
 * 切换节点不残留上一节点的组件状态。
 */
export interface PropertySectionExtension {
  /** 建议带业务命名空间，如 'acme.data-permission'；同页重复 id 直接抛错 */
  id: string
  title: string
  /** 匹配的节点 kind；缺省＝全部 kind */
  nodeKinds?: string[]
  when?: (ctx: Pick<NodePanelProps, 'node' | 'spec'>) => boolean
  placement?: SectionPlacement
  component: ComponentType<NodePanelProps>
}

/* ── 只读进度装饰（批 4 落地；类型先行冻结；纯视觉无业务语义） ──── */

export type NodeDecoration = {
  tone?: 'active' | 'done' | 'muted' | 'danger' | 'info'
  /** 角标文字（如票数 2/3）；一个节点可叠加多条 */
  badge?: string
  tooltip?: string
}

export type NodeDecorationMap = Record<string, NodeDecoration[]>

/* ── 前端候选稿结构对比（纯函数，随核心导出；见 diffSpecs.ts） ──── */

/* ── 挂载与组件 props（外壳 embed.tsx / FlowEditor.tsx 的类型单源） ── */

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

export type MountOptions = {
  /** 引擎 API 前缀 = `/api` 之前的前缀（同域根路径留空；挂子路径如 '/designer'） */
  apiBase?: string
  /** edit(开发态全功能) | readonly(缺省,审计面:画布只读+无编辑动作) */
  mode?: DesignerMode
  /** 深链定义 code:挂载后直接打开(缺省=定义列表) */
  definitionCode?: string | null
  /** 受控：权威 spec 在宿主（与 defaultSpec 互斥） */
  spec?: Spec
  /** 非受控：初始图纸（DesignerHandle.setSpec 整份替换） */
  defaultSpec?: Spec
  /** 受控回吐（与 spec 成对；同引用/同内容回传被回声抑制） */
  onSpecChange?: OnSpecChange
  /** 能力注入口；缺省按 apiBase 构造 HTTP adapter，两者皆缺＝纯内存模式 */
  adapter?: DesignerAdapter
  /** 平铺能力覆盖（拍板 5；旧 mode 参数映射为对应能力集合） */
  capabilities?: CapabilityOverrides
  /** 调色板 kind 白名单（纯展示过滤，无角色含义） */
  paletteKinds?: PaletteKinds
  /** 外壳注入槽 */
  shell?: EditorShellSlots
  /** 实例级节点面板扩展（数组须唯一 id；Record 键即 id） */
  extensions?: PropertySectionExtension[] | Record<string, PropertySectionExtension>
  /** SchemaForm 字段控件覆盖（点路径对齐 basePath/labels，如 process_code、timeout.action） */
  fieldOverrides?: FieldOverrideMap
  /** 只读进度装饰（批 4；纯视觉：tone/角标/tooltip，宿主映射器产出，核心不推断业务进度；
   *  未知节点 code 安全忽略） */
  nodeDecorations?: NodeDecorationMap
}

export type FlowEditorProps = MountOptions
