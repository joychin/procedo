/** 应用外壳（framework 化拍板 1：App 只做模式切换与装配，流程编辑进核心）。
 *
 * 外壳职责：模式页签（模型/流程，表单按 FORM_DESIGN_ENABLED 开关）、装配流程编辑器实例（HTTP adapter +
 * capabilities + 外壳注入槽）、深链打开与刷新恢复、会话记忆。
 * 流程编辑的全部状态在 core/editorStore 的实例 store 里；core/ 不回引本文件。
 */

import { useEffect, useMemo } from 'react'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { I18nextProvider } from 'react-i18next'
import { i18n } from './form/app/i18n'
import { designerConfig, FORM_DESIGN_ENABLED } from './config'
import { useShell } from './shellStore'
import { readFlow, writeFlow } from './sessionMemory'
import { FormMode } from './FormMode'
import { ModelMode } from './ModelMode'
import { useWorkspace } from './form/data/workspaceStore'
import { FlowEditorCore } from './core/FlowEditorCore'
import {
  EditorProvider,
  useEditorInstance,
  type EditorContextValue,
  type EditorShellSlots,
} from './core/EditorProvider'
import { createEditorStore, type EditorStoreApi } from './core/editorStore'
import { capabilitiesForMode } from './core/contract'
import { createHttpDesignerAdapter } from './core/httpAdapter'
import type { SpecNode } from './types'
import { FormBindingCard } from './components/FormBindingCard'
import { ModelSection } from './components/ModelSection'

/** 模式页签:品牌 + 模型/流程页签（FORM_DESIGN_ENABLED=true 时含表单设计；模型排最前） */
function ModeBar() {
  const mode = useShell((s) => s.mode)
  const setMode = useShell((s) => s.setMode)
  const tabs: Array<{ key: 'model' | 'flow' | 'form'; label: string }> = [
    { key: 'model', label: '模型设计' },
    { key: 'flow', label: '流程设计' },
    ...(FORM_DESIGN_ENABLED ? [{ key: 'form' as const, label: '表单设计' }] : []),
  ]
  return (
    <div className="modebar">
      <span className="brand-name">procedo</span>
      <div className="modebar-tabs">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            className={`modebar-tab ${mode === tab.key ? 'on' : ''}`}
            onClick={() => setMode(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/** 节点面板注入槽：表单绑定卡只在表单设计开启时、对 start / user_task 出现（表单是外壳能力） */
function nodePanelSlot(ctx: { node: Record<string, unknown>; code: string; kind: string }) {
  if (!FORM_DESIGN_ENABLED || (ctx.kind !== 'start' && ctx.kind !== 'user_task')) return null
  return <FormBindingCard node={ctx.node as SpecNode} />
}

/** 刷新恢复 + 深链（外壳职责）：引导完成后按 definitionCode / 会话记忆接续 */
function afterBootstrap(store: EditorStoreApi) {
  const code = designerConfig.definitionCode()
  if (code) {
    void store.getState().openDefinition(code)
    return
  }
  if (designerConfig.readonly()) return
  const saved = readFlow()
  if (!saved || store.getState().spec) return
  void (async () => {
    try {
      if (saved.source === 'file' && saved.fileName) await store.getState().openFile(saved.fileName)
      else if (saved.source === 'db') await store.getState().openDefinition(saved.code)
    } catch {
      /* 上次的流程不在了 → 留在空态 */
    }
  })()
}

/** 会话记忆跟随：打开/关闭流程时记录引用（外壳职责，core 不碰 sessionMemory） */
function FlowMemoryKeeper() {
  const editor = useEditorInstance()
  useEffect(
    () =>
      editor.subscribe((state, prev) => {
        if (state.defInfo === prev.defInfo) return
        const info = state.defInfo
        if (!info || info.source === 'local' || info.source === 'memory') {
          writeFlow(null)
          return
        }
        writeFlow({
          source: info.source === 'file' ? 'file' : 'db',
          fileName: info.source === 'file' ? info.fileName : null,
          code: info.code,
        })
      }),
    [editor],
  )
  return null
}

/** 预取流程→模型名映射（打开对话框的归属标注；模型清单取不到就空表） */
function useFlowModelNames(enabled: boolean): Record<string, string> {
  // selector 恒取稳定引用（字面量新数组会触发 uSES 无限渲染——React #185）
  const models = useWorkspace((s) => s.models)
  return useMemo(() => {
    if (!enabled) return {}
    const map: Record<string, string> = {}
    for (const model of models) {
      for (const flowCode of model.flows) map[flowCode] = model.name || model.code
    }
    return map
  }, [enabled, models])
}

export default function App() {
  const mode = useShell((s) => s.mode)
  const readonly = designerConfig.readonly()
  const flowModelNames = useFlowModelNames(!readonly)

  // 流程编辑器实例（外壳自持：ModelMode 跨模式打开流程、刷新恢复都走同一实例）
  const { store, ctx, shellSlots } = useMemo(() => {
    const adapter = createHttpDesignerAdapter({ apiBase: designerConfig.apiBase() })
    const createdStore = createEditorStore({
      adapter,
      capabilities: capabilitiesForMode(readonly ? 'readonly' : 'edit'),
    })
    const slots: EditorShellSlots = {
      nodePanel: nodePanelSlot,
      processPanel: (c) => <ModelSection code={c.code} />,
      flowModelNames,
      keyboardGate: () => useShell.getState().mode === 'flow',
    }
    const value: EditorContextValue = {
      store: createdStore,
      adapter,
      capabilities: createdStore.getInitialState().capabilities,
      shell: slots,
    }
    return { store: createdStore, ctx: value, shellSlots: slots }
  }, [readonly, flowModelNames])

  // 只读审计形态(宿主嵌入缺省):没有模式条,只有流程视图
  if (readonly) {
    return (
      <EditorProvider value={ctx}>
        <FlowMemoryKeeper />
        <FlowEditorCore store={store} shell={shellSlots} afterBootstrap={afterBootstrap} />
      </EditorProvider>
    )
  }

  return (
    // antd 主题 token 现由 FlowEditorCore 自带（核心自足）；这里的 Provider 覆盖模型/表单两模式
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
      {/* antd App 组件会渲染一层 div.ant-app——designer-host 给它接上高度链 */}
      <AntdApp className="procedo-designer-host">
        <I18nextProvider i18n={i18n}>
          <EditorProvider value={ctx}>
            <FlowMemoryKeeper />
            <div className="procedo-designer designer-shell">
              <ModeBar />
              <div className={`shell-pane ${mode === 'model' ? '' : 'is-hidden'}`}>
                <ModelMode />
              </div>
              <div className={`shell-pane ${mode === 'flow' ? '' : 'is-hidden'}`}>
                <FlowEditorCore store={store} shell={shellSlots} afterBootstrap={afterBootstrap} />
              </div>
              {FORM_DESIGN_ENABLED && (
                <div className={`shell-pane ${mode === 'form' ? '' : 'is-hidden'}`}>
                  <FormMode />
                </div>
              )}
            </div>
          </EditorProvider>
        </I18nextProvider>
      </AntdApp>
    </ConfigProvider>
  )
}
