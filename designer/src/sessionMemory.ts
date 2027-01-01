/** 刷新恢复（可用性批）：记住上次所在的模式与打开的对象——刷新/重开页面回到原处。
 *
 * localStorage 两把键（按设计器本机源隔离，嵌包也不会和宿主撞名）：
 * - shell：所在模式 + 打开的表单/模型 code（模型/表单模式直接恢复）；
 * - flow：上次打开的流程（目录文件按 fileName 重开；库定义按 code 重开；本地文件不在列）。
 * 读出来的值都做形状校验，坏数据按「没有」处理。
 */

import type { ShellMode } from './shellStore'

export const SHELL_KEY = 'procedo.designer.shell.v1'
export const FLOW_KEY = 'procedo.designer.flow.v1'

export type PersistedShell = {
  mode: ShellMode
  sheetCode: string | null
  modelCode: string | null
}

export type PersistedFlow = {
  source: 'file' | 'db'
  fileName: string | null
  code: string
}

function safeGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function safeSet(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    /* 隐私模式/配额满：记住位置是锦上添花，写不进去不拦使用 */
  }
}

export function readShell(): PersistedShell | null {
  const raw = safeGet(SHELL_KEY)
  if (!raw) return null
  try {
    const data = JSON.parse(raw) as Partial<PersistedShell>
    if (data.mode !== 'model' && data.mode !== 'flow' && data.mode !== 'form') return null
    return {
      mode: data.mode,
      sheetCode: typeof data.sheetCode === 'string' ? data.sheetCode : null,
      modelCode: typeof data.modelCode === 'string' ? data.modelCode : null,
    }
  } catch {
    return null
  }
}

export function writeShell(value: PersistedShell): void {
  safeSet(SHELL_KEY, JSON.stringify(value))
}

export function readFlow(): PersistedFlow | null {
  const raw = safeGet(FLOW_KEY)
  if (!raw) return null
  try {
    const data = JSON.parse(raw) as Partial<PersistedFlow>
    if ((data.source !== 'file' && data.source !== 'db') || typeof data.code !== 'string' || !data.code) {
      return null
    }
    const fileName = typeof data.fileName === 'string' && data.fileName ? data.fileName : null
    if (data.source === 'file' && !fileName) return null
    return { source: data.source, fileName, code: data.code }
  } catch {
    return null
  }
}

export function writeFlow(value: PersistedFlow | null): void {
  safeSet(FLOW_KEY, value === null ? null : JSON.stringify(value))
}
