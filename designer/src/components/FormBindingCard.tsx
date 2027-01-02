/** 节点的任务表单绑定卡:选已有表单 / 新建绑定 / 跳去表单设计器。
 *
 * 绑定存进节点扩展字段 ``properties.form``(FlowNode.properties 是引擎声明字段,
 * 随 Spec 往返无损)——表单不是引擎语义,内核零改动;宿主渲染表单时读这个键。
 * start = 发起表单,user_task = 办理表单。新建的表单自动绑定当前流程 code,
 * 表单的数据项面板会合并本流程的变量。
 */

import { useEffect, useState } from 'react'
import { useShell } from '../shellStore'
import { formApi } from '../form/data/api'
import type { FormSummary } from '../form/data/api'
import { useWorkspace } from '../form/data/workspaceStore'
import { useEditor } from '../core/EditorProvider'
import type { SpecNode } from '../types'

export function FormBindingCard({ node }: { node: SpecNode }) {
  const defInfo = useEditor((s) => s.defInfo)
  const mutate = useEditor((s) => s.mutate)
  const openForm = useShell((s) => s.openForm)
  const [forms, setForms] = useState<FormSummary[]>([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void formApi
      .list()
      .then(({ forms: list }) => setForms(list))
      .catch(() => setForms([]))
  }, [])

  const bound = typeof (node.properties as Record<string, unknown> | undefined)?.form === 'string'
    ? (node.properties as Record<string, unknown>).form as string
    : ''
  const boundName = forms.find((f) => f.code === bound)?.name || bound

  const bind = (code: string) => {
    mutate((draft) => {
      const target = draft.nodes.find((n) => n.code === node.code)
      if (target) target.properties = { ...(target.properties as Record<string, unknown> | undefined ?? {}), form: code }
    })
  }

  /** 新建一张绑定当前流程的表单并直接打开（流程挂了模型 → 表单归那个模型，字段来自模型） */
  const createAndBind = async () => {
    if (!defInfo) return
    setBusy(true)
    try {
      const workspace = useWorkspace.getState()
      if (workspace.status !== 'ready') await workspace.load()
      const model = useWorkspace.getState().models.find((m) => m.flows.includes(defInfo.code))
      const code = `form_${defInfo.code}_${Math.random().toString(36).slice(2, 7)}`
      const name = `${node.name || node.code}表单`
      await formApi.put({
        code,
        name,
        model_code: model?.code ?? null,
        flow_code: defInfo.code,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        data_items: [],
        sheet: {
          draft: {
            attributes: {
              code,
              schemaCode: model?.code ?? defInfo.code,
              name,
              layoutType: 'horizontal',
              borderMode: 'open',
              formFramework: 3,
            },
            controls: {},
            layout: [],
          },
          published: null,
          history: [],
        },
      })
      bind(code)
      // 刷新 store（表单/模型列表）——否则表单模式里找不到刚建的记录
      await useWorkspace.getState().load()
      openForm(code)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="field">
      <div className="field-label">
        <span>{node.kind === 'start' ? '发起表单' : '任务表单'}</span>
        <span className="opt">properties.form · 宿主按它渲染表单</span>
      </div>
      <div className="form-bind">
        <select
          value={bound}
          onChange={(e) => {
            const code = e.target.value
            if (code) bind(code)
            else {
              mutate((draft) => {
                const target = draft.nodes.find((n) => n.code === node.code)
                if (target) {
                  const props = { ...(target.properties as Record<string, unknown> | undefined ?? {}) }
                  delete props.form
                  target.properties = props
                }
              })
            }
          }}
        >
          <option value="">未绑定</option>
          {forms.map((f) => (
            <option key={f.code} value={f.code}>
              {f.name || f.code}
            </option>
          ))}
        </select>
        {bound ? (
          <button className="btn" onClick={() => openForm(bound)} title="在表单设计器里打开这张表单（数据项面板合并本流程变量）">
            设计表单
          </button>
        ) : (
          <button className="btn" disabled={busy} onClick={() => void createAndBind()} title="新建一张绑定当前流程的表单并打开设计器">
            新建表单
          </button>
        )}
      </div>
      {bound && boundName && (
        <div className="panel-note">已绑定「{boundName}」；表单字段即本流程变量的展示与采集面。</div>
      )}
    </div>
  )
}
