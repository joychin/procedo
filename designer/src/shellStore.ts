/** 统一外壳的状态：模型 / 流程 / 表单三模式切换与当前打开的对象。
 *
 * 三模式顺序＝模型（业务对象·字段）→ 流程 → 表单：模型是底座，表单从模型字段长出来、
 * 流程挂在模型上（面向对象 / 模型驱动，对齐飞书 aPaaS 与procedo）。
 * 不引 router——设计器还要以 npm 包形态嵌进宿主页面（embed.tsx），
 * BrowserRouter 会和宿主路由打架；模式就是一行 zustand 状态。
 * 各模式面板都保持挂载、切走时 CSS 隐藏：流程画布的缩放/撤销历史/打开状态原样保留。
 */

import { create } from 'zustand'
import { readShell, writeShell } from './sessionMemory'

export type ShellMode = 'model' | 'flow' | 'form'

type ShellState = {
  mode: ShellMode
  /** 表单模式下当前打开的表单 code；null = 表单列表 */
  sheetCode: string | null
  /** 模型模式下当前打开的模型 code；null = 模型列表 */
  modelCode: string | null
  setMode: (mode: ShellMode) => void
  /** 打开表单设计器；sheetCode 为 null 时落在表单列表 */
  openForm: (sheetCode: string | null) => void
  /** 打开模型详情；modelCode 为 null 时落在模型列表 */
  openModel: (modelCode: string | null) => void
}

// 刷新恢复：初始值取上次记住的模式/打开对象（没有就落流程空态）
const initial = readShell()

export const useShell = create<ShellState>()((set, get) => {
  const remember = () => {
    const { mode, sheetCode, modelCode } = get()
    writeShell({ mode, sheetCode, modelCode })
  }
  return {
    mode: initial?.mode ?? 'flow',
    sheetCode: initial?.sheetCode ?? null,
    modelCode: initial?.modelCode ?? null,
    setMode: (mode) => {
      set({ mode })
      remember()
    },
    openForm: (sheetCode) => {
      set({ mode: 'form', sheetCode })
      remember()
    },
    openModel: (modelCode) => {
      set({ mode: 'model', modelCode })
      remember()
    },
  }
})