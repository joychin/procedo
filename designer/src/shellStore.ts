/** 统一外壳的状态：流程 / 表单双模式切换与当前打开的表单。
 *
 * 不引 router——设计器还要以 npm 包形态嵌进宿主页面（embed.tsx），
 * BrowserRouter 会和宿主路由打架；模式就是一行 zustand 状态。
 * 两个模式都保持挂载、切走时 CSS 隐藏：流程画布的缩放/撤销历史/打开状态原样保留。
 */

import { create } from 'zustand'

export type ShellMode = 'flow' | 'form'

type ShellState = {
  mode: ShellMode
  /** 表单模式下当前打开的表单 code；null = 表单列表 */
  sheetCode: string | null
  setMode: (mode: ShellMode) => void
  /** 打开表单设计器；sheetCode 为 null 时落在表单列表 */
  openForm: (sheetCode: string | null) => void
}

export const useShell = create<ShellState>()((set) => ({
  mode: 'flow',
  sheetCode: null,
  setMode: (mode) => set({ mode }),
  openForm: (sheetCode) => set({ mode: 'form', sheetCode }),
}))
