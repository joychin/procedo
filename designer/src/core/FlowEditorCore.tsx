/** 流程编辑器核心（framework 化拍板 1：从完整 App 抽出的可嵌入编辑器主体）。
 *
 * 组合：顶栏 / 空态与打开 / 调色板 / 画布 / 右侧面板 / 发布与试运行对话框，
 * 外加画布快捷键与关页拦截。状态全部来自 EditorProvider 注入的实例 store，
 * 引擎能力只经 adapter——本组件不知道 apiBase、不认识三模式外壳
 * （模型/表单面板由宿主经 shell 槽注入，见 useEditorShell）。
 *
 * antd Provider 由核心自带：任意宿主（含静态 import map 页面）挂上即得
 * 与设计器一致的主题 token。
 */

import { useEffect, useRef } from 'react'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import {
  useCanEdit,
  useEditor,
  useEditorInstance,
  useEditorShell,
  type EditorShellSlots,
} from './EditorProvider'
import type { EditorStoreApi } from './editorStore'
import type { Spec } from '../types'
import { Topbar } from './components/Topbar'
import { Palette } from './components/Palette'
import { Canvas } from './components/Canvas'
import { RightPanel } from './components/RightPanel'
import { EmptyState } from './components/EmptyState'
import { PublishDialog } from './components/PublishDialog'
import { DryRunDialog } from './components/DryRunDialog'

function Toast() {
  const toast = useEditor((s) => s.toast)
  if (!toast) return null
  return <div className="toast">{toast}</div>
}

/** 受控 spec 回灌：外层把受控值传回时经 notifyControlledSpec 做回声抑制 */
function ControlledSpecSync({ store, spec }: { store: EditorStoreApi; spec?: Spec }) {
  useEffect(() => {
    if (spec !== undefined) store.getState().notifyControlledSpec(spec)
  }, [store, spec])
  return null
}

function CanvasWithShortcuts({ keyboardGate }: { keyboardGate?: () => boolean }) {
  const editor = useEditorInstance()
  const editable = useCanEdit()
  const deleteSelection = useEditor((s) => s.deleteSelection)
  const undo = useEditor((s) => s.undo)
  const redo = useEditor((s) => s.redo)
  const hasSpec = useEditor((s) => s.spec != null)
  // gate 存 ref：外壳闭包每渲染都变，不进 effect 依赖
  const gateRef = useRef(keyboardGate ?? (() => true))

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!editable) return // 只读审计:编辑类快捷键全部不响应
      if (!gateRef.current()) return // 三模式外壳:仅 flow 模式响应画布动作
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
        void editor.getState().saveNow()
        return
      }
      if (e.key === 'Escape') {
        editor.getState().setPendingConnect(null)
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
      if (editable && editor.getState().dirty) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('beforeunload', onBeforeUnload)
    }
  }, [editor, deleteSelection, undo, redo, editable])

  return hasSpec ? <Canvas /> : null
}

export type FlowEditorCoreProps = {
  /** 外壳自持实例（App 复用同一实例做深链/刷新恢复）；缺省＝宿主直接传配置即可 */
  store: EditorStoreApi
  /** 受控 spec（与 defaultSpec 互斥；受控经 notifyControlledSpec 回灌） */
  spec?: Spec
  /** 外壳注入槽（节点面板扩展/流程面板扩展/模型归属标注/键盘门卫） */
  shell?: EditorShellSlots
  /** 环境引导完成后的接续动作（深链打开定义 / 刷新恢复） */
  afterBootstrap?: (store: EditorStoreApi) => void
}

export function FlowEditorCore({ store, spec, shell, afterBootstrap }: FlowEditorCoreProps) {
  const bootstrap = useEditor((s) => s.bootstrap)
  const bootstrapRef = useRef(afterBootstrap)
  bootstrapRef.current = afterBootstrap

  useEffect(() => {
    let alive = true
    void Promise.resolve(store.getState().bootstrap()).then(() => {
      if (alive) bootstrapRef.current?.(store)
    })
    return () => {
      alive = false
    }
  }, [store])

  return (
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
        <div className="designer procedo-designer">
          <ControlledSpecSync store={store} spec={spec} />
          <Topbar />
          <CoreBody />
          <PublishDialog />
          <DryRunDialog />
          <Toast />
        </div>
      </AntdApp>
    </ConfigProvider>
  )
}

/** 画布区主体：未打开 = 空态（打开/新建/拖入）；已打开 = 调色板 + 画布 + 右栏 */
function CoreBody() {
  const hasSpec = useEditor((s) => s.spec != null)
  const editable = useCanEdit()
  const shell = useEditorShell()
  if (!hasSpec) return <EmptyState />
  return (
    <div className="designer-main">
      {editable && <Palette />}
      <CanvasWithShortcuts keyboardGate={shell?.keyboardGate} />
      {editable && <RightPanel />}
    </div>
  )
}
