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
import { designerConfig, FORM_DESIGN_ENABLED } from './config'
import { useShell } from './shellStore'
import { readFlow, writeFlow } from './sessionMemory'
import { FormMode } from './FormMode'
import { ModelMode } from './ModelMode'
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

/** 模式条:品牌 + 模型/流程/表单三个页签(模型是底座,排最前) */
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

export default function App() {
  const bootstrap = useStore((s) => s.bootstrap)
  const mode = useShell((s) => s.mode)
  const readonly = designerConfig.readonly()
  useEffect(() => {
    const bootPrompt = bootstrap()
    // 深链:配置了 definitionCode 时挂载后直接打开该定义(审计插件常用入口)
    const code = designerConfig.definitionCode()
    if (code) {
      void useStore.getState().openDefinition(code)
    } else if (!readonly) {
      // 刷新恢复(可用性批):上次开着流程的,启动完成后重开(文件按 fileName,库按 code;
      // 文件被删/模式变了就静默落回空态,不弹错打扰)
      void bootPrompt.then(async () => {
        const saved = readFlow()
        if (!saved || useStore.getState().spec) return
        try {
          if (saved.source === 'file' && saved.fileName) await useStore.getState().openFile(saved.fileName)
          else if (saved.source === 'db') await useStore.getState().openDefinition(saved.code)
        } catch {
          /* 上次的流程不在了 → 留在空态 */
        }
      })
    }
    // 有打开/关闭流程动作时记下引用，供刷新恢复
    if (readonly) return
    return useStore.subscribe((state, prev) => {
      if (state.defInfo === prev.defInfo) return
      const info = state.defInfo
      if (!info || info.source === 'local') {
        writeFlow(null)
        return
      }
      writeFlow({
        source: info.source,
        fileName: info.source === 'file' ? info.fileName : null,
        code: info.code,
      })
    })
  }, [bootstrap, readonly])

  // 只读审计形态(宿主嵌入缺省):没有表单模式,行为与迁移前完全一致
  if (readonly) return <FlowDesigner />

  return (
    // antd 主题 token 对齐设计系统（docs/product/ui-system-design.md §3 / pui tokens.css）：
    // 品牌深蓝 #1456F0、飞书中性色阶、细描边、控件高 32 / 圆角 6 / Modal 圆角 12、13px 紧凑字号；
    // 两字按钮不自动插空格（「刷 新」→「刷新」）
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#1456f0',
          colorPrimaryHover: '#0f49d1',
          colorPrimaryActive: '#0c3da8',
          colorInfo: '#1456f0',
          colorLink: '#1456f0',
          colorLinkHover: '#0f49d1',
          colorSuccess: '#2ea121',
          colorWarning: '#ff8800',
          colorError: '#f54a45',
          colorText: '#1f2329',
          colorTextSecondary: '#646a73',
          colorTextTertiary: '#8f959e',
          colorTextQuaternary: '#bbbfc4',
          colorBorder: '#dee0e3',
          colorBorderSecondary: '#eff0f1',
          colorBgLayout: '#f5f6f7',
          colorFillAlter: '#f8f9fa',
          colorFillSecondary: '#f2f3f5',
          borderRadius: 6,
          borderRadiusSM: 4,
          borderRadiusLG: 8,
          fontSize: 13,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
          controlHeight: 32,
          controlHeightSM: 28,
          controlHeightLG: 40,
        },
        components: {
          Modal: { borderRadiusLG: 12 },
          Table: { headerBg: '#f8f9fa', headerColor: '#646a73', borderColor: '#eff0f1' },
        },
      }}
      button={{ autoInsertSpace: false }}
    >
      {/* antd App 组件会渲染一层 div.ant-app——designer-host 给它接上高度链，
          否则 .procedo-designer{height:100%} 对着 auto 父高坍成内容高 */}
      <AntdApp className="procedo-designer-host">
        <I18nextProvider i18n={i18n}>
          <div className="procedo-designer designer-shell">
            <ModeBar />
            <div className={`shell-pane ${mode === 'model' ? '' : 'is-hidden'}`}>
              <ModelMode />
            </div>
            <div className={`shell-pane ${mode === 'flow' ? '' : 'is-hidden'}`}>
              <FlowDesigner />
            </div>
            {FORM_DESIGN_ENABLED && (
              <div className={`shell-pane ${mode === 'form' ? '' : 'is-hidden'}`}>
                <FormMode />
              </div>
            )}
          </div>
        </I18nextProvider>
      </AntdApp>
    </ConfigProvider>
  )
}
