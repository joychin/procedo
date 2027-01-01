/** 应用入口:统一外壳(流程 / 表单双模式)+ 流程设计器常驻。
 *
 * 双模式都保持挂载、切走时 CSS 隐藏——流程画布的缩放/撤销历史/打开状态原样保留;
 * 表单设计器的文档在模块级 store 里,同样不丢。全局键盘按当前模式分发,互不越界。
 * 只读审计嵌入(readonly)没有表单模式——审计面只有流程视图。
 */

import { useEffect } from 'react'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { I18nextProvider } from 'react-i18next'
import { i18n } from './form/app/i18n'
import { useStore } from './store'
import { designerConfig } from './config'
import { useShell } from './shellStore'
import { FormMode } from './FormMode'
import { EmptyState } from './components/EmptyState'
import { Topbar } from './components/Topbar'
import { Palette } from './components/Palette'
import { Canvas } from './components/Canvas'
import { RightPanel } from './components/RightPanel'
import { PublishDialog } from './components/PublishDialog'
import { DryRunDialog } from './components/DryRunDialog'

function Toast() {
  const toast = useStore((s) => s.toast)
  if (!toast) return null
  return <div className="toast">{toast}</div>
}

function FlowDesigner() {
  const deleteSelection = useStore((s) => s.deleteSelection)
  const undo = useStore((s) => s.undo)
  const redo = useStore((s) => s.redo)
  const spec = useStore((s) => s.spec)
  const readonly = designerConfig.readonly()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (readonly) return // 只读审计:编辑类快捷键全部不响应
      // 外壳按模式分发键盘:表单模式下画布动作不响应(表单快捷键自有一套)
      if (useShell.getState().mode !== 'flow') return
      const tag = (e.target as HTMLElement | null)?.tagName
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
      // Ctrl+Z 在 typing 判定之后(review P1-6):输入框内的文本级撤销不得被
      // Spec 级 undo 劫持——修前 JSON Tab/公式框里 Cmd+Z 丢弃输入中内容
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        e.shiftKey ? redo() : undo()
        return
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
        e.preventDefault()
        void useStore.getState().saveNow()
        return
      }
      if (e.key === 'Escape') {
        useStore.getState().setPendingConnect(null)
        return
      }
      if (typing) return // 文本输入内其余按键不触发画布动作
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault()
        deleteSelection()
      }
    }
    window.addEventListener('keydown', onKey)
    // 手动保存模式:有未保存变更时关页/刷新给一次拦截提示
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      // readonly 无写路径不会 dirty;守卫兜底——审计页不弹「未保存」(review P0-2 连带)
      if (!designerConfig.readonly() && useStore.getState().dirty) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('beforeunload', onBeforeUnload)
    }
  }, [deleteSelection, undo, redo, readonly])

  return (
    <div className="designer procedo-designer">
      <Topbar />
      <div className="designer-main">
        {!spec ? (
          <EmptyState />
        ) : (
          <>
            {!readonly && <Palette />}
            <Canvas />
            {!readonly && <RightPanel />}
          </>
        )}
      </div>
      <PublishDialog />
      <DryRunDialog />
      <Toast />
    </div>
  )
}

/** 模式条:品牌 + 流程/表单两个页签 */
function ModeBar() {
  const mode = useShell((s) => s.mode)
  const setMode = useShell((s) => s.setMode)
  return (
    <div className="modebar">
      <span className="brand-name">procedo</span>
      <div className="modebar-tabs">
        <button className={`modebar-tab ${mode === 'flow' ? 'on' : ''}`} onClick={() => setMode('flow')}>
          流程设计
        </button>
        <button className={`modebar-tab ${mode === 'form' ? 'on' : ''}`} onClick={() => setMode('form')}>
          表单设计
        </button>
      </div>
    </div>
  )
}

export default function App() {
  const bootstrap = useStore((s) => s.bootstrap)
  const mode = useShell((s) => s.mode)
  const readonly = designerConfig.readonly()
  useEffect(() => {
    void bootstrap()
    // 深链:配置了 definitionCode 时挂载后直接打开该定义(审计插件常用入口)
    const code = designerConfig.definitionCode()
    if (code) void useStore.getState().openDefinition(code)
  }, [bootstrap])

  // 只读审计形态(宿主嵌入缺省):没有表单模式,行为与迁移前完全一致
  if (readonly) return <FlowDesigner />

  return (
    <ConfigProvider locale={zhCN}>
      {/* antd App 组件会渲染一层 div.ant-app——designer-host 给它接上高度链，
          否则 .procedo-designer{height:100%} 对着 auto 父高坍成内容高 */}
      <AntdApp className="procedo-designer-host">
        <I18nextProvider i18n={i18n}>
          <div className="procedo-designer designer-shell">
            <ModeBar />
            <div className={`shell-pane ${mode === 'flow' ? '' : 'is-hidden'}`}>
              <FlowDesigner />
            </div>
            <div className={`shell-pane ${mode === 'form' ? '' : 'is-hidden'}`}>
              <FormMode />
            </div>
          </div>
        </I18nextProvider>
      </AntdApp>
    </ConfigProvider>
  )
}
