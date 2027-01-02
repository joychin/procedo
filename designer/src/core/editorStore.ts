/** 流程编辑器实例 store 工厂（framework 化拍板 1/2/3：每挂载一份，状态按实例隔离）。
 *
 * 与旧 store.ts（模块级单例）的关键差异：
 * - createEditorStore(config) 每次调用产出独立实例（zustand vanilla store），
 *   同页可挂多个编辑器互不串状态；组件经 EditorContext 取当前实例。
 * - 引擎/传输面只走注入的 DesignerAdapter，不 import api.ts / designerConfig；
 *   方法缺失＝能力未接入，动作显式说明而不是假成功。
 * - 受控 spec 往返协议（4.4）：mutate 单写主 → editSeq+1 → onSpecChange；
 *   外部回传经 notifyControlledSpec 做回声抑制（引用或内容相等＝基线对齐，
 *   不重放 store、不碰撤销栈）；真正的外部替换（setSpecExternal）整份替换、
 *   重置撤销栈、不回调——彻底修掉旧 applySpecJson 用 Object.assign 合并导致
 *   「删掉的顶层键残留」的缺陷（整份替换语义，见回归测试）。
 * - readonly 不再看全局 config：由平铺 DesignerCapabilities 驱动（拍板 5）。
 */

import { createStore, type StoreApi } from 'zustand/vanilla'
import type {
  DesignerAdapter,
  DesignerCapabilities,
  OnSpecChange,
  SpecChangeSource,
} from './contract'
import { hasEditCapability } from './contract'
import {
  ensureLayout,
  inferAdvancePolicies,
  layoutSpec,
  singletonLabel,
  singletonLast,
  singletonTaken,
  specJsonEqual,
  emptySpec,
} from './specIO'
import type {
  DefinitionFile,
  DefinitionSource,
  DefinitionSummary,
  DiffResult,
  DryRunResult,
  NodeKindMeta,
  RuntimeInfo,
  Spec,
  ValidateIssue,
  VerdictPreview,
} from '../types'

/** 画布选区（store.ts 迁移；adapter.ts 另有同形类型供元素适配用） */
export type Selection = { type: 'node' | 'edge'; id: string } | null
export type RightTab = 'props' | 'json' | 'issues'
export type SaveState = 'idle' | 'saving' | 'saved' | 'error'

const AUTOVALIDATE_DELAY = 500
const HISTORY_LIMIT = 50

export type SelectionState = Selection
export type RightTabState = RightTab
export type SaveStateValue = SaveState

export type EditorState = {
  capabilities: DesignerCapabilities
  meta: NodeKindMeta[]
  metaByKind: Record<string, NodeKindMeta>
  listing: DefinitionSummary[]
  listingLoading: boolean
  /** 后端不可达等加载失败（review P1-4）：修前静默吞错呈现成业务空态还引导新建 */
  listingError: string | null
  /** 运行形态：files=开发形态（列表/保存走目录里的 JSON）；db=托管/演示 */
  runtime: RuntimeInfo
  /** 只读审计面正在看最新发布版（readonly 且存在发布版本时为 true） */
  viewingPublished: boolean
  /** 文件模式的目录清单（db 模式下恒为空） */
  files: DefinitionFile[]
  defInfo: {
    code: string
    name: string
    draftVersion: number | null
    publishedVersion: number | null
    /** 当前打开的来源：file=目录里的 JSON；db=数据库定义；local=浏览器本地文件；memory=受控/非受控注入（宿主持有） */
    source: DefinitionSource | 'memory'
    /** 文件名（source=file 时保存写回它） */
    fileName: string | null
  } | null
  spec: Spec | null
  selection: Selection
  issues: ValidateIssue[]
  rightTab: RightTab
  saveState: SaveState
  /** 草稿有未保存变更(手动保存模式,无自动保存) */
  dirty: boolean
  toast: string | null
  pendingConnect: string | null
  publishOpen: boolean
  publishDiff: DiffResult | null
  publishDiffLoading: boolean
  dryRunOpen: boolean
  dryRun: DryRunResult | null
  /** 面板拖拽会话:非空 = 正在从调色板拖出一个节点(指针驱动,不走 HTML5 原生拖拽) */
  paletteDrag: { kind: string; defaults: Record<string, unknown>; label: string } | null
  /** 连线拖到空白处弹出的快捷新建菜单(记录落点与来源节点;bx/bw=画布横向范围,用于菜单折返定位) */
  connectMenu: {
    sx: number; sy: number; fx: number; fy: number; source: string; bx: number; bw: number
  } | null
  /** 右键菜单:节点/连线各一组动作,坐标为视口固定定位 */
  ctxMenu: { x: number; y: number; kind: 'node' | 'edge'; id: string } | null
  past: string[]
  future: string[]
  /** 受控协议：内部编辑序号（每次 emit +1）与最近一次吐出的对象 */
  editSeq: number
  lastEmitted: { spec: Spec; seq: number } | null
}

export type EditorActions = {
  /** 环境引导：节点 kind 元数据 + 运行形态（adapter 缺方法时按未接入降级） */
  bootstrap: () => Promise<void>
  refreshListing: () => Promise<void>
  /** 打开目录里的定义文件（文件模式）；与 openDefinition 同一画布，只换数据源 */
  openFile: (fileName: string) => Promise<void>
  /** 打开浏览器里的本地 JSON（未入库会话：可编辑可模拟，不可对比线上版） */
  openLocalSpec: (spec: Spec, fileName: string | null) => void
  /** 外部整份替换（DesignerHandle.setSpec / 受控 prop / 候选稿「采用」共用）：
   *  重置撤销基线、不触发 onSpecChange、修掉 Object.assign 残留键缺陷 */
  setSpecExternal: (next: Spec, opts?: { defInfo?: EditorState['defInfo'] }) => void
  /** 受控回灌：外层把 onSpecChange 吐出的 spec 传回时做回声抑制；
   *  内容真正变化才按外部替换处理（宿主改了受控值） */
  notifyControlledSpec: (candidate: Spec) => void
  /** 新建文件模式定义：写一个只含 start→end 的新 JSON 到目录 */
  createFile: (code: string, name: string) => Promise<void>
  /** 导出当前图纸为 JSON 文件（下载）；默认剔除 layout */
  exportSpec: (opts?: { source?: 'current' | 'published'; keepLayout?: boolean }) => Promise<void>
  /** 版本判定预演（只读）：下一版号 / 破坏性规则 / 幂等去重 */
  loadVerdict: () => Promise<VerdictPreview | null>
  openDefinition: (code: string) => Promise<void>
  createDefinition: (code: string, name: string) => Promise<void>
  closeDefinition: () => void
  /** 所有写路径的唯一入口:structuredClone 后应用变更,历史/脏标记/校验/emit 自动跟上 */
  mutate: (
    fn: (draft: Spec) => void,
    opts?: { history?: boolean; keepDryRun?: boolean; source?: SpecChangeSource },
  ) => void
  addNode: (kind: string, defaults: Record<string, unknown>, pos?: { x: number; y: number }) => void
  /** 把新节点插到一条已有连线中间:原线替换为 source→新节点→target,条件/默认标记随前段走 */
  insertNodeOnFlow: (
    kind: string, defaults: Record<string, unknown>, pos: { x: number; y: number }, source: string, target: string,
  ) => void
  /** 在 pos 处新建节点并立即连一条 source→新节点 的边(连线拖到空白的快捷新建) */
  addNodeAndConnect: (kind: string, defaults: Record<string, unknown>, pos: { x: number; y: number }, source: string) => void
  connect: (source: string, target: string) => void
  reconnectFlow: (oldSource: string, oldTarget: string, source: string, target: string) => void
  setPendingConnect: (code: string | null) => void
  startPaletteDrag: (item: { kind: string; defaults: Record<string, unknown>; label: string }) => void
  cancelPaletteDrag: () => void
  openConnectMenu: (m: { sx: number; sy: number; fx: number; fy: number; source: string; bx: number; bw: number }) => void
  closeConnectMenu: () => void
  openContextMenu: (m: { x: number; y: number; kind: 'node' | 'edge'; id: string }) => void
  closeContextMenu: () => void
  /** 复制节点:克隆 kind 与全部字段,code 自动顺延,落点右下偏移,选中新节点 */
  duplicateNode: (code: string) => void
  /** 默认边切换:同源互斥;设为默认时清掉自身的条件(默认边不挂条件) */
  toggleDefaultEdge: (source: string, target: string) => void
  select: (sel: Selection) => void
  /** 程序化聚焦某节点（DesignerHandle.focusNode）：选中外，面板跟上 */
  focusNode: (code: string) => void
  deleteSelection: () => void
  setNodePos: (code: string, x: number, y: number) => void
  setRightTab: (tab: RightTab) => void
  /** JSON Tab 整份替换语义（一次应用 = 一条撤销记录；非法中间态不进 store） */
  applySpecJson: (json: string) => boolean
  validateNow: (deploy?: boolean) => Promise<void>
  saveNow: () => Promise<boolean>
  publish: () => Promise<void>
  setPublishOpen: (open: boolean) => void
  loadPublishDiff: () => Promise<void>
  openDryRun: () => void
  closeDryRun: () => void
  runDryRun: (variables: Record<string, unknown>, assumptions?: Record<string, string>) => Promise<boolean>
  relayout: () => void
  undo: () => void
  redo: () => void
  showToast: (msg: string) => void
}

export type EditorStore = EditorState & EditorActions
export type EditorStoreApi = StoreApi<EditorStore>

export type EditorStoreConfig = {
  adapter: DesignerAdapter
  capabilities: DesignerCapabilities
  /** 受控回灌出口；非受控（defaultSpec / 打开定义）不传即纯内部编辑 */
  onSpecChange?: OnSpecChange
  /** 非受控初始图纸（defaultSpec）；受控用法经 notifyControlledSpec 进来 */
  defaultSpec?: Spec | null
}

export function createEditorStore(config: EditorStoreConfig): EditorStoreApi {
  let validateTimer: ReturnType<typeof setTimeout> | null = null
  let toastTimer: ReturnType<typeof setTimeout> | null = null

  const initialState: EditorState = {
    capabilities: config.capabilities,
    meta: [],
    metaByKind: {},
    listing: [],
    listingLoading: true,
    listingError: null,
    viewingPublished: false,
    runtime: { source: 'db', definitions_dir: null, session_ephemeral: true, vocabulary_source: '', vocabulary_functions: [] },
    files: [],
    defInfo: null,
    spec: null,
    selection: null,
    issues: [],
    rightTab: 'props',
    saveState: 'idle',
    dirty: false,
    toast: null,
    pendingConnect: null,
    publishOpen: false,
    publishDiff: null,
    publishDiffLoading: false,
    dryRunOpen: false,
    dryRun: null,
    paletteDrag: null,
    connectMenu: null,
    ctxMenu: null,
    past: [],
    future: [],
    editSeq: 0,
    lastEmitted: null,
  }

  const canEdit = (state: EditorState) => hasEditCapability(state.capabilities)

  const store = createStore<EditorStore>()((set, get) => {
    /** 外部整份替换的共用实现：重置撤销栈、不 emit、按需重开校验。
     *  spec 直入模式未显式给 defInfo 时自动补齐 source='memory' 元信息（否则顶栏不渲染、发布早退）。 */
    const applyExternal = (next: Spec, opts?: { defInfo?: EditorState['defInfo'] }) => {
      const spec = ensureLayout(structuredClone(next))
      const current = get().defInfo
      const fallbackInfo: EditorState['defInfo'] =
        opts?.defInfo !== undefined
          ? opts.defInfo
          : current
            ? current.source === 'memory'
              ? { ...current, code: spec.code, name: spec.name || spec.code }
              : current
            : {
                code: spec.code,
                name: spec.name || spec.code,
                draftVersion: null,
                publishedVersion: null,
                source: 'memory',
                fileName: null,
              }
      set({
        spec,
        past: [],
        future: [],
        dirty: false,
        dryRun: null,
        defInfo: fallbackInfo,
      })
      scheduleValidate(get)
    }

    /** 文件形态下列的是目录里的 JSON——它才是开发态的事实源；
     *  数据库定义列表在那种形态下已不是「开发者看见的流程集合」。
     *  两类 listing 能力都未接入（纯内存模式）＝保持空清单不报错。 */
    const reloadListing = async () => {
      const { adapter } = config
      set({ listingLoading: true, listingError: null })
      try {
        const runtime = get().runtime
        if (runtime.source === 'files') {
          if (!adapter.listFiles) {
            set({ listing: [], files: [], listingLoading: false })
            return
          }
          const payload = await adapter.listFiles()
          set({
            files: payload.files,
            listing: payload.files
              .filter((item) => item.code)
              .map((item) => ({
                code: item.code!,
                name: item.name,
                draft_version: null,
                published_version: null,
                updated_at: item.updated_at,
              })),
            listingLoading: false,
          })
          return
        }
        if (!adapter.listDefinitions) {
          set({ files: [], listing: [], listingLoading: false })
          return
        }
        set({ files: [], listing: await adapter.listDefinitions(), listingLoading: false })
      } catch (error) {
        // 失败≠空态（review P1-4）：修前静默吞错、列表呈现「还没有流程定义」
        // 引导用户去新建——后端不可达被伪装成业务空态
        set({ listingLoading: false, listingError: String(error) })
      }
    }

    return {
    ...initialState,
    ...(config.defaultSpec
      ? {
          spec: ensureLayout(structuredClone(config.defaultSpec)),
          defInfo: {
            code: config.defaultSpec.code,
            name: config.defaultSpec.name || config.defaultSpec.code,
            draftVersion: null,
            publishedVersion: null,
            source: 'memory' as const,
            fileName: null,
          },
        }
      : {}),

    async bootstrap() {
      const { adapter } = config
      if (!adapter.listNodeKinds && !adapter.describeEnvironment) return
      try {
        const [meta, runtime] = await Promise.all([
          adapter.listNodeKinds?.() ?? Promise.resolve([]),
          adapter.describeEnvironment?.() ??
            Promise.resolve(initialState.runtime),
        ])
        const metaByKind = Object.fromEntries(meta.map((m) => [m.kind, m]))
        set({ meta, metaByKind, runtime })
      } catch (error) {
        // nodeKinds 挂（后端不可达/CORS）修前是 unhandled rejection——列表页永久「加载中」
        set({ listingError: String(error) })
        return
      }
      await reloadListing()
    },

    async refreshListing() {
      await reloadListing()
    },

    async openDefinition(code) {
      const adapter = config.adapter
      if (!adapter.loadDefinition) {
        get().showToast('当前环境未接入定义加载能力')
        return
      }
      // 只读审计面看最新发布版（产品口径：审计的是线上真相；无已发布版回退草稿）
      let detail = await adapter.loadDefinition(code)
      let viewingPublished = false
      if (!canEdit(get())) {
        try {
          detail = await adapter.loadDefinition(code, { published: true })
          viewingPublished = true
        } catch {
          // 从未发布过：回退草稿内容（顶栏会标「未发布」）
        }
      }
      const spec = ensureLayout(detail.spec)
      set({
        defInfo: {
          code: detail.code,
          name: detail.name || spec.name,
          draftVersion: detail.draft_version,
          publishedVersion: detail.published_version,
          source: 'db',
          fileName: null,
        },
        spec,
        selection: null,
        issues: [],
        past: [],
        future: [],
        saveState: 'idle',
        dirty: false,
        pendingConnect: null,
        viewingPublished,
        lastEmitted: null,
      })
      await get().validateNow()
    },

    async openFile(fileName) {
      const adapter = config.adapter
      if (!adapter.getFile) {
        get().showToast('当前环境未接入文件面能力')
        return
      }
      const payload = await adapter.getFile(fileName)
      const spec = ensureLayout(payload.spec)
      // 文件模式下顺带查同一 code 的已发布版本：有基线才能做 diff 与版本判定预演
      let publishedVersion: number | null = null
      let draftVersion: number | null = null
      if (adapter.loadDefinition) {
        try {
          const detail = await adapter.loadDefinition(payload.spec.code)
          publishedVersion = detail.published_version
          draftVersion = detail.draft_version
        } catch {
          // 未入库的新文件：比对能力缺失是正常状态，顶栏如实标注
        }
      }
      set({
        defInfo: {
          code: payload.spec.code,
          name: payload.spec.name || payload.spec.code,
          draftVersion,
          publishedVersion,
          source: 'file',
          fileName: payload.file,
        },
        spec,
        selection: null,
        issues: [],
        past: [],
        future: [],
        saveState: 'idle',
        dirty: false,
        pendingConnect: null,
        viewingPublished: false,
        lastEmitted: null,
      })
      await get().validateNow()
    },

    openLocalSpec(input, fileName) {
      const spec = ensureLayout(structuredClone(input))
      set({
        defInfo: {
          code: spec.code,
          name: spec.name || spec.code,
          draftVersion: null,
          publishedVersion: null,
          source: 'local',
          fileName,
        },
        spec,
        selection: null,
        issues: [],
        past: [],
        future: [],
        saveState: 'idle',
        dirty: false,
        pendingConnect: null,
        viewingPublished: false,
        lastEmitted: null,
      })
      scheduleValidate(get)
    },

    setSpecExternal(next, opts) {
      applyExternal(next, opts)
    },

    notifyControlledSpec(candidate) {
      const state = get()
      if (state.spec === candidate) return
      const emitted = state.lastEmitted
      if (emitted && (candidate === emitted.spec || specJsonEqual(candidate, emitted.spec))) {
        // 回声（引用或深拷贝传回）：只对齐基线，不重放 store、不碰撤销栈
        return
      }
      if (state.spec && specJsonEqual(candidate, state.spec)) return
      applyExternal(candidate)
    },

    async createFile(code, name) {
      const adapter = config.adapter
      if (!adapter.saveFile) {
        get().showToast('当前环境未接入文件面能力')
        return
      }
      await adapter.saveFile(`${code}.json`, ensureLayout(emptySpec(code, name)))
      await get().refreshListing()
      await get().openFile(`${code}.json`)
      get().showToast(`已创建 ${code}.json`)
    },

    async exportSpec(opts = {}) {
      const { adapter } = config
      const { spec, defInfo } = get()
      if (!defInfo) return
      const { source = 'current', keepLayout = false } = opts
      try {
        // 已发布版才是 git 对账的正确来源（drift 按发布内容哈希比对）
        const payload =
          source === 'published'
            ? adapter.loadDefinition
              ? await adapter.loadDefinition(defInfo.code, { published: true })
              : null
            : { spec: spec ?? undefined }
        if (!payload?.spec) return
        const out: Spec = structuredClone(payload.spec)
        if (!keepLayout) delete (out as { layout?: unknown }).layout
        const blob = new Blob([JSON.stringify(out, null, 2) + '\n'], {
          type: 'application/json',
        })
        const url = URL.createObjectURL(blob)
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.download = defInfo.fileName ?? `${defInfo.code}.json`
        anchor.click()
        URL.revokeObjectURL(url)
        get().showToast(`已导出 ${anchor.download}`)
      } catch (err) {
        get().showToast(`导出失败:${err instanceof Error ? err.message : String(err)}`)
      }
    },

    async loadVerdict() {
      const { spec, defInfo } = get()
      const adapter = config.adapter
      if (!spec || !defInfo || !adapter.verdict) return null
      try {
        return await adapter.verdict(spec)
      } catch {
        return null // 未入库的新定义没有基线，预演不适用
      }
    },

    async createDefinition(code, name) {
      const adapter = config.adapter
      if (!adapter.saveDraft) {
        get().showToast('当前环境未接入草稿能力')
        return
      }
      const saved = await adapter.saveDraft(code, ensureLayout(emptySpec(code, name)))
      await get().openDefinition(code)
      set({ defInfo: get().defInfo ? { ...get().defInfo!, draftVersion: saved.version } : null })
      get().showToast(`已创建「${name || code}」草稿 v${saved.version}`)
    },

    closeDefinition() {
      // 回到空态：清掉当前会话（未保存的内容由 dirty 提示拦，这里不强留）
      set({
        defInfo: null,
        spec: null,
        selection: null,
        pendingConnect: null,
        issues: [],
        past: [],
        future: [],
        dirty: false,
        saveState: 'idle',
        dryRun: null,
        lastEmitted: null,
      })
    },

    /** 所有写路径的唯一入口（4.4 单写主）。readonly（无任何编辑能力）直接早退。 */
    mutate(fn, opts = {}) {
      const state = get()
      if (!state.spec) return
      if (!canEdit(state)) return
      const { history = true, keepDryRun = false, source = 'canvas' } = opts
      const draft = structuredClone(state.spec)
      fn(draft)
      inferAdvancePolicies(draft)
      if (history) {
        set((s) => ({ past: [...s.past.slice(-49), JSON.stringify(s.spec)], future: [] }))
      }
      const editSeq = state.editSeq + 1
      const lastEmitted = { spec: draft, seq: editSeq }
      set(
        keepDryRun
          ? { spec: draft, dirty: true, editSeq, lastEmitted }
          : { spec: draft, dryRun: null, dirty: true, editSeq, lastEmitted },
      )
      config.onSpecChange?.(draft, { source, editSeq })
      scheduleValidate(get)
    },

    addNode(kind, defaults, pos) {
      const { spec, selection, metaByKind } = get()
      if (!spec) return
      if (singletonTaken(spec, metaByKind, kind)) {
        get().showToast(`「${singletonLabel(metaByKind, kind)}」只能有一个`)
        return
      }
      const code = nextCodeFor(spec, kind)
      // 放置位置:拖放落点 > 选中节点右侧 > 整体最右再往右一格
      let x: number, y: number
      if (pos) {
        x = pos.x; y = pos.y
      } else {
        const anchor = selection?.type === 'node' ? spec.layout[selection.id] : null
        const maxX = Math.max(120, ...spec.nodes.map((n) => spec.layout[n.code]?.x ?? 0))
        x = anchor ? anchor.x + 260 : maxX + 120
        y = anchor ? anchor.y : 200
      }
      get().mutate((draft) => {
        draft.nodes.push({ code, name: '', kind, ...defaults })
        draft.layout[code] = { x, y }
      })
      set({ selection: { type: 'node', id: code }, rightTab: 'props' })
    },

    insertNodeOnFlow(kind, defaults, pos, source, target) {
      const { spec, metaByKind } = get()
      if (!spec) return
      if (singletonTaken(spec, metaByKind, kind)) {
        get().showToast(`「${singletonLabel(metaByKind, kind)}」只能有一个`)
        return
      }
      const flow = spec.flows.find((f) => f.source === source && f.target === target)
      if (!flow) return
      const code = nextCodeFor(spec, kind)
      get().mutate((draft) => {
        draft.nodes.push({ code, name: '', kind, ...defaults })
        draft.layout[code] = { x: Math.round(pos.x), y: Math.round(pos.y) }
        draft.flows = draft.flows.flatMap((f) =>
          f.source === source && f.target === target
            ? [{ ...f, source: f.source, target: code }, { source: code, target: f.target }]
            : [f],
        )
      })
      set({ selection: { type: 'node', id: code }, rightTab: 'props' })
      get().showToast(`已把「${String(defaults.name ?? code)}」插入 ${source} → ${target}`)
    },

    addNodeAndConnect(kind, defaults, pos, source) {
      const { spec, metaByKind } = get()
      if (!spec) return
      if (!spec.nodes.some((n) => n.code === source)) return
      if (singletonTaken(spec, metaByKind, kind)) {
        get().showToast(`「${singletonLabel(metaByKind, kind)}」只能有一个`)
        return
      }
      const code = nextCodeFor(spec, kind)
      get().mutate((draft) => {
        draft.nodes.push({ code, name: '', kind, ...defaults })
        draft.layout[code] = { x: Math.round(pos.x), y: Math.round(pos.y) }
        draft.flows.push({ source, target: code })
      })
      set({ selection: { type: 'node', id: code }, rightTab: 'props' })
    },

    connect(source, target) {
      const { spec } = get()
      if (!spec) return
      if (source === target) {
        get().showToast('不能连接节点自身')
        return
      }
      if (spec.flows.some((f) => f.source === source && f.target === target)) {
        get().showToast('连线已存在')
        return
      }
      get().mutate((draft) => {
        draft.flows.push({ source, target })
      })
      const after = get().spec?.flows ?? []
      const unconditional = after.filter((f) => f.source === source && !f.condition && !f.is_default)
      if (unconditional.length >= 2) {
        get().showToast(`「${source}」的无条件出边已达 ${unconditional.length} 条：这些分支将同时进行`)
      }
      set({ selection: { type: 'edge', id: `${source}->${target}` }, pendingConnect: null, rightTab: 'props' })
    },

    setPendingConnect(code) {
      set({ pendingConnect: code })
    },

    startPaletteDrag(item) {
      set({ paletteDrag: item })
    },

    cancelPaletteDrag() {
      set({ paletteDrag: null })
    },

    openConnectMenu(m) {
      set({ connectMenu: m, pendingConnect: null })
    },

    closeConnectMenu() {
      set({ connectMenu: null })
    },

    openContextMenu(m) {
      set({ ctxMenu: m })
    },

    closeContextMenu() {
      set({ ctxMenu: null })
    },

    duplicateNode(code) {
      const { spec, metaByKind } = get()
      if (!spec) return
      const src = spec.nodes.find((n) => n.code === code)
      if (!src) return
      if (singletonTaken(spec, metaByKind, src.kind)) {
        get().showToast(`「${singletonLabel(metaByKind, src.kind)}」只能有一个`)
        return
      }
      const newCode = nextCodeFor(spec, src.kind)
      get().mutate((draft) => {
        const pos = draft.layout[code] ?? { x: 0, y: 0 }
        draft.nodes.push({ ...structuredClone(src), code: newCode, name: src.name ? `${src.name} 副本` : '' })
        draft.layout[newCode] = { x: pos.x + 40, y: pos.y + 64 }
      })
      set({ selection: { type: 'node', id: newCode }, rightTab: 'props' })
      get().showToast(`已复制为「${newCode}」— 连线请从出线口拖出`)
    },

    toggleDefaultEdge(source, target) {
      const { spec } = get()
      if (!spec) return
      const flow = spec.flows.find((f) => f.source === source && f.target === target)
      if (!flow) return
      const willBeDefault = !flow.is_default
      // 默认边只在条件分支路由被引擎消费;其他连线设了是死配置(与右键菜单守卫同源)
      if (willBeDefault && spec.nodes.find((n) => n.code === source)?.kind !== 'branch') {
        get().showToast('默认边仅对条件分支的出线有意义 — 已忽略')
        return
      }
      get().mutate((draft) => {
        for (const f of draft.flows) {
          if (f.source === source) f.is_default = false
        }
        const f = draft.flows.find((x) => x.source === source && x.target === target)
        if (!f) return
        if (willBeDefault) {
          f.is_default = true
          f.condition = null // 默认边不挂条件(引擎校验同款约束)
        } else {
          f.is_default = false
        }
      })
      get().showToast(willBeDefault ? `已设 ${source} 的默认边 → ${target}(原条件已清)` : '已取消默认边')
    },

    /** 拖动边的端点改道:替换 source/target(带自环/重复/存在性检查) */
    reconnectFlow(oldSource, oldTarget, source, target) {
      const { spec } = get()
      if (!spec) return
      if (source === target) {
        get().showToast('不能连接节点自身')
        return
      }
      const exists = spec.flows.some((f) => f.source === oldSource && f.target === oldTarget)
      if (!exists) return
      if (spec.flows.some((f) => f.source === source && f.target === target)) {
        get().showToast('连线已存在')
        return
      }
      get().mutate((draft) => {
        const flow = draft.flows.find((f) => f.source === oldSource && f.target === oldTarget)
        if (flow) {
          flow.source = source
          flow.target = target
        }
      })
      set({ selection: { type: 'edge', id: `${source}->${target}` }, pendingConnect: null, rightTab: 'props' })
    },

    select(sel) {
      set({ selection: sel, rightTab: sel ? (get().rightTab === 'issues' ? 'props' : get().rightTab) : get().rightTab })
      if (sel?.type === 'edge') set({ rightTab: 'props' })
    },

    focusNode(code) {
      const { spec } = get()
      if (!spec?.nodes.some((n) => n.code === code)) return
      set({ selection: { type: 'node', id: code }, rightTab: 'props' })
    },

    deleteSelection() {
      const { selection, spec, metaByKind } = get()
      if (!selection || !spec) return
      if (selection.type === 'node') {
        const node = spec.nodes.find((n) => n.code === selection.id)
        // 只拦「删掉最后一个单例节点」(如 start):流程必须有起点。多余实例
        // (旧数据/手工 JSON)必须放行——硬拦一切 start 会让两个起点互相锁死,
        // 校验报 ERROR 却在界面上无从修复。
        if (node && singletonLast(spec, metaByKind, node.kind)) {
          get().showToast(`「${singletonLabel(metaByKind, node.kind)}」必须保留一个`)
          return
        }
        get().mutate((draft) => {
          draft.nodes = draft.nodes.filter((n) => n.code !== selection.id)
          draft.flows = draft.flows.filter((f) => f.source !== selection.id && f.target !== selection.id)
          delete draft.layout[selection.id]
        })
      } else {
        const { source, target } = { source: selection.id.split('->')[0], target: selection.id.split('->')[1] }
        get().mutate((draft) => {
          draft.flows = draft.flows.filter((f) => !(f.source === source && f.target === target))
        })
      }
      set({ selection: null })
      get().showToast('已删除')
    },

    setNodePos(code, x, y) {
      // 一次拖动 = 一条撤销记录(拖乱可 Ctrl+Z 找回);纯布局变更不失效预演
      get().mutate(
        (draft) => {
          draft.layout[code] = { x, y }
        },
        { keepDryRun: true },
      )
    },

    setRightTab(tab) {
      set({ rightTab: tab })
    },

    applySpecJson(json) {
      const state = get()
      if (!state.spec) return false
      if (!state.capabilities.editRawJson) {
        get().showToast('当前环境未开放 Spec JSON 编辑')
        return false
      }
      try {
        const next = JSON.parse(json) as Spec
        if (!Array.isArray(next.nodes) || !Array.isArray(next.flows)) throw new Error('缺少 nodes / flows')
        if (state.defInfo) next.code = state.defInfo.code
        ensureLayout(next)
        // 整份替换 + 一条撤销记录（修掉 Object.assign 只增不删的残留键缺陷）；
        // emit source='json'（宿主受控层据此区分来源）
        const editSeq = state.editSeq + 1
        const lastEmitted = { spec: next, seq: editSeq }
        set((s) => ({
          spec: next,
          past: [...s.past.slice(-49), JSON.stringify(s.spec)],
          future: [],
          dirty: true,
          dryRun: null,
          editSeq,
          lastEmitted,
        }))
        config.onSpecChange?.(next, { source: 'json', editSeq })
        void get().validateNow()
        get().showToast('已应用 JSON — 画布已从 Spec 重绘')
        return true
      } catch (err) {
        get().showToast(`JSON 解析失败:${err instanceof Error ? err.message : String(err)}`)
        return false
      }
    },

    async validateNow(deploy = false) {
      const { spec } = get()
      const adapter = config.adapter
      if (!spec) return
      if (!adapter.validate) {
        set({ issues: [] })
        return
      }
      try {
        const result = await adapter.validate(spec, { deploy })
        set({ issues: result.issues })
      } catch (err) {
        set({ issues: [{ level: 'error', rule: 'spec.invalid', message: String(err), node: null, flow: null }] })
      }
    },

    async saveNow() {
      const { spec, defInfo, saveState, capabilities } = get()
      const adapter = config.adapter
      if (!spec || !defInfo) return false
      if (!capabilities.saveDraft) return false // 只读审计无保存路径（防快捷键绕过隐藏按钮）
      if (saveState === 'saving') return false // 在途防重（review P1-2）：Ctrl+S 绕过按钮 disabled，
      // 两次并发保存各携不同 spec，旧响应后到会把 dirty:false 写回——新改动静默丢失
      if (defInfo.source === 'memory') {
        // 内存/受控预览：改动已由 onSpecChange 交给宿主，不在保存/Ctrl+S 时意外下载文件
        set({ dirty: false })
        get().showToast('内存预览模式：改动已同步给宿主（如需落盘请点「导出」或让宿主接保存接口）')
        return true
      }
      if (defInfo.source === 'local') {
        // 浏览器本地打开文件：保存即导出下载
        await get().exportSpec()
        set({ dirty: false })
        return true
      }
      set({ saveState: 'saving' })
      try {
        if (defInfo.source === 'file' && defInfo.fileName) {
          if (!adapter.saveFile) throw new Error('当前环境未接入文件保存能力')
          // 文件事实源：写回 git 工作区里的那份 JSON（不是数据库草稿）
          await adapter.saveFile(defInfo.fileName, spec)
          set((s) => ({
            saveState: 'saved',
            dirty: false,
            defInfo: s.defInfo ? { ...s.defInfo, name: spec.name || s.defInfo.name } : null,
          }))
          // 列表页的卡片读的是目录清单（名字/更新时间都在文件里）——不刷会停在旧名
          await reloadListing()
          return true
        }
        if (!adapter.saveDraft) throw new Error('当前环境未接入草稿保存能力')
        const saved = await adapter.saveDraft(defInfo.code, spec)
        set((s) => ({
          saveState: 'saved',
          dirty: false,
          defInfo: s.defInfo ? { ...s.defInfo, draftVersion: saved.version, name: spec.name || s.defInfo.name } : null,
        }))
        return true
      } catch (err) {
        set({ saveState: 'error' })
        const payload = (err as { payload?: { issues?: unknown } }).payload
        if (payload && typeof payload === 'object' && Array.isArray(payload.issues)) {
          set({ issues: payload.issues as ValidateIssue[], rightTab: 'issues' })
          get().showToast('✕ 校验未通过，未写入文件 — 详见「校验」页')
        } else {
          get().showToast(`保存失败:${err instanceof Error ? err.message : String(err)}`)
        }
        return false
      }
    },

    async publish() {
      const { defInfo, spec, capabilities } = get()
      const adapter = config.adapter
      if (!defInfo || !spec) return
      if (!capabilities.publish || !adapter.publish) {
        get().showToast('当前环境未接入发布能力')
        return
      }
      try {
        // 契约：publish 收当前内存 spec（草稿直发由 adapter 实现决定如何持久化）
        const result = await adapter.publish(spec)
        set((s) => ({
          defInfo: s.defInfo ? { ...s.defInfo, publishedVersion: result.version, draftVersion: null } : null,
          publishOpen: false,
          dirty: false,
        }))
        await reloadListing()
        get().showToast(`✅ 已发布 v${result.version} — 运行中实例不受影响,新实例使用新版本`)
      } catch (err) {
        const payload = (err as { payload?: { issues?: unknown } }).payload
        if (payload && typeof payload === 'object' && Array.isArray(payload.issues)) {
          set({ issues: payload.issues as ValidateIssue[], rightTab: 'issues', publishOpen: false })
          get().showToast('✕ 校验未通过,已禁止发布 — 详见「校验」页')
        } else {
          get().showToast(`发布失败:${err instanceof Error ? err.message : String(err)}`)
        }
      }
    },

    setPublishOpen(open) {
      set({ publishOpen: open })
      if (open) void get().loadPublishDiff()
    },

    async loadPublishDiff() {
      const { defInfo, spec, capabilities } = get()
      const adapter = config.adapter
      if (!defInfo || !spec || !capabilities.viewDiff || !adapter.diffWithPublished) {
        set({ publishDiff: null, publishDiffLoading: false })
        return
      }
      set({ publishDiffLoading: true })
      try {
        const diff = await adapter.diffWithPublished(spec)
        set({ publishDiff: diff, publishDiffLoading: false })
      } catch {
        set({ publishDiff: null, publishDiffLoading: false })
      }
    },

    openDryRun() {
      if (!get().capabilities.simulate) return
      set({ dryRunOpen: true })
    },

    closeDryRun() {
      // 关闭对话框但保留预演结果:画布高亮供继续对照,编辑配置时由 mutate 失效
      set({ dryRunOpen: false })
    },

    async runDryRun(variables, assumptions) {
      const { spec, capabilities } = get()
      const adapter = config.adapter
      if (!spec) return false
      if (!capabilities.simulate || !adapter.dryRun) {
        get().showToast('当前环境未接入预演能力')
        return false
      }
      try {
        const result = await adapter.dryRun(spec, variables, assumptions)
        set({ dryRun: result })
        if (result.ok) get().showToast(`预演完成:路径经过 ${result.steps.length} 个节点`)
        else get().showToast('预演发现无法路由的分支 — 详见预演结果')
        return true
      } catch (err) {
        get().showToast(`预演失败:${err instanceof Error ? err.message : String(err)}`)
        return false
      }
    },

    relayout() {
      get().mutate(
        (draft) => {
          layoutSpecForced(draft)
        },
        { keepDryRun: true },
      )
      get().showToast('已按分层重新排布全部节点')
    },

    undo() {
      const { past, spec } = get()
      if (!past.length || !spec) return
      const prev = past[past.length - 1]
      set((s) => ({
        past: s.past.slice(0, -1),
        future: [JSON.stringify(s.spec), ...s.future].slice(0, HISTORY_LIMIT),
        spec: JSON.parse(prev),
        dirty: true,
        editSeq: s.editSeq + 1,
        lastEmitted: { spec: JSON.parse(prev), seq: s.editSeq + 1 },
      }))
      const next = get().spec!
      config.onSpecChange?.(next, { source: 'canvas', editSeq: get().editSeq })
      scheduleValidate(get)
    },

    redo() {
      const { future, spec } = get()
      if (!future.length || !spec) return
      const next = future[0]
      set((s) => ({
        future: s.future.slice(1),
        past: [...s.past, JSON.stringify(s.spec)].slice(-HISTORY_LIMIT),
        spec: JSON.parse(next),
        dirty: true,
        editSeq: s.editSeq + 1,
        lastEmitted: { spec: JSON.parse(next), seq: s.editSeq + 1 },
      }))
      const nextSpec = get().spec!
      config.onSpecChange?.(nextSpec, { source: 'canvas', editSeq: get().editSeq })
      scheduleValidate(get)
    },

    showToast(msg) {
      set({ toast: msg })
      if (toastTimer) clearTimeout(toastTimer)
      toastTimer = setTimeout(() => set({ toast: null }), 2600)
    },
  }
  })

  function scheduleValidate(get2: () => EditorStore) {
    if (validateTimer) clearTimeout(validateTimer)
    validateTimer = setTimeout(() => void get2().validateNow(), AUTOVALIDATE_DELAY)
  }

  return store
}

// ── 内部工具 ──────────────────────────────────────────────

function nextCodeFor(spec: Spec, kind: string): string {
  const codes = new Set(spec.nodes.map((n) => n.code))
  let code = kind
  for (let i = 2; codes.has(code); i++) code = `${kind}_${i}`
  return code
}

function layoutSpecForced(spec: Spec) {
  layoutSpec(spec, { force: true })
}
