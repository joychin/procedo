/** 所属模型 + 显式「从模型导入字段」（外壳侧组件，framework 化拍板 3）。
 *
 * 旧口径（已废止）：流程挂模型后打开即自动对账同步流程变量。
 * 新口径：流程 JSON 自洽——绑定模型只记归属关系；字段进入流程变量必须经
 * 「从模型导入字段」显式动作（覆盖现有流程变量，撤销可回）。
 * 本组件属于三模式工作台外壳：workspaceStore / shellStore 只在这里出现。
 */

import { useEffect, useState } from 'react'
import { message } from 'antd'
import { useEditor, useEditorInstance } from '../core/EditorProvider'
import { useShell } from '../shellStore'
import { useWorkspace } from '../form/data/workspaceStore'
import { variablesFromModelFields } from '../form/data/modelVars'
import { sameModelFlowVars } from '../form/data/modelVars'

export function ModelSection({ code }: { code: string }) {
  const editor = useEditorInstance()
  const spec = useEditor((s) => s.spec)
  const mutate = useEditor((s) => s.mutate)
  const showToast = useEditor((s) => s.showToast)
  const openModel = useShell((s) => s.openModel)
  const status = useWorkspace((s) => s.status)
  const load = useWorkspace((s) => s.load)
  const models = useWorkspace((s) => s.models)
  const linkFlowModel = useWorkspace((s) => s.linkFlowModel)
  // 防抖不必要：导入是显式按钮动作，busy 只拦双击
  const [importing, setImporting] = useState(false)

  useEffect(() => {
    if (status === 'loading') void load()
  }, [status, load])

  const model = models.find((m) => m.flows.includes(code)) ?? null

  const onPick = (modelCode: string) => {
    void (async () => {
      await linkFlowModel(code, modelCode || null)
      showToast(modelCode ? `已绑定模型（字段经「从模型导入」显式进入流程变量）` : '已解绑模型')
    })()
  }

  /** 显式导入：模型字段覆盖流程变量（同名变量保留样例值）；一条撤销记录可回 */
  const importFields = () => {
    if (!model || !spec) return
    setImporting(true)
    try {
      const next = variablesFromModelFields(model.fields, spec.variables ?? [])
      if (sameModelFlowVars(spec.variables, next)) {
        message.info(`模型「${model.name}」字段与流程变量已一致，无需导入`)
        return
      }
      mutate((draft) => {
        draft.variables = next
      })
      showToast(`已从模型「${model.name}」导入 ${next.length} 个字段（覆盖流程变量，Ctrl+Z 可撤销）`)
    } finally {
      setImporting(false)
    }
  }

  if (!spec || spec.code !== code) return null
  return (
    <div className="field">
      <div className="field-label">
        <span>所属模型</span>
        <span className="opt">可选：字段经「从模型导入」显式进入流程变量</span>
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
        <button className="btn" disabled={!model || importing} onClick={importFields} title="把模型字段导入为流程变量（覆盖现有流程变量）">
          从模型导入字段
        </button>
      </div>
      <div className="empty-sub">
        流程变量与本面板编辑的是同一份数据；绑模型只记归属，导入前流程字段不受模型影响。
      </div>
    </div>
  )
}
