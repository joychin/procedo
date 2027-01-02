/** 定义管理样例壳 DefinitionManagerShell（批 4b / 定位 1）。
 *
 * 定位：给管理员/流程配置员维护流程定义的可拷改、可直接引入的参考壳——
 *   左侧流程清单（区分数据库草稿/已发布定义与目录 JSON 文件两套来源）
 *   → 打开编辑 → 校验 / 与线上 diff / 版本判定 / 隔离模拟（选 start_user）→ 发布确认 → 版本历史。
 * 编辑器主体直接复用 FlowEditorCore 与实例级 editorStore，不复制编辑器内核。
 *
 * 默认安全：mode 缺省 'readonly'（只开编辑/保存/发布全部关闭，保留查看版本与 diff）；
 * mode='edit' 开启全量编辑能力。capabilities 只控制前端 UI 与本地 store 写守卫，
 * 生产环境的真实鉴权必须由宿主后端/网关保证（示例见 designer/README.md 管理壳一节）。
 */

import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { createEditorStore, type EditorStoreApi } from '../core/editorStore'
import {
  EditorProvider,
  useCanEdit,
  useEditor,
  useEditorAdapter,
  useEditorCapabilities,
  useEditorInstance,
} from '../core/EditorProvider'
import { FlowEditorCore } from '../core/FlowEditorCore'
import {
  fullCapabilities,
  mergeCapabilities,
  readonlyCapabilities,
  type CapabilityOverrides,
  type DesignerAdapter,
  type DesignerCapabilities,
  type FieldOverrideMap,
  type NodeDecorationMap,
  type PropertySectionExtension,
} from '../core/contract'
import { createHttpDesignerAdapter } from '../core/httpAdapter'
import { normalizeExtensions } from '../core/extensions'
import type { VersionSummary } from '../core/contract'
import type { VerdictPreview } from '../types'

export type DefinitionManagerShellProps = {
  /** `/api` 之前的前缀（未传 adapter 时按它构造 HTTP adapter；两者都没给＝纯内存模式） */
  apiBase?: string
  adapter?: DesignerAdapter
  /** 'readonly'（默认，安全只读兜底）或 'edit' */
  mode?: 'readonly' | 'edit'
  /** 平铺能力开关逐项覆盖（无角色预设；只管 UI） */
  capabilities?: CapabilityOverrides
  /** 初始打开的已发布/草稿定义 code；files 模式下若在文件清单里找到则打开对应文件 */
  initialCode?: string
  /** 容器高度（默认 '100%'；宿主须给外层容器有效高度或传明确像素值） */
  height?: number | string
  extensions?: PropertySectionExtension[] | Record<string, PropertySectionExtension>
  fieldOverrides?: FieldOverrideMap
  nodeDecorations?: NodeDecorationMap
}

export type DefinitionManagerHandle = {
  unmount: () => void
}

function managerCapabilities(mode: 'readonly' | 'edit', overrides?: CapabilityOverrides): DesignerCapabilities {
  const base = mode === 'edit'
    ? fullCapabilities()
    : { ...readonlyCapabilities(), viewVersions: true, viewDiff: true }
  return mergeCapabilities(base, overrides)
}

const box: CSSProperties = {
  border: '1px solid #e5e6eb',
  borderRadius: 6,
  padding: '8px 10px',
  marginBottom: 8,
  background: '#f7f8fa',
  fontSize: 12,
  lineHeight: 1.6,
}

const labelStyle: CSSProperties = { fontSize: 12, color: '#646a73', display: 'block', marginBottom: 4 }
const inputStyle: CSSProperties = { width: '100%', boxSizing: 'border-box', marginBottom: 6 }

type PanelKind = 'versions' | 'diff' | 'verdict' | null

function VersionsPanel({ code, onClose }: { code: string; onClose: () => void }) {
  const adapter = useEditorAdapter()
  const store = useEditorInstance()
  const editable = useCanEdit()
  const [items, setItems] = useState<VersionSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setItems(null)
    setError(null)
    void adapter
      .listVersions?.(code)
      .then((rows) => { if (alive) setItems(rows) })
      .catch((e: unknown) => { if (alive) setError(String(e)) })
    return () => { alive = false }
  }, [adapter, code])

  const preview = async (row: VersionSummary) => {
    const spec = await adapter.getVersion!(code, row.major, row.revision)
    store.getState().openLocalSpec(spec, `${code}-v${row.major}r${row.revision}.json`)
    store.getState().showToast(`已载入 v${row.major}.${row.revision} 快照预览（source=local，只导出不会覆盖草稿）`)
  }

  const copyAsDraft = async (row: VersionSummary) => {
    const spec = await adapter.getVersion!(code, row.major, row.revision)
    const info = store.getState().defInfo
    if (!info) return
    store.getState().setSpecExternal(spec, {
      defInfo: { ...info, code: spec.code || info.code, name: spec.name || info.name, source: 'db', fileName: null },
    })
    store.getState().showToast(`已把 v${row.major}.${row.revision} 复制到画布（未保存）——确认后点顶栏「保存草稿」才落 .drafts`)
    onClose()
  }

  return (
    <DrawerShell title={`版本历史 · ${code}`} onClose={onClose}>
      {error && <div className="field-err">{error}</div>}
      {!items && !error && <div>加载中…</div>}
      {items?.length === 0 && <div className="muted">尚未发布任何版本。</div>}
      {items?.map((row) => (
        <div key={`${row.major}.${row.revision}`} style={box}>
          <div style={{ fontWeight: 600 }}>
            v{row.major}.{row.revision} {row.breaking && <span className="chip chip-danger">破坏性变更</span>}
          </div>
          <div className="muted" style={{ fontSize: 12 }}>
            {row.published_at || ''} {row.published_by ? `· 发布人 ${row.published_by}` : ''}
          </div>
          <div style={{ marginTop: 6, display: 'flex', gap: 6 }}>
            <button type="button" className="btn" onClick={() => void preview(row)}>预览图纸</button>
            {editable && (
              <button type="button" className="btn" onClick={() => void copyAsDraft(row)}>复制到画布</button>
            )}
          </div>
        </div>
      ))}
    </DrawerShell>
  )
}

function DiffPanel({ onClose }: { onClose: () => void }) {
  const diff = useEditor((s) => s.publishDiff)
  const loading = useEditor((s) => s.publishDiffLoading)
  return (
    <DrawerShell title="当前画布 vs 已发布版本" onClose={onClose}>
      {loading && <div>比对中…</div>}
      {!loading && !diff && <div className="muted">未取到差异结果（检查 adapter.diffWithPublished 或当前 code 是否已有线上版本）。</div>}
      {diff && (
        <>
          <div style={box}>
            {diff.first_publish
              ? '首次发布（当前还没有已发布的线上版本）'
              : diff.has_changes
                ? `相对线上 v${diff.base_version ?? '?'} 有 ${diff.changes.length} 处结构/语义变更`
                : `与线上 v${diff.base_version ?? '?'} 内容一致`}
          </div>
          {diff.changes.map((c, idx) => (
            <div key={`${c.type}:${c.key}:${idx}`} style={{ ...box, marginBottom: 4 }}>
              <strong>[{c.type}/{c.action}]</strong> {c.key}
              {c.detail && <div className="muted" style={{ fontSize: 12 }}>{c.detail}</div>}
            </div>
          ))}
        </>
      )}
    </DrawerShell>
  )
}

function VerdictPanel({ verdict, onClose }: { verdict: VerdictPreview | null; onClose: () => void }) {
  return (
    <DrawerShell title="版本判定预演（只读，不落库）" onClose={onClose}>
      {!verdict && <div className="muted">暂无判定结果（未入库的新定义或 adapter 不支持 verdict 时返回空）。</div>}
      {verdict && (
        <div style={box}>
          <div>下一版本号：<strong>v{verdict.next_major}.{verdict.next_revision}</strong></div>
          <div>是否破坏性：<strong>{verdict.breaking ? '是（会触发新主版本）' : '否'}</strong></div>
          {verdict.identical_to && (
            <div>内容与线上 v{verdict.identical_to[0]}.{verdict.identical_to[1]} 相同（重复发布会幂等跳过）</div>
          )}
          {verdict.triggered_rules.length > 0 && (
            <div style={{ marginTop: 6 }}>
              触发规则：
              {verdict.triggered_rules.map((r) => (
                <div key={r.rule} style={{ fontSize: 12 }}>· {r.rule}：{r.detail}</div>
              ))}
            </div>
          )}
        </div>
      )}
    </DrawerShell>
  )
}

function DrawerShell({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div
      data-testid="dm-drawer"
      style={{
        position: 'absolute',
        top: 0,
        right: 0,
        bottom: 0,
        width: 360,
        maxWidth: '85%',
        background: '#fff',
        borderLeft: '1px solid #dee0e3',
        boxShadow: '-4px 0 12px rgba(0,0,0,0.08)',
        zIndex: 25,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '10px 12px',
          borderBottom: '1px solid #eff0f1',
          fontWeight: 600,
        }}
      >
        <span>{title}</span>
        <button type="button" className="btn" onClick={onClose} aria-label="关闭面板">×</button>
      </div>
      <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>{children}</div>
    </div>
  )
}

function ManagerLayout({
  store,
  initialCode,
  height,
}: {
  store: EditorStoreApi
  initialCode?: string
  height: number | string
}) {
  const adapter = useEditorAdapter()
  const caps = useEditorCapabilities()
  const editable = useCanEdit()
  const runtime = useEditor((s) => s.runtime)
  const listing = useEditor((s) => s.listing)
  const files = useEditor((s) => s.files)
  const listingLoading = useEditor((s) => s.listingLoading)
  const listingError = useEditor((s) => s.listingError)
  const defInfo = useEditor((s) => s.defInfo)
  const spec = useEditor((s) => s.spec)
  const issues = useEditor((s) => s.issues)

  const [panel, setPanel] = useState<PanelKind>(null)
  const [verdict, setVerdict] = useState<VerdictPreview | null>(null)
  const [newCode, setNewCode] = useState('')
  const [newName, setNewName] = useState('')
  const [busy, setBusy] = useState(false)

  const isFiles = runtime.source === 'files'
  const canCreate = caps.saveDraft && (isFiles ? Boolean(adapter.saveFile) : Boolean(adapter.saveDraft))
  const canVersions = caps.viewVersions && Boolean(adapter.listVersions && adapter.getVersion)
  const canDiff = caps.viewDiff && Boolean(adapter.diffWithPublished)
  const canVerdict = Boolean(adapter.verdict)
  const canSimulate = caps.simulate && Boolean(adapter.dryRun || adapter.simulate)
  const errorCount = issues.filter((i) => i.level === 'error').length

  const openFirstOrInitial = async (s: EditorStoreApi) => {
    const st = s.getState()
    const envSource = st.runtime.source
    await st.refreshListing()
    const after = s.getState()
    if (initialCode) {
      if (envSource === 'files') {
        const hit = after.files.find((f) => f.code === initialCode)
        if (hit) {
          await s.getState().openFile(hit.file)
          return
        }
      }
      await s.getState().openDefinition(initialCode)
      return
    }
    if (after.spec) return
    if (envSource === 'files' && after.files[0]) {
      await s.getState().openFile(after.files[0].file)
    } else if (after.listing[0]) {
      await s.getState().openDefinition(after.listing[0].code)
    }
  }

  const submitCreate = async () => {
    const code = newCode.trim()
    if (!code) return
    setBusy(true)
    try {
      if (isFiles) await store.getState().createFile(code, newName.trim() || code)
      else await store.getState().createDefinition(code, newName.trim() || code)
      setNewCode('')
      setNewName('')
      await store.getState().refreshListing()
    } finally {
      setBusy(false)
    }
  }

  const openDiff = async () => {
    setPanel('diff')
    await store.getState().loadPublishDiff()
  }

  const openVerdict = async () => {
    setVerdict(await store.getState().loadVerdict())
    setPanel('verdict')
  }

  return (
    <div
      className="procedo-designer dm-shell"
      data-testid="definition-manager-shell"
      style={{
        display: 'flex',
        width: '100%',
        height,
        minHeight: 360,
        background: '#fff',
        border: '1px solid #dee0e3',
        borderRadius: 8,
        overflow: 'hidden',
      }}
    >
      {/* 左：定义/文件清单 */}
      <aside
        data-testid="dm-sidebar"
        style={{
          width: 280,
          flexShrink: 0,
          display: 'flex',
          flexDirection: 'column',
          borderRight: '1px solid #dee0e3',
          background: '#fafbfc',
        }}
      >
        <div style={{ padding: '10px 12px', borderBottom: '1px solid #eff0f1' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <strong style={{ fontSize: 14 }}>流程定义管理</strong>
            <button
              type="button"
              className="btn"
              onClick={() => void store.getState().refreshListing()}
              title="刷新左侧清单"
            >
              刷新
            </button>
          </div>
          <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
            {isFiles
              ? '目录 JSON 文件（/api/files）'
              : '数据库草稿与已发布定义（/api/definitions）'}
          </div>
          <div style={{ marginTop: 4, fontSize: 12, color: editable ? '#1456f0' : '#646a73' }}>
            {editable ? '编辑能力已开启' : '只读预览（写操作未开启）'}
          </div>
        </div>

        {caps.saveDraft && (
          <div style={{ padding: '8px 12px', borderBottom: '1px solid #eff0f1' }}>
            <label style={labelStyle}>新建{isFiles ? '流程 JSON 文件' : '流程草稿'}</label>
            <input
              className="input"
              style={inputStyle}
              placeholder="流程编码 code（如 leave_v2）"
              value={newCode}
              onChange={(e) => setNewCode(e.target.value)}
            />
            <input
              className="input"
              style={inputStyle}
              placeholder="流程名称（可选）"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-primary"
              style={{ width: '100%' }}
              disabled={!canCreate || !newCode.trim() || busy}
              title={!canCreate ? '当前环境未接入对应保存接口（saveDraft/saveFile）' : undefined}
              onClick={() => void submitCreate()}
            >
              新建并打开
            </button>
          </div>
        )}

        <div style={{ flex: 1, overflowY: 'auto', padding: 8 }}>
          {listingLoading && <div style={{ padding: 8, color: '#8f959e', fontSize: 12 }}>清单加载中…</div>}
          {listingError && (
            <div style={{ padding: 8, color: '#f54a45', fontSize: 12 }}>清单加载失败：{listingError}</div>
          )}
          {!isFiles &&
            listing.map((item) => (
              <button
                type="button"
                key={item.code}
                onClick={() => void store.getState().openDefinition(item.code)}
                style={{
                  display: 'block',
                  width: '100%',
                  textAlign: 'left',
                  padding: '8px 10px',
                  marginBottom: 4,
                  border: '1px solid',
                  borderColor: defInfo?.code === item.code && defInfo?.source === 'db' ? '#1456f0' : 'transparent',
                  borderRadius: 6,
                  background: defInfo?.code === item.code && defInfo?.source === 'db' ? '#eef4ff' : 'transparent',
                  cursor: 'pointer',
                }}
              >
                <div style={{ fontWeight: 600, color: '#1f2329' }}>{item.name || item.code}</div>
                <div style={{ fontSize: 12, color: '#646a73' }}>{item.code}</div>
                <div style={{ marginTop: 4, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                  {item.published_version != null
                    ? <span className="chip">已发布 v{item.published_version}</span>
                    : <span className="chip chip-draft">未发布</span>}
                  {item.draft_version != null && <span className="chip">有草稿</span>}
                </div>
              </button>
            ))}
          {isFiles &&
            files.map((f) => (
              <button
                type="button"
                key={f.file}
                onClick={() => void store.getState().openFile(f.file)}
                title={f.error ?? f.file}
                style={{
                  display: 'block',
                  width: '100%',
                  textAlign: 'left',
                  padding: '8px 10px',
                  marginBottom: 4,
                  border: '1px solid',
                  borderColor: defInfo?.fileName === f.file ? '#1456f0' : 'transparent',
                  borderRadius: 6,
                  background: defInfo?.fileName === f.file ? '#eef4ff' : 'transparent',
                  cursor: 'pointer',
                }}
              >
                <div style={{ fontWeight: 600, color: f.valid ? '#1f2329' : '#f54a45' }}>{f.name || f.code || f.file}</div>
                <div style={{ fontSize: 12, color: '#646a73' }}>{f.file} {f.valid ? '' : '· JSON/装载无效'}</div>
              </button>
            ))}
          {!listingLoading && !listingError && (isFiles ? files.length === 0 : listing.length === 0) && (
            <div style={{ padding: 12, fontSize: 12, color: '#8f959e' }}>当前清单为空。</div>
          )}
        </div>
      </aside>

      {/* 右：管理操作条 + 编辑器核心 */}
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '6px 10px',
            borderBottom: '1px solid #eff0f1',
            flexWrap: 'wrap',
            background: '#fff',
            fontSize: 12,
          }}
        >
          <span className="muted">
            {defInfo ? `当前：${defInfo.name || defInfo.code}（${defInfo.code}）` : '未选中流程'}
            {errorCount > 0 ? ` · ${errorCount} 个校验错误` : ''}
          </span>
          <span style={{ flex: 1 }} />
          {!editable && (
            <button
              type="button"
              className="btn"
              disabled={!spec || !adapter.validate}
              title={adapter.validate ? '运行设计期校验并定位问题' : '当前 adapter 未接入 validate'}
              onClick={() => void store.getState().validateNow()}
            >
              校验
            </button>
          )}
          <button
            type="button"
            className="btn"
            disabled={!defInfo || !canVersions}
            title={
              !canVersions
                ? '版本列表需开启 capabilities.viewVersions 且 adapter 提供 listVersions/getVersion'
                : '查看已发布版本历史并预览某版图纸'
            }
            onClick={() => setPanel(panel === 'versions' ? null : 'versions')}
          >
            版本历史
          </button>
          <button
            type="button"
            className="btn"
            disabled={!spec || !canDiff}
            title={
              canDiff
                ? '当前内存 spec 与线上已发布版本的语义差异'
                : '需开启 capabilities.viewDiff 且 adapter 提供 diffWithPublished'
            }
            onClick={() => void openDiff()}
          >
            线上 diff
          </button>
          <button
            type="button"
            className="btn"
            disabled={!spec || !canVerdict}
            title={canVerdict ? '预演下一次发布的主/修订版本号与破坏性判定（不落库）' : '当前 adapter 未接入 verdict'}
            onClick={() => void openVerdict()}
          >
            版本判定
          </button>
          <button
            type="button"
            className="btn"
            disabled={!spec || !canSimulate}
            title={
              canSimulate
                ? '打开预演/隔离模拟对话框（默认隔离模拟引擎，可选 start_user）'
                : '隔离模拟需开启 capabilities.simulate 且 adapter 提供 dryRun/simulate'
            }
            onClick={() => store.getState().openDryRun()}
          >
            预演 / 隔离模拟
          </button>
          <button
            type="button"
            className="btn"
            disabled={!spec}
            onClick={() => void store.getState().exportSpec()}
          >
            导出 JSON
          </button>
          <span style={{ fontSize: 11, color: '#8f959e' }} title="capabilities 只是前端 UI 开关">
            {editable ? '发布请用画布顶栏「发布」按钮（弹窗确认后才发）' : ''}
          </span>
        </div>

        <div style={{ position: 'relative', flex: 1, minHeight: 0, minWidth: 0 }}>
          <FlowEditorCore
            store={store}
            afterBootstrap={(s) => void openFirstOrInitial(s)}
          />
          {panel === 'versions' && defInfo && (
            <VersionsPanel code={defInfo.code} onClose={() => setPanel(null)} />
          )}
          {panel === 'diff' && <DiffPanel onClose={() => setPanel(null)} />}
          {panel === 'verdict' && (
            <VerdictPanel verdict={verdict} onClose={() => setPanel(null)} />
          )}
        </div>
      </div>
    </div>
  )
}

export function DefinitionManagerShell(props: DefinitionManagerShellProps) {
  const {
    apiBase,
    adapter: adapterProp,
    mode = 'readonly',
    capabilities,
    extensions,
    fieldOverrides,
    nodeDecorations,
    initialCode,
    height = '100%',
  } = props

  const adapter = useMemo(
    () => adapterProp ?? (apiBase !== undefined ? createHttpDesignerAdapter({ apiBase }) : {}),
    [adapterProp, apiBase],
  )
  const caps = useMemo(() => managerCapabilities(mode, capabilities), [mode, capabilities])
  const store = useMemo(
    () => createEditorStore({ adapter, capabilities: caps }),
    [adapter, caps],
  )
  const normalizedExt = useMemo(() => normalizeExtensions(extensions), [extensions])

  return (
    <EditorProvider
      value={{
        store,
        adapter,
        capabilities: caps,
        extensions: normalizedExt,
        ...(fieldOverrides !== undefined ? { fieldOverrides } : {}),
        ...(nodeDecorations !== undefined ? { nodeDecorations } : {}),
      }}
    >
      <ManagerLayout
        store={store}
        height={height}
        {...(initialCode !== undefined ? { initialCode } : {})}
      />
    </EditorProvider>
  )
}

/** script 标签/任意后端页面的免 React 代码挂载形式（需先引 procedo-designer.css）。 */
export function mountDefinitionManager(
  el: HTMLElement | string,
  opts: DefinitionManagerShellProps = {},
): DefinitionManagerHandle {
  const host = typeof el === 'string' ? document.querySelector<HTMLElement>(el) : el
  if (!host) throw new Error('mountDefinitionManager: 挂载点不存在')
  const root = createRoot(host)
  root.render(<DefinitionManagerShell {...opts} />)
  return {
    unmount: () => root.unmount(),
  }
}
