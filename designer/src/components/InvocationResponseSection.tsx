/** 调用方式 × 流程响应契约(ProcessDefinition 一等字段 invocation / response)。
 *  同步调用:纯自动流程在启动命令内跑完,REST `sync:true` 直接拿回结果信封
 *  {outcome, code, message, data};含人工任务/等待则返回 202 交调用方轮询。 */

import { useState } from 'react'
import type { FlowResponse, Spec } from '../types'
import { useStore } from '../store'
import { Collapsible, JsonMappingField } from './SectionKit'

const INVOCATIONS: [Spec['invocation'] & string, string, string][] = [
  ['auto', '自动(缺省)', '既能同步也能异步:同步请求下跑完即返回结果,否则 202'],
  ['sync', '仅同步', '承诺启动命令内跑完——含人工任务/等待节点校验报错'],
  ['async', '仅异步', '同步请求被拒(422);适合审批等长流程'],
]

export function InvocationResponseSection({ spec }: { spec: Spec }) {
  return (
    <>
      <InvocationSection spec={spec} />
      <ResponseSection spec={spec} />
    </>
  )
}

function InvocationSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const current = spec.invocation ?? 'auto'
  const hint = INVOCATIONS.find(([v]) => v === current)?.[1] ?? current
  return (
    <Collapsible title="调用方式" hint={hint}>
      <div className="field-desc">
        声明这个流程怎么被调用。同步 = 调用方发起后当场拿到结果(REST body.sync=true);
        流程里有人工任务或等待节点就不可能同步返回。
      </div>
      <select
        value={current}
        onChange={(e) => mutate((d) => { d.invocation = e.target.value as Spec['invocation'] })}
      >
        {INVOCATIONS.map(([v, label]) => (
          <option key={v} value={v}>{label}</option>
        ))}
      </select>
      <div className="field-desc">{INVOCATIONS.find(([v]) => v === current)?.[2]}</div>
    </Collapsible>
  )
}

function ResponseSection({ spec }: { spec: Spec }) {
  const mutate = useStore((s) => s.mutate)
  const response = spec.response ?? null
  const enabled = response != null
  const set = (patch: Partial<FlowResponse>) => mutate((d) => {
    if (d.response) d.response = { ...d.response, ...patch }
  })
  return (
    <Collapsible
      title="响应契约"
      hint={enabled ? `${Object.keys(response!.mappings ?? {}).length} 个输出字段` : '未配置(结果只有默认信封)'}
    >
      <div className="field">
        <div className="field-label">
          <span>自定义响应</span>
          <button
            type="button"
            className={`switch ${enabled ? 'on' : ''}`}
            onClick={() => mutate((d) => {
              d.response = enabled
                ? null
                : { mappings: {}, data_schema: null, code: '', message: '' }
            })}
          >
            {enabled ? '已启用' : '未启用'}
          </button>
        </div>
        <div className="field-desc">
          流程结束时返回给调用方的结果:业务结果(成功/失败,在结束节点上设)+ 响应码/描述 + 输出数据。
        </div>
      </div>
      {response && (
        <>
          <div className="var-row">
            <input
              value={response.code ?? ''}
              placeholder="默认响应码(空=成功 0 / 失败 1)"
              onChange={(e) => set({ code: e.target.value })}
            />
            <input
              value={response.message ?? ''}
              placeholder="默认响应描述(空=success / failure)"
              onChange={(e) => set({ message: e.target.value })}
            />
          </div>
          <JsonMappingField
            label="输出数据(字段名 → CEL 表达式;结束时刻按流程变量求值)"
            value={response.mappings ?? {}}
            onChange={(m) => set({ mappings: m })}
          />
          <SchemaField
            value={response.data_schema ?? null}
            onChange={(schema) => set({ data_schema: schema })}
          />
        </>
      )}
    </Collapsible>
  )
}

function SchemaField({ value, onChange }: {
  value: Record<string, unknown> | null
  onChange: (next: Record<string, unknown> | null) => void
}) {
  const [text, setText] = useState(() => (value ? JSON.stringify(value, null, 2) : ''))
  const [bad, setBad] = useState(false)
  return (
    <div className="field">
      <div className="field-label"><span>输出数据的 JSON Schema</span><span className="opt">可选</span></div>
      <textarea
        className={`json-area ${bad ? 'bad' : ''}`}
        rows={4}
        spellCheck={false}
        value={text}
        placeholder='{"type":"object","properties":{"amount":{"type":"number"}}}'
        onChange={(e) => {
          const t = e.target.value
          setText(t)
          if (!t.trim()) {
            onChange(null)
            setBad(false)
            return
          }
          try {
            const parsed = JSON.parse(t)
            onChange(parsed && typeof parsed === 'object' ? parsed : null)
            setBad(false)
          } catch {
            setBad(true)
          }
        }}
      />
      {bad && <div className="json-bad">JSON 格式有误,修正后自动生效</div>}
    </div>
  )
}
