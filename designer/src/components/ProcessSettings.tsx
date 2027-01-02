/** 流程设置(空选态):流程名称 / 变量声明 / 入参契约 / 实例时限 / 消息启动 / 响应契约。
 *  从 RightPanel 拆出(该文件超 500 行);这些配置都是 ProcessDefinition 一等字段,
 *  PUT 草稿直接落库,后端零改动。折叠节与 JSON 映射框在 SectionKit(响应契约节共用)。 */

import { useEffect, useState } from 'react'
import type { ProcessVariable, Spec, StartMessageDecl } from '../types'
import { useStore } from '../store'
import { useShell } from '../shellStore'
import { useWorkspace } from '../form/data/workspaceStore'
import { variablesFromModelFields } from '../form/data/modelVars'
import type { ModelRecord } from '../form/data/api'
import { ResponseContractSection } from './ResponseContractSection'
import { Collapsible, JsonMappingField } from './SectionKit'

export function ProcessSettings({ spec }: { spec: Spec }) {
  const openDryRun = useStore((s) => s.openDryRun)
  return (
    <div>
      <PanelHead code={spec.code} />
      <NameField spec={spec} />
      <ModelSection spec={spec} />
      <FlowFieldsSection spec={spec} />
      <InputContractSection spec={spec} />
      <InstanceDeadlineSection spec={spec} />
      <StartOnMessageSection spec={spec} />
      <ResponseContractSection spec={spec} />
      <button className="btn btn-block" onClick={openDryRun}>▶ 试运行(按样例值预演路由)</button>
      <div className="panel-note">
        点击画布中的节点或连线编辑其属性;流程级配置随 Spec 保存,与 Spec JSON Tab 同源。
      </div>
    </div>
  )
}

function PanelHead({ code }: { code: string }) {
  return (
    <div className="panel-head">
      <div className="panel-head-row">
        <span className="panel-ico">⌂</span>
        <span className="panel-title">流程设置</span>
      </div>
      <div className="panel-code">{code}</div>
    </div>
  )
}

function NameField({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  return (
    <div className="field">
      <div className="field-label"><span>流程名称</span></div>
      <input
        value={spec.name}
        placeholder="给流程起个名字"
        onChange={(e) => mutate((draft) => { draft.name = e.target.value })}
      />
    </div>
  )
}

/* ── 业务模型(模型驱动:流程挂在模型上,模型字段同步成流程变量) ───── */

/** 数据项类型(DataItem.propertyType) → 流程变量类型 */
function varTypeOfDataItem(propertyType: number): ProcessVariable['type'] {
  if (propertyType === 2) return 'number' // 数值
  if (propertyType === 4) return 'boolean' // 逻辑
  if ([6, 8, 13, 15, 51, 61].includes(propertyType)) return 'list' // 附件/子表/复选/下拉多选/人员多选/部门多选
  return 'string'
}

function ModelSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const showToast = useStore((s) => s.showToast)
  const openModel = useShell((s) => s.openModel)
  const status = useWorkspace((s) => s.status)
  const load = useWorkspace((s) => s.load)
  const models = useWorkspace((s) => s.models)
  const linkFlowModel = useWorkspace((s) => s.linkFlowModel)
  useEffect(() => {
    if (status === 'loading') void load()
  }, [status, load])

  const model = models.find((m) => m.flows.includes(spec.code)) ?? null

  // 绑定模型即把流程字段同步为模型字段（模型驱动：字段定义唯一在模型上；保存流程写回定义）
  const onPick = (code: string) => {
    void (async () => {
      await linkFlowModel(spec.code, code || null)
      const picked = code ? models.find((m) => m.code === code) : null
      if (picked) {
        const next = variablesFromModelFields(picked.fields, spec.variables ?? [])
        mutate((draft) => {
          draft.variables = next
        })
        showToast(`流程字段已按模型「${picked.name}」同步（保存后写回定义）`)
      }
    })()
  }

  return (
    <div className="field">
      <div className="field-label">
        <span>所属模型</span>
        <span className="opt">模型是底座：表单字段与流程字段都来自模型</span>
      </div>
      <div className="form-bind">
        <select value={model?.code ?? ''} onChange={(e) => onPick(e.target.value)}>
          <option value="">未设置模型（手写流程变量）</option>
          {models.map((m) => (
            <option key={m.code} value={m.code}>
              {m.name}（{m.fields.length} 字段）
            </option>
          ))}
        </select>
        {model && (
          <button className="btn" onClick={() => openModel(model.code)} title="打开模型设计查看/编辑字段">
            模型设计
          </button>
        )}
      </div>
      {!model && (
        <div className="empty-sub">
          流程的字段来自所属模型：选一个模型，字段自动同步；未设模型时只能用手写的流程变量。
        </div>
      )}
    </div>
  )
}

/** 流程字段区：有模型时只读展示模型字段（字段定义在模型上，打开流程自动对账）；
 *  没有模型时退回旧的手写流程变量编辑器。 */
function FlowFieldsSection({ spec }: { spec: Spec }) {
  const status = useWorkspace((s) => s.status)
  const load = useWorkspace((s) => s.load)
  const models = useWorkspace((s) => s.models)
  useEffect(() => {
    if (status === 'loading') void load()
  }, [status, load])
  const model = models.find((m) => m.flows.includes(spec.code)) ?? null
  if (!model) return <VariablesSection spec={spec} />
  return <ModelFieldsSection model={model} />
}

function ModelFieldsSection({ model }: { model: ModelRecord }) {
  const fields = model.fields.filter((field) => !field.isSystem)
  return (
    <div className="field">
      <div className="field-label">
        <span>流程字段（来自模型）</span>
        <span className="opt">{fields.length} 个 · 定义在模型上改</span>
      </div>
      {fields.length === 0 ? (
        <div className="empty-sub">模型还没有字段——去「模型设计」加字段，打开流程时自动同步。</div>
      ) : (
        <div className="model-field-list">
          {fields.map((field) => (
            <span
              key={field.code}
              className="model-field-chip"
              title={`${field.name}（${field.code}）· ${VAR_TYPE_LABELS[varTypeOfDataItem(field.propertyType)]}`}
            >
              {field.name} <code>{field.code}</code>
            </span>
          ))}
        </div>
      )}
      <div className="empty-sub">
        连线条件、取人公式、试运行样例直接用这些字段；字段定义/必填在「模型设计」里改。
      </div>
    </div>
  )
}

/* ── 变量声明(条件/试运行/词汇点选的数据源) ─────────────────── */

const VAR_TYPE_LABELS: Record<ProcessVariable['type'], string> = {
  string: '文本',
  number: '数字',
  boolean: '是/否',
  list: '列表',
  object: '对象',
}

function VariablesSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const variables = spec.variables ?? []
  const setVar = (index: number, patch: Partial<ProcessVariable>) => {
    mutate((draft) => {
      draft.variables = [...(draft.variables ?? [])]
      draft.variables[index] = { ...draft.variables[index], ...patch }
    })
  }
  const removeVar = (index: number) => {
    mutate((draft) => {
      draft.variables = (draft.variables ?? []).filter((_, i) => i !== index)
    })
  }
  const addVar = () => {
    mutate((draft) => {
      draft.variables = [...(draft.variables ?? []), { name: '', type: 'string', label: '' }]
    })
  }
  return (
    <div className="field">
      <div className="field-label">
        <span>流程变量</span>
        <span className="opt">条件/试运行/词汇点选的数据源</span>
      </div>
      {variables.length === 0 && (
        <div className="empty-sub">
          未声明变量。声明后:连线条件可直接点选变量,「试运行」用样例值预演路由。
        </div>
      )}
      {variables.map((v, i) => (
        <div key={i} className="var-row">
          <input
            className="var-name"
            value={v.name}
            placeholder="变量名(如 amount)"
            onChange={(e) => setVar(i, { name: e.target.value.trim() })}
          />
          <select
            value={v.type}
            onChange={(e) => setVar(i, { type: e.target.value as ProcessVariable['type'] })}
          >
            {(Object.keys(VAR_TYPE_LABELS) as ProcessVariable['type'][]).map((t) => (
              <option key={t} value={t}>{VAR_TYPE_LABELS[t]}</option>
            ))}
          </select>
          <input
            className="var-label"
            value={v.label ?? ''}
            placeholder="显示名(可选)"
            onChange={(e) => setVar(i, { label: e.target.value })}
          />
          <VariableSampleInput value={v} onChange={(sample) => setVar(i, { sample })} />
          <button className="mini-btn" title="删除变量" onClick={() => removeVar(i)}>×</button>
        </div>
      ))}
      <button className="add-group" onClick={addVar}>＋ 添加变量</button>
    </div>
  )
}

/** 样例值输入:按变量类型给对应控件(string 文本 / number 数字 / boolean 下拉 / list·object JSON) */
function VariableSampleInput({ value, onChange }: {
  value: ProcessVariable
  onChange: (sample: unknown) => void
}) {
  if (value.type === 'boolean') {
    return (
      <select
        className="var-sample"
        value={value.sample === true ? 'true' : 'false'}
        onChange={(e) => onChange(e.target.value === 'true')}
        title="试运行样例值"
      >
        <option value="false">否</option>
        <option value="true">是</option>
      </select>
    )
  }
  if (value.type === 'number') {
    return (
      <input
        className="var-sample"
        type="number"
        value={value.sample == null ? '' : String(value.sample)}
        placeholder="样例值"
        onChange={(e) => onChange(e.target.value === '' ? undefined : Number(e.target.value))}
      />
    )
  }
  if (value.type === 'list' || value.type === 'object') {
    // 列表收数组、对象收非数组对象；其余输入视为无效(样例置空)
    const accept =
      value.type === 'list'
        ? (parsed: unknown) => Array.isArray(parsed)
        : (parsed: unknown) => typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed)
    const shown = value.sample != null && accept(value.sample) ? JSON.stringify(value.sample) : ''
    return (
      <input
        className="var-sample"
        value={shown}
        placeholder={value.type === 'list' ? '样例值,如 ["a","b"]' : '样例值,如 {"code":"a1"}'}
        onChange={(e) => {
          try {
            const parsed = JSON.parse(e.target.value)
            onChange(accept(parsed) ? parsed : undefined)
          } catch {
            onChange(undefined)
          }
        }}
      />
    )
  }
  return (
    <input
      className="var-sample"
      value={value.sample == null ? '' : String(value.sample)}
      placeholder="样例值"
      onChange={(e) => onChange(e.target.value === '' ? undefined : e.target.value)}
    />
  )
}

/* ── 入参契约(input JSON Schema;发起/提交/节点输出三边界按它校验) ── */

const VAR_TYPE_TO_JSON: Record<ProcessVariable['type'], string> = {
  string: 'string',
  number: 'number',
  boolean: 'boolean',
  list: 'array',
  object: 'object',
}

function InputContractSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const showToast = useStore((s) => s.showToast)
  const text = spec.input ? JSON.stringify(spec.input, null, 2) : ''
  const [draft, setDraft] = useState(text)
  const [bad, setBad] = useState(false)
  const apply = (value: string) => {
    setDraft(value)
    if (!value.trim()) {
      mutate((d) => { d.input = null })
      setBad(false)
      return
    }
    try {
      const parsed = JSON.parse(value)
      mutate((d) => { d.input = parsed })
      setBad(false)
    } catch {
      setBad(true)
    }
  }
  const skeleton = () => {
    const props: Record<string, unknown> = {}
    for (const v of spec.variables ?? []) {
      if (v.name) props[v.name] = { type: VAR_TYPE_TO_JSON[v.type] }
    }
    const obj = { type: 'object', properties: props }
    apply(JSON.stringify(obj, null, 2))
    showToast('已按变量声明生成契约骨架')
  }
  return (
    <Collapsible title="入参契约" hint={spec.input ? '已配置' : '未配置'}>
      <div className="field-desc">
        JSON Schema:发起时按它校验入参(三边界之一)。留空 = 不校验,随意传变量。
      </div>
      <textarea
        className={`json-area ${bad ? 'bad' : ''}`}
        rows={5}
        spellCheck={false}
        value={draft}
        placeholder='{"type":"object","properties":{"amount":{"type":"number"}}}'
        onChange={(e) => apply(e.target.value)}
      />
      {bad && <div className="json-bad">JSON 格式有误,修正后自动生效</div>}
      <button className="mini-btn" type="button" onClick={skeleton}>按变量声明生成骨架</button>
    </Collapsible>
  )
}

/* ── 实例时限(整单最大存活时间;到点按策略处置) ─────────────── */

const DEADLINE_STRATEGIES: [string, string][] = [
  ['mark', '仅打标继续跑'],
  ['cancel', '作废实例'],
  ['terminate', '终止实例'],
]

function InstanceDeadlineSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const deadline = spec.deadline ?? null
  const enabled = deadline != null
  return (
    <Collapsible title="实例时限" hint={enabled ? `启用 · ${deadline!.after_minutes} 分钟` : '未启用'}>
      <div className="field">
        <div className="field-label">
          <span>启用时限</span>
          <button
            type="button"
            className={`switch ${enabled ? 'on' : ''}`}
            onClick={() => mutate((d) => {
              d.deadline = enabled ? null : { after_minutes: 1440, strategy: 'mark' }
            })}
          >
            {enabled ? '已启用' : '未启用'}
          </button>
        </div>
        <div className="field-desc">
          发起时按分钟数物化截止时刻,到点按策略处置(暂停期间时钟冻结)。
        </div>
        {deadline && (
          <div className="var-row">
            <input
              type="number"
              min={1}
              value={deadline.after_minutes}
              onChange={(e) => {
                const v = Number(e.target.value)
                mutate((d) => { if (d.deadline) d.deadline.after_minutes = v > 0 ? v : 1 })
              }}
            />
            <select
              value={deadline.strategy}
              onChange={(e) => mutate((d) => {
                if (d.deadline) d.deadline.strategy = e.target.value as 'mark' | 'cancel' | 'terminate'
              })}
            >
              {DEADLINE_STRATEGIES.map(([v, label]) => (
                <option key={v} value={v}>{label}</option>
              ))}
            </select>
          </div>
        )}
      </div>
    </Collapsible>
  )
}

/* ── 消息启动(发布同名消息即发起实例;声明随定义发布生效) ────── */

function StartOnMessageSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const decls = spec.start_on_message ?? []
  const setDecl = (index: number, patch: Partial<StartMessageDecl>) => {
    mutate((draft) => {
      draft.start_on_message = [...(draft.start_on_message ?? [])]
      draft.start_on_message[index] = { ...draft.start_on_message[index], ...patch }
    })
  }
  const removeDecl = (index: number) => {
    mutate((draft) => {
      draft.start_on_message = (draft.start_on_message ?? []).filter((_, i) => i !== index)
    })
  }
  const addDecl = () => {
    mutate((draft) => {
      draft.start_on_message = [...(draft.start_on_message ?? []), { name: '' }]
    })
  }
  return (
    <Collapsible title="消息启动" hint={decls.length ? `${decls.length} 条声明` : '未声明'}>
      <div className="field-desc">
        发布该名消息即自动发起实例(如「报销单已提交」)。表达式求值于消息载荷(payload.*),实例尚不存在。
      </div>
      {decls.map((d, i) => (
        <div key={i} className="obj-array-item">
          <div className="obj-array-head">
            <span className="obj-array-no">#{i + 1}</span>
            <button className="mini-btn" title="删除声明" onClick={() => removeDecl(i)}>× 删除</button>
          </div>
          <div className="field">
            <div className="field-label"><span>消息名 *</span></div>
            <input
              value={d.name}
              placeholder="如 expense_submitted"
              onChange={(e) => setDecl(i, { name: e.target.value })}
            />
          </div>
          <div className="field">
            <div className="field-label"><span>关联键</span><span className="opt">可选,防串单</span></div>
            <input
              value={d.correlation_key ?? ''}
              placeholder="如 payload.order_no(载荷求值键==发布携带的 correlation_key 才命中)"
              onChange={(e) => setDecl(i, { correlation_key: e.target.value })}
            />
          </div>
          <div className="var-row">
            <input
              value={d.start_user ?? ''}
              placeholder="发起人(CEL,可选;缺省 message:消息名)"
              onChange={(e) => setDecl(i, { start_user: e.target.value })}
            />
            <input
              value={d.business_key ?? ''}
              placeholder="业务键(CEL,可选)"
              onChange={(e) => setDecl(i, { business_key: e.target.value })}
            />
          </div>
          <JsonMappingField
            label="输入映射(载荷 → 启动变量)"
            value={d.input_mappings ?? {}}
            onChange={(m) => setDecl(i, { input_mappings: m })}
          />
        </div>
      ))}
      <button className="add-group" onClick={addDecl}>＋ 添加消息启动声明</button>
    </Collapsible>
  )
}
