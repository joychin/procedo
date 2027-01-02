/** 右侧面板:属性(schema 驱动、分组)/ Spec JSON / 校验 三个 Tab;空选态 = 流程设置。
 *  节点面板扩展区经外壳注入（useEditorShell().nodePanel，如表单绑定卡）——core 不认识表单子树。 */

import { useEffect, useMemo, useRef, useState } from 'react'
import { conditionSummary } from '../flowElements'
import { parseEdgeId, type Catalog, type Spec } from '../../types'
import { sampleVariables } from '../specIO'
import { useCanEdit, useEditor, useEditorAdapter, useEditorCapabilities, useEditorShell, useExtensions, useFieldOverrides } from '../EditorProvider'
import { SchemaForm, requiredFieldErrors } from './SchemaForm'
import type { FieldOverride, NodePanelProps, PropertySectionExtension } from '../contract'
import { extensionApplies, mergeFieldOverrides, splitByPlacement } from '../extensions'
import { ProcessSettings } from './ProcessSettings'
import { Icon } from './FlowNodes'

export function RightPanel() {
  const tab = useEditor((s) => s.rightTab)
  const setTab = useEditor((s) => s.setRightTab)
  const caps = useEditorCapabilities()
  return (
    <aside className="right-panel">
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'props'} className={tab === 'props' ? 'on' : ''} onClick={() => setTab('props')}>属性</button>
        {caps.editRawJson && (
          <button role="tab" aria-selected={tab === 'json'} className={tab === 'json' ? 'on' : ''} onClick={() => setTab('json')}>Spec JSON</button>
        )}
        <button role="tab" aria-selected={tab === 'issues'} className={tab === 'issues' ? 'on' : ''} onClick={() => setTab('issues')}>校验<IssueCount /></button>
      </div>
      <div className="panel-body">
        {tab === 'props' && <PropsTab />}
        {tab === 'json' && caps.editRawJson && <JsonTab />}
        {tab === 'issues' && <IssuesTab />}
      </div>
    </aside>
  )
}

function IssueCount() {
  const issues = useEditor((s) => s.issues)
  const errors = issues.filter((i) => i.level === 'error').length
  if (!issues.length) return null
  return <span className={`issue-count ${errors ? 'bad' : ''}`}>{issues.length}</span>
}

/* ── 属性 Tab ─────────────────────────────────────────── */

function PropsTab() {
  const selection = useEditor((s) => s.selection)
  const spec = useEditor((s) => s.spec)
  const metaByKind = useEditor((s) => s.metaByKind)
  const issues = useEditor((s) => s.issues)
  const mutate = useEditor((s) => s.mutate)
  const deleteSelection = useEditor((s) => s.deleteSelection)
  const setRightTab = useEditor((s) => s.setRightTab)
  const shell = useEditorShell()
  const editable = useCanEdit()

  const refreshListing = useEditor((s) => s.refreshListing)
  const nodeKind = selection?.type === 'node' ? spec?.nodes.find((n) => n.code === selection.id)?.kind : undefined
  useEffect(() => {
    if (nodeKind === 'call_activity') void refreshListing()
  }, [nodeKind, refreshListing])
  const builtinOverrides = useMemo<Record<string, FieldOverride> | undefined>(() => {
    if (nodeKind === 'call_activity') {
      return { process_code: ProcessCodePicker } as Record<string, FieldOverride>
    }
    if (nodeKind === 'user_task') {
      return { reject_target: RejectTargetPicker } as Record<string, FieldOverride>
    }
    return undefined
  }, [nodeKind])
  const hostOverrides = useFieldOverrides()
  const overrides = useMemo(
    () => mergeFieldOverrides(builtinOverrides, hostOverrides),
    [builtinOverrides, hostOverrides],
  )
  const allExtensions = useExtensions()

  if (!spec) return null
  if (!selection) {
    return <ProcessSettings spec={spec} />
  }

  if (selection.type === 'edge') {
    const { source, target } = parseEdgeId(selection.id)
    const flow = spec.flows.find((f) => f.source === source && f.target === target)
    if (!flow) return null
    const edgeIssues = issues.filter((i) => i.flow === `${source}->${target}`)
    return (
      <div>
        <PanelHead
          icon="↝"
          title={`连线 · ${source} → ${target}`}
          code={conditionSummary(flow) || '无条件'}
          onDelete={deleteSelection}
          deleteLabel="删除连线"
        />
        <IssueInline issues={edgeIssues} onOpen={() => setRightTab('issues')} />
        <EdgeForm
          key={selection.id}
          flow={flow}
          onChange={(patch) => mutate((draft) => {
            const f = draft.flows.find((x) => x.source === source && x.target === target)
            if (f) Object.assign(f, patch)
          })}
        />
        <div className="panel-note">
          条件挂在出边。条件分支按条件取路,全部不满足走「默认」边;红色虚线是出错连线,
          只在源节点出错并被接住时走。
        </div>
      </div>
    )
  }

  const node = spec.nodes.find((n) => n.code === selection.id)
  if (!node) return null
  const meta = metaByKind[node.kind]
  const schema = meta?.schema
  const exclude = [...(meta?.form_exclude ?? ['code', 'kind', 'hooks', 'properties']), 'advance_policy']
  const incoming = spec.flows.filter((f) => f.target === node.code)
  const nodeIssues = issues.filter((i) => i.node === node.code)
  const { before: beforeSections, after: afterSections } = splitByPlacement(
    allExtensions.filter((ext) => extensionApplies(ext, { node, spec })),
  )

  // 字段级内联错误(必填空值),与引擎校验同源的 schema 计算
  const fieldErrors = schema ? requiredFieldErrors(schema, schema.$defs ?? {}, node, exclude) : {}

  return (
    <div>
      <PanelHead
        icon={meta?.ui?.icon}
        color={meta?.ui?.color}
        title={node.name || node.code}
        code={`${node.code} · kind: ${node.kind}`}
        onDelete={deleteSelection}
        deleteLabel="删除节点"
      />
      <IssueInline issues={nodeIssues} onOpen={() => setRightTab('issues')} />
      <div className="field">
        <div className="field-label"><span>activity_code</span></div>
        <input value={node.code} disabled />
      </div>
      {shell?.nodePanel?.({ node, code: node.code, kind: node.kind })}
      {renderSections(beforeSections, node, spec, mutate, editable)}
      {incoming.length >= 2 && (
        <AdvancePolicyField
          node={node}
          disabled={node.kind === 'cc_task'}
          onChange={(patch) => mutate((draft) => {
            const target = draft.nodes.find((n) => n.code === node.code)
            if (target) Object.assign(target, patch)
          })}
        />
      )}
      {schema ? (
        <SchemaForm
          schema={schema}
          defs={schema.$defs ?? {}}
          exclude={exclude}
          groups={meta?.ui?.form_groups ?? null}
          labels={meta?.ui?.field_labels}
          overrides={overrides}
          errors={fieldErrors}
          value={node}
          onChange={(next) => mutate((draft) => {
            const target = draft.nodes.find((n) => n.code === node.code)
            if (target) Object.assign(target, next)
          })}
        />
      ) : (
        <div className="form-empty">未注册的节点类型:{node.kind}</div>
      )}
      {renderSections(afterSections, node, spec, mutate, editable)}
      <div className="panel-note">◉ 表单由 <b>{node.kind}Spec</b> 的 JSON Schema 自动生成 — 字段与引擎校验同源。</div>
    </div>
  )
}

/* ── 实例级扩展面板（批 3 拍板 6）──
 * key=`${id}:${code}` 独立 hooks 边界：切换节点/扩展不残留上一节点的组件状态。
 * updateProperties 对当前节点 properties 做一层浅合并（undefined 删键，兄弟
 * 扩展命名空间键不动）；updateNode 走 mutate 的整字段 patch。readonly 由核心
 * 按 capabilities 算好注入（editNodeProperties=false 则 true）。 */

function renderSections(
  sections: PropertySectionExtension[],
  node: Spec['nodes'][number],
  spec: Spec,
  mutate: EditorMutate,
  editable: boolean,
): React.ReactNode[] {
  return sections.map((ext) => {
    const SectionComp = ext.component
    const panelProps: NodePanelProps = {
      node,
      spec,
      readOnly: !editable,
      updateProperties: (patch) => updateNodeProperties(mutate, node.code, patch),
      updateNode: (patch) => updateNodeFields(mutate, node.code, patch),
    }
    return <SectionComp key={`${ext.id}:${node.code}`} {...panelProps} />
  })
}

type EditorMutate = (
  fn: (draft: Spec) => void,
  opts?: { history?: boolean; keepDryRun?: boolean; source?: 'canvas' | 'json' | 'extension' },
) => void

/** properties 一层浅合并：undefined 删键；未传的兄弟命名空间键保持不变 */
function updateNodeProperties(mutate: EditorMutate, code: string, patch: Record<string, unknown>) {
  mutate((draft) => {
    const target = draft.nodes.find((n) => n.code === code)
    if (!target) return
    const props = { ...((target.properties as Record<string, unknown> | undefined) ?? {}) }
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined) delete props[key]
      else props[key] = value
    }
    target.properties = props
  }, { source: 'extension' })
}

function updateNodeFields(mutate: EditorMutate, code: string, patch: Partial<Record<string, unknown>>) {
  mutate((draft) => {
    const target = draft.nodes.find((n) => n.code === code)
    if (target) Object.assign(target, patch)
  }, { source: 'extension' })
}

/* ── 校验问题内联(字段级反馈的节点/连线入口,可跳校验页) ── */

function IssueInline({ issues, onOpen }: {
  issues: { level: 'error' | 'warning'; rule: string; message: string }[]
  onOpen: () => void
}) {
  if (!issues.length) return null
  return (
    <div className={`issue-inline ${issues.some((i) => i.level === 'error') ? 'bad' : 'warn'}`}>
      {issues.slice(0, 3).map((issue, i) => (
        <div key={i} className="issue-inline-row">
          <span className="issue-badge">{issue.level === 'error' ? '!' : '⚠'}</span>
          <span>{issue.message}</span>
        </div>
      ))}
      {issues.length > 3 && (
        <button className="issue-inline-more" onClick={onOpen}>还有 {issues.length - 3} 条,查看全部</button>
      )}
    </div>
  )
}


/* ── 开始条件：仅多条入边节点显示（advance_policy any/all）── */

function AdvancePolicyField({ node, disabled, onChange }: {
  node: Spec['nodes'][number]
  disabled: boolean
  onChange: (patch: Partial<Spec['nodes'][number]>) => void
}) {
  const value = (node.advance_policy as string | null | undefined) ?? 'any'
  const options: [string, string, string][] = [
    ['any', '任一前置分支到达即开始', '竞速：先到的分支开始本节点，其余在办分支自动取消'],
    ['all', '所有前置分支到齐再开始', '等齐：本节点等待全部入边来源完成后才激活（并行汇合）'],
  ]
  return (
    <div className="field advance-field">
      <div className="field-label">
        <span>开始条件</span>
        <span className="opt">{disabled ? '传阅节点恒按「任一到达」执行' : '多条入边时的推进策略'}</span>
      </div>
      <div className="advance-options">
        {options.map(([mode, title, desc]) => (
          <button
            key={mode}
            type="button"
            disabled={disabled}
            className={`advance-option ${value === mode ? 'on' : ''}`}
            onClick={() => onChange({ advance_policy: mode })}
          >
            <span className="advance-title">{title}</span>
            <span className="advance-desc">{desc}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

function PanelHead({ icon, color, title, code, onDelete, deleteLabel }: {
  icon?: string; color?: string; title: string; code: string; onDelete: () => void; deleteLabel: string
}) {
  return (
    <div className="panel-head">
      <div className="panel-head-row">
        <span className="panel-ico" style={color ? { background: `${color}1a`, color } : undefined}>
          {icon ? <Icon name={icon} /> : '↝'}
        </span>
        <span className="panel-title" title={title}>{title}</span>
      </div>
      <div className="panel-code">{code}</div>
      {deleteLabel && <button className="btn btn-delete" onClick={onDelete}>{deleteLabel}</button>}
    </div>
  )
}

/* ── 连线编辑:name / 默认边 / CEL 公式(单轨) ────────── */

function EdgeForm({ flow, onChange }: {
  flow: Spec['flows'][number]
  onChange: (patch: Partial<Spec['flows'][number]>) => void
}) {
  const spec = useEditor((s) => s.spec)
  const showToast = useEditor((s) => s.showToast)
  const adapter = useEditorAdapter()
  const formula = typeof flow.condition === 'string' ? flow.condition : ''
  const isError = flow.trigger === 'error' // 出错连线：源节点出错并被接住时才走
  const setFormula = (text: string) => {
    onChange({ condition: text.trim() ? text : null })
  }
  const [preview, setPreview] = useState<{ ok: boolean; text: string } | null>(null)
  const areaRef = useRef<HTMLTextAreaElement | null>(null)
  // 词汇目录(F4):与 validator 同源;连线条件位点 = 'condition'
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  useEffect(() => { adapter.getCatalog?.().then(setCatalog).catch(() => {}) }, [adapter])
  const insert = (token: string) => {
    const el = areaRef.current
    if (!el) return
    const start = el.selectionStart ?? formula.length
    const end = el.selectionEnd ?? formula.length
    const next = formula.slice(0, start) + token + formula.slice(end)
    onChange({ condition: next.trim() ? next : null })
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(start + token.length, start + token.length)
    })
  }

  const runPreview = async () => {
    if (!formula.trim()) {
      setPreview({ ok: false, text: '先填写公式' })
      return
    }
    if (!adapter.previewFormula) {
      setPreview({ ok: false, text: '当前环境未接入公式试算' })
      return
    }
    try {
      const result = await adapter.previewFormula(formula, sampleVariables(spec?.variables))
      setPreview(
        result.ok
          ? { ok: true, text: `按样例值试算结果:${result.result}` }
          : { ok: false, text: result.error ?? '试算失败' },
      )
    } catch (err) {
      setPreview({ ok: false, text: `试算失败:${err instanceof Error ? err.message : String(err)}` })
    }
    showToast('公式试算完成')
  }

  return (
    <div className="edge-form">
      <div className="field">
        <div className="field-label"><span>连线名称</span></div>
        <input value={flow.name ?? ''} onChange={(e) => onChange({ name: e.target.value })} placeholder="可选" />
      </div>
      {!isError && (
        <div className="field">
          <div className="field-label">
            <span>默认边</span>
            <button
              type="button"
              className={`switch ${flow.is_default ? 'on' : ''}`}
              onClick={() => onChange({ is_default: !flow.is_default })}
            >
              {flow.is_default ? '是默认边' : '否'}
            </button>
          </div>
          <div className="field-desc">条件分支的条件全不满足时走默认边;默认边不能再挂条件。</div>
        </div>
      )}
      <div className="field">
        <div className="field-label">
          <span>出错连线</span>
          <button
            type="button"
            className={`switch ${isError ? 'on' : ''}`}
            onClick={() => onChange(isError ? { trigger: null } : { trigger: 'error', is_default: false })}
          >
            {isError ? '出错时才走' : '否'}
          </button>
        </div>
        <div className="field-desc">
          源节点(服务任务/子流程)出错并被接住时才走这条线,按声明顺序命中即走、无条件即兜底;
          源节点须把「出错时」设为「走出错连线」。
        </div>
      </div>

      <div className="field">
        <div className="field-label"><span>{isError ? '出错条件(CEL)' : '条件公式(CEL)'}</span></div>
        <div className="formula-area">
          <div className="field-desc">
            {isError
              ? '可用 error.code(错误码) / error.message(错误描述) 与流程变量分流,如 error.code == "GATEWAY_DOWN"。'
              : '变量直接写名字;逻辑用 && / || / !,布尔 true/false,列表 in [1, 2],长度 x.size();发起人内置标识符 initiator。'}
          </div>
          <textarea
            ref={areaRef}
            className="json-area"
            rows={3}
            spellCheck={false}
            value={formula}
            placeholder={'如 amount > 10000 && level == "L2"'}
            onChange={(e) => setFormula(e.target.value)}
          />
          <FormulaChips catalog={catalog} onInsert={insert} position={isError ? 'error_condition' : 'condition'} />
          <div className="formula-actions">
            <button className="mini-btn" type="button" onClick={() => void runPreview()}>▶ 按样例值试算</button>
          </div>
          {preview && (
            <div className={`formula-preview ${preview.ok ? 'ok' : 'bad'}`}>{preview.text}</div>
          )}
        </div>
      </div>
    </div>
  )
}

/* ── Spec JSON Tab ────────────────────────────────────── */

function JsonTab() {
  const spec = useEditor((s) => s.spec)
  const applySpecJson = useEditor((s) => s.applySpecJson)
  const [text, setText] = useState('')

  const serialized = useMemo(() => (spec ? JSON.stringify(spec, null, 2) : ''), [spec])
  useEffect(() => { setText(serialized) }, [serialized])

  if (!spec) return null
  return (
    <div className="json-tab">
      <div className="json-actions">
        <span className="json-hint">唯一事实源 — 直接改这份 JSON 点「应用」,画布随之重绘(CLI/AI 写路径与你看到的同构)</span>
        <button className="btn btn-sm" onClick={() => setText(serialized)}>重置</button>
        <button className="btn btn-sm btn-primary" onClick={() => applySpecJson(text)}>应用变更</button>
      </div>
      <textarea className="json-editor" value={text} spellCheck={false} onChange={(e) => setText(e.target.value)} />
    </div>
  )
}

/* ── 校验 Tab ─────────────────────────────────────────── */

function IssuesTab() {
  const issues = useEditor((s) => s.issues)
  const spec = useEditor((s) => s.spec)
  const select = useEditor((s) => s.select)
  const validateNow = useEditor((s) => s.validateNow)
  const pending = useEditor((s) => s.saveState)
  const [deployCheck, setDeployCheck] = useState(false)

  if (!spec) return null
  return (
    <div className="issues-tab">
      <div className="issues-toolbar">
        <span className={`issues-verdict ${issues.every((i) => i.level !== 'error') ? 'ok' : 'bad'}`}>
          {issues.length === 0 ? '✓ 校验通过,无问题' : issues.every((i) => i.level !== 'error') ? '○ 无错误,有改进建议' : `✕ ${issues.filter((i) => i.level === 'error').length} 个错误,禁止发布`}
        </span>
        <button className="btn btn-sm" onClick={() => void validateNow(deployCheck)} disabled={pending === 'saving'}>重新校验</button>
      </div>
      <label className="deploy-check" title="子流程目标是否已发布 / handler 是否注册 / 取人实体是否存在——平时点发布才看到,勾上提前提醒">
        <input
          type="checkbox"
          checked={deployCheck}
          onChange={(e) => {
            setDeployCheck(e.target.checked)
            void validateNow(e.target.checked)
          }}
        />
        同时检查发布项(部署期校验预览)
      </label>
      {issues.map((issue, i) => (
        <button
          key={i}
          className={`issue-item ${issue.level}`}
          onClick={() => {
            if (issue.node) select({ type: 'node', id: issue.node })
            else if (issue.flow) select({ type: 'edge', id: issue.flow })
          }}
        >
          <span className="issue-badge">{issue.level === 'error' ? '!' : '⚠'}</span>
          <span className="issue-texts">
            <span className="issue-msg">{issue.message}</span>
            <span className="issue-meta">{issue.rule}{issue.node ? ` · 节点 ${issue.node}` : ''}{issue.flow ? ` · 连线 ${issue.flow}` : ''}</span>
          </span>
        </button>
      ))}
      {issues.length === 0 && <div className="empty-sub">修改任意配置后会经当前校验通道自动重新校验（可在 adapter.validate 扩展自定义规则）。</div>}
    </div>
  )
}


/* ── 字段控件覆盖:子流程定义下拉 / 驳回目标节点下拉(不再手打 code) ── */

function ProcessCodePicker({ value, onChange }: { value: unknown; onChange: (v: unknown) => void }) {
  const listing = useEditor((s) => s.listing)
  const current = typeof value === 'string' ? value : ''
  const known = listing.some((d) => d.code === current)
  return (
    <select
      value={current}
      onChange={(e) => onChange(e.target.value === '' ? '' : e.target.value)}
    >
      <option value="">— 选择被调流程(留空=未配置) —</option>
      {!known && current && <option value={current}>{current}(当前值,不在列表)</option>}
      {listing.map((d) => (
        <option key={d.code} value={d.code}>
          {d.code} · {d.name || '(未命名)'}
          {d.published_version != null ? `(已发布 v${d.published_version})` : '(仅草稿)'}
        </option>
      ))}
    </select>
  )
}

function RejectTargetPicker({ value, onChange }: { value: unknown; onChange: (v: unknown) => void }) {
  const spec = useEditor((s) => s.spec)
  const selection = useEditor((s) => s.selection)
  const current = typeof value === 'string' ? value : ''
  return (
    <select
      value={current}
      onChange={(e) => onChange(e.target.value === '' ? null : e.target.value)}
    >
      <option value="">— 选择驳回目标节点(留空=回到上一站) —</option>
      {(spec?.nodes ?? [])
        .filter((n) => n.code !== selection?.id && n.kind !== 'wait')
        .map((n) => (
          <option key={n.code} value={n.code}>{n.code} · {n.name || '(未命名)'}</option>
        ))}
      {current && !(spec?.nodes ?? []).some((n) => n.code === current) && (
        <option value={current}>{current}(当前值,节点已不存在)</option>
      )}
    </select>
  )
}


/* ── 公式词汇点选(F4):变量 + 保留词(按位点过滤) + 引擎函数,点击插入光标处 ── */

const INSERT_AS: Record<string, string> = { wait: 'wait.result', error: 'error.code' }

function FormulaChips({ catalog, onInsert, position = 'condition' }: {
  catalog: Catalog | null
  onInsert: (token: string) => void
  /** 词汇位点:普通连线条件 / 出错连线条件(与 validator 的位点白名单同源) */
  position?: 'condition' | 'error_condition'
}) {
  const spec = useEditor((s) => s.spec)
  if (!catalog) return null
  const vars = (spec?.variables ?? []).filter((v) => v.name)
  const idents = catalog.identifiers.filter((e) => e.positions.includes(position))
  const fns = catalog.functions.filter((e) => e.positions.includes(position))
  if (!vars.length && !idents.length && !fns.length) return null
  return (
    <div className="formula-chips">
      {vars.length > 0 && (
        <ChipGroup title="变量">
          {vars.map((v) => (
            <button key={v.name} type="button" className="chip" title={v.label || v.type} onClick={() => onInsert(v.name)}>
              {v.name}
            </button>
          ))}
        </ChipGroup>
      )}
      {idents.length > 0 && (
        <ChipGroup title="词汇">
          {idents.map((e) => (
            <button
              key={e.name}
              type="button"
              className="chip reserved"
              title={`${e.label} · ${e.note}`}
              onClick={() => onInsert(INSERT_AS[e.name] ?? e.name)}
            >
              {INSERT_AS[e.name] ?? e.name}
            </button>
          ))}
        </ChipGroup>
      )}
      {fns.length > 0 && (
        <ChipGroup title="函数">
          {fns.map((e) => (
            <button
              key={e.name}
              type="button"
              className="chip fn"
              title={`${e.label} · ${e.note}`}
              onClick={() => onInsert(`${e.name}("…")`)}
            >
              {e.name}()
            </button>
          ))}
        </ChipGroup>
      )}
    </div>
  )
}

function ChipGroup({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <span className="chip-group">
      <span className="chip-title">{title}</span>
      {children}
    </span>
  )
}
