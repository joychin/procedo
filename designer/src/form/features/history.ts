import { applyPatches, enablePatches, type Objectish, type Patch } from 'immer';

enablePatches();

/**
 * 文档类设计器共用的撤销重做：基于 immer 的 patches，每个历史条目记录一次改动和它的逆。
 * 文档每次改动都是新对象，没改到的部分保持引用不变，所以画布和属性面板可以按选择器只重渲染变化的部分。
 */

export type HistoryMode = 'push' | 'merge' | 'none';

export interface HistoryEntry {
  patches: Patch[];
  inverse: Patch[];
  /** 同一个 mergeKey 的连续改动会合并成一步（比如在一个输入框里连续打字） */
  mergeKey?: string;
}

export interface History {
  past: HistoryEntry[];
  future: HistoryEntry[];
}

export const HISTORY_LIMIT = 200;

/** 把一次改动记进历史。mode=merge 且上一步的 mergeKey 相同时并进上一步；mode=none 不留历史 */
export function record(history: History, patches: Patch[], inverse: Patch[], mode: HistoryMode = 'push', mergeKey?: string): History {
  if (mode === 'none') return history;
  const last = history.past[history.past.length - 1];
  if (mode === 'merge' && last && last.mergeKey && last.mergeKey === mergeKey) {
    return { past: [...history.past.slice(0, -1), { patches: [...last.patches, ...patches], inverse: [...inverse, ...last.inverse], mergeKey }], future: [] };
  }
  return { past: [...history.past, { patches, inverse, mergeKey }].slice(-HISTORY_LIMIT), future: [] };
}

/** 结束当前合并会话（输入框失焦、拖动松手时调用），之后的改动另起一步 */
export function closeMerge(history: History): History {
  const last = history.past[history.past.length - 1];
  if (!last || !last.mergeKey) return history;
  return { ...history, past: [...history.past.slice(0, -1), { patches: last.patches, inverse: last.inverse }] };
}

/** 撤销一步。没有可撤销的返回 null */
export function undo<T extends Objectish>(doc: T, history: History): { doc: T; history: History } | null {
  const last = history.past[history.past.length - 1];
  if (!last) return null;
  return { doc: applyPatches(doc, last.inverse), history: { past: history.past.slice(0, -1), future: [last, ...history.future].slice(0, HISTORY_LIMIT) } };
}

/** 重做一步。没有可重做的返回 null */
export function redo<T extends Objectish>(doc: T, history: History): { doc: T; history: History } | null {
  const first = history.future[0];
  if (!first) return null;
  return { doc: applyPatches(doc, first.patches), history: { past: [...history.past, first].slice(-HISTORY_LIMIT), future: history.future.slice(1) } };
}
