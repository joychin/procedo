import { create } from 'zustand';
import { produceWithPatches } from 'immer';
import { FormControlType } from '@/spec/enums';
import { closeMerge, record, redo as redoHistory, undo as undoHistory, type HistoryEntry, type HistoryMode } from '@/features/history';
import type { ControlTypeId, DataItem, FormControl, SheetContent, SheetViewType } from '@/spec/types';
import {
  accepts,
  applyFramework,
  applyTabHeads,
  clampSpan,
  collectSubtree,
  gridRows,
  insertControl,
  isSheet,
  locateControl,
  moveControl,
  previewMove,
  removeControls,
  resolvePlacement,
  spanOf,
  splitSpans,
  isFullRowType,
  type DropTarget,
  type Placement,
} from './layoutOps';
import { boundDataItemName } from './dataItems';
import { cloneSubtree, copyControlName, createControl, defaultControlType, type TabHead } from './factory';

/**
 * 表单设计器的状态。
 * - doc 是文档（表单属性 + 控件 + 布局），每次改动都是新对象，没改到的控件保持引用不变，
 *   所以画布和属性面板用选择器订阅时只会重渲染真正变化的部分。
 * - 撤销重做基于 immer 的 patches：每个历史条目记录一次改动和它的逆（见 features/history.ts）。
 * - selection、拖放过程状态放在同一个 store 里，但改它们不会动 doc。
 */

export type DragSource =
  | { kind: 'palette'; type: ControlTypeId }
  /** 拖动开始时把数据项本身带上，落点处理就不用再回面板里找 */
  | { kind: 'dataitem'; dataItemCode: string; dataItem?: DataItem }
  | { kind: 'canvas'; key: string };

/**
 * 拖动过程中的落点提示。画布上的每一行只认"属于自己的那条"：parentKey 和 rowIndex 都对上才画。
 */
export interface DropHint {
  /** 落点所在的容器；undefined 表示根布局 */
  parentKey?: string;
  /** 落点行的显示行号。指到底部空白区时等于行数 */
  rowIndex: number;
  /** 提示线画在这个 key 的控件前面；null 表示行尾 */
  beforeKey: string | null;
  /** true：在这一行下面画横条（这里会新起一行） */
  bar: boolean;
  /** 这一档会分到的栅格宽度（目标行放不下要平均分栏时才有）；拖动影子用它预览宽度 */
  span?: number;
}

export interface DesignerState {
  sheetCode: string | null;
  doc: SheetContent;
  selection: string[];
  view: SheetViewType;
  past: HistoryEntry[];
  future: HistoryEntry[];
  /** 相对上次保存是否有改动 */
  dirty: boolean;
  lastEditAt: number;

  /** 正在拖动的东西与当前落点（只在拖放过程中有值）。容器接不住这个类型时 dropTarget 为空 */
  drag: DragSource | null;
  dropTarget: DropTarget | null;
  dropHint: DropHint | null;

  /**
   * 添加控件（插入、粘贴）后自增一次：属性面板听到响动就把焦点交给"名称"输入框，
   * 拖进来就能直接改名。只在变化时起作用，值本身没有意义。
   */
  focusNameTick: number;

  load(sheetCode: string, doc: SheetContent): void;
  markSaved(): void;

  /** 改文档的统一入口。mode=merge 时按 mergeKey 合并到上一步。 */
  update(mutator: (doc: SheetContent) => SheetContent | void, mode?: HistoryMode, mergeKey?: string): void;
  /** 结束当前合并会话（输入框失焦、拖动松手时调用），之后的改动另起一步 */
  endMerge(): void;
  undo(): void;
  redo(): void;

  select(keys: string[]): void;
  selectKey(key: string, toggle?: boolean): void;
  clearSelection(): void;

  setView(view: SheetViewType): void;
  /** 新增控件。children 是跟着一起进来的子控件（标签页的每一页），不占布局位置 */
  insertControl(control: FormControl, target: DropTarget | null, children?: FormControl[]): void;
  moveControl(key: string, target: DropTarget | null): void;
  removeSelected(): void;
  duplicateSelected(): void;
  updateOptions(key: string, patch: Record<string, unknown>, mode?: HistoryMode, mergeKey?: string): void;
  /** 一批控件一起改同一个属性（多选批量编辑）。mode=merge 时带同一个 mergeKey 的连续改动合并成一步 */
  updateOptionsMulti(keys: readonly string[], patch: Record<string, unknown>, mode?: HistoryMode, mergeKey?: string): void;
  updateAttributes(patch: Record<string, unknown>, mode?: HistoryMode, mergeKey?: string): void;
  setSpan(key: string, span: number, mode?: HistoryMode): void;
  /** 多选批量调宽度。整行型控件跳过（它们的宽度是恒定的），一次改动记一步撤销 */
  setSpanMulti(keys: readonly string[], span: number): void;
  setFramework(framework: 1 | 2 | 3 | 4 | 5): void;

  setDrag(source: DragSource | null): void;
  /** 拖动过程中更新落点。容器接不住正在拖的类型时当作没有落点 */
  setDropTarget(target: DropTarget | null): void;

  /** 剪贴板 */
  copySelected(): void;
  /** 返回粘贴后需要新建数据项的控件 key */
  paste(): string[];
  hasClipboard(): boolean;
}

/** 剪贴板里存的是控件树的快照（每一项：[主控件, ...子控件]），粘贴时再统一换 key */
let clipboard: FormControl[][] = [];

/** 拖动时跟着指针走的"影子"对应的控件：画布上的就是它自己；面板里的按默认值现造一个 */
export function ghostControl(drag: DragSource, doc: SheetContent): FormControl | null {
  if (drag.kind === 'canvas') return doc.controls[drag.key] ?? null;
  const framework = doc.attributes.formFramework;
  if (drag.kind === 'dataitem') {
    const item = drag.dataItem;
    if (!item) return null;
    return createControl({ type: item.controlType ?? defaultControlType(item.propertyType), framework, dataItem: item }).control;
  }
  return createControl({ type: drag.type, framework }).control;
}

export const useDesigner = create<DesignerState>()((set, get) => ({
  sheetCode: null,
  doc: { attributes: { code: '', schemaCode: '', name: '', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 }, controls: {}, layout: [] },
  selection: [],
  view: 'web',
  past: [],
  future: [],
  dirty: false,
  lastEditAt: 0,
  drag: null,
  dropTarget: null,
  dropHint: null,
  focusNameTick: 0,

  load: (sheetCode, doc) => {
    clipboard = [];
    set({
      sheetCode,
      doc: JSON.parse(JSON.stringify(doc)) as SheetContent,
      selection: [],
      past: [],
      future: [],
      dirty: false,
      lastEditAt: 0,
      drag: null,
      dropTarget: null,
      dropHint: null,
      focusNameTick: 0,
      view: 'web',
    });
  },

  markSaved: () => set({ dirty: false }),

  update: (mutator, mode = 'push', mergeKey) => {
    const { doc, past, future } = get();
    const [next, patches, inverse] = produceWithPatches(doc as SheetContent, (draft) => mutator(draft as SheetContent));
    if (patches.length === 0) return;
    const history = record({ past, future }, patches, inverse, mode, mergeKey);
    set({ doc: next, past: history.past, future: history.future, dirty: true, lastEditAt: Date.now() });
  },

  endMerge: () => {
    const { past, future } = get();
    const history = closeMerge({ past, future });
    if (history.past !== past) set({ past: history.past });
  },

  undo: () => {
    const { past, future, doc } = get();
    const step = undoHistory(doc, { past, future });
    if (!step) return;
    set({ doc: step.doc, past: step.history.past, future: step.history.future, dirty: true, lastEditAt: Date.now() });
    // 撤销之后被选中的控件可能已经不存在了
    set({ selection: get().selection.filter((key) => !!get().doc.controls[key]) });
  },

  redo: () => {
    const { past, future, doc } = get();
    const step = redoHistory(doc, { past, future });
    if (!step) return;
    set({ doc: step.doc, past: step.history.past, future: step.history.future, dirty: true, lastEditAt: Date.now() });
    set({ selection: get().selection.filter((key) => !!get().doc.controls[key]) });
  },

  select: (keys) => set({ selection: keys.filter((key) => !!get().doc.controls[key]) }),

  selectKey: (key, toggle = false) => {
    const { selection } = get();
    if (toggle) {
      set({ selection: selection.includes(key) ? selection.filter((k) => k !== key) : [...selection, key] });
    } else {
      set({ selection: [key] });
    }
  },

  clearSelection: () => set({ selection: [] }),

  setView: (view) => set({ view }),

  insertControl: (control, target, children = []) => {
    get().update((doc) => insertControl(doc, control, target, get().view, children));
    // 新控件自动选中，并通知属性面板把焦点交给"名称"输入框（拖进来就能直接改名）
    set({ selection: [control.key], focusNameTick: get().focusNameTick + 1 });
  },

  moveControl: (key, target) => {
    const doc = moveControl(get().doc, key, target, get().view);
    get().update(() => doc, 'push', `move:${key}`);
    set({ selection: [key] });
  },

  removeSelected: () => {
    const { selection } = get();
    if (selection.length === 0) return;
    get().update((doc) => removeControls(doc, selection));
    set({ selection: [] });
  },

  duplicateSelected: () => {
    const { selection, doc, view } = get();
    const framework = doc.attributes.formFramework;
    const newKeys: string[] = [];
    let next = doc;
    for (const key of selection) {
      const [main, ...rest] = cloneSubtree(next, key, framework);
      if (!main) continue;
      // 副本起个带"（拷贝）"的名字，撞了就往后编号，画布上一眼能分清原件和副本
      main.options.name = copyControlName(next, key);
      // 副本插到原控件后面（同一个容器里）；这一行放不下就另起一行，不打乱别人的宽度
      const position = locateControl(next, key);
      const target: DropTarget | null = position ? { parentKey: position.parentKey, rowIndex: position.rowIndex, index: position.index + 1 } : null;
      next = insertControl(next, main, target, view, rest, false);
      newKeys.push(main.key);
    }
    if (newKeys.length === 0) return;
    get().update(() => next);
    set({ selection: newKeys });
  },

  // 下面三个直接改 draft：这样撤销记录里只存真正改动的字段，而不是整份文档的快照
  updateOptions: (key, patch, mode = 'push', mergeKey) => {
    const isTabs = get().doc.controls[key]?.type === FormControlType.Tabs && Array.isArray(patch.heads);
    get().update((doc) => {
      const control = doc.controls[key];
      if (!control) return;
      const { heads, ...rest } = isTabs ? patch : { heads: undefined, ...patch };
      Object.assign(control.options, rest);
      // 标签页的页签变了：每一页（TabsPanel 控件）跟着增删
      if (isTabs) applyTabHeads(doc, key, heads as TabHead[]);
    }, mode, mergeKey);
    // 删掉的页里的控件如果正被选中，选中的东西已经不在了
    if (isTabs) set({ selection: get().selection.filter((k) => !!get().doc.controls[k]) });
  },

  updateOptionsMulti: (keys, patch, mode = 'push', mergeKey) => {
    get().update((doc) => {
      for (const key of keys) {
        const control = doc.controls[key];
        if (control) Object.assign(control.options, patch);
      }
    }, mode, mergeKey);
  },

  updateAttributes: (patch, mode = 'push', mergeKey) => {
    get().update((doc) => {
      Object.assign(doc.attributes, patch);
    }, mode, mergeKey);
  },

  setSpan: (key, span, mode = 'merge') => {
    get().update((doc) => {
      const control = doc.controls[key];
      if (control) control.options.span = clampSpan(span);
    }, mode, `span:${key}`);
  },

  setSpanMulti: (keys, span) => {
    get().update((doc) => {
      for (const key of keys) {
        const control = doc.controls[key];
        // 整行型控件的宽度是恒定的，批量调宽时跳过
        if (control && !isFullRowType(control.type)) control.options.span = clampSpan(span);
      }
    }, 'push');
  },

  setFramework: (framework) => {
    get().update((doc) => applyFramework(doc, framework));
  },

  setDrag: (drag) => set({ drag, dropTarget: null, dropHint: null }),

  setDropTarget: (target) => {
    const state = get();
    const { drag, doc } = state;
    const clear = () => {
      if (state.dropTarget || state.dropHint) set({ dropTarget: null, dropHint: null });
    };
    if (!drag || !target) {
      clear();
      return;
    }
    const container = target.parentKey ? doc.controls[target.parentKey] : undefined;
    const type = draggedType(drag, doc);
    // 容器不能放进自己里面
    if (drag.kind === 'canvas' && target.parentKey && collectSubtree(doc, drag.key).includes(target.parentKey)) {
      clear();
      return;
    }
    // 子表只收普通字段、标签页里不能放标签页：接不住就当作没有落点
    if (container && type !== undefined && !accepts(container, type)) {
      clear();
      return;
    }
    // 业务模型里的数据项要进子表，必须是这个子表名下的子数据项（原版 canNotAddToSheet）
    if (isSheet(container) && drag.kind === 'dataitem' && drag.dataItem?.schemaCode && drag.dataItem.parentCode !== boundDataItemName(container)) {
      clear();
      return;
    }
    if (sameTarget(state.dropTarget, target)) return;
    set({ dropTarget: target, dropHint: computeHint(doc, drag, target, state.view) });
  },

  copySelected: () => {
    const { selection, doc } = get();
    clipboard = selection
      .map((key) => collectSubtree(doc, key).map((k) => JSON.parse(JSON.stringify(doc.controls[k])) as FormControl))
      .filter((list) => list.length > 0);
  },

  paste: () => {
    if (clipboard.length === 0) return [];
    const { doc, view } = get();
    const framework = doc.attributes.formFramework;
    const newKeys: string[] = [];
    let next = doc;
    for (const snapshot of clipboard) {
      const source = snapshot[0]!;
      const [main, ...rest] = cloneSubtree(asDoc(snapshot), source.key, framework);
      if (!main) continue;
      // 原来在某个容器里的，尽量还贴回那个容器（它还在、并且接得住）；否则贴到根布局末尾
      const parent = source.parentKey ? next.controls[source.parentKey] : undefined;
      const target: DropTarget | null =
        parent && accepts(parent, main.type) ? { parentKey: parent.key, rowIndex: gridRows(next, parent.key)?.length ?? 0, index: 0 } : null;
      next = insertControl(next, main, target, view, rest);
      newKeys.push(main.key);
    }
    get().update(() => next);
    set({ selection: newKeys, focusNameTick: get().focusNameTick + 1 });
    // 绑定数据项的控件，粘贴后要给新 key 各建一个数据项
    return newKeys.filter((key) => {
      const control = next.controls[key];
      return !!control && typeof control.options.dataItemName === 'string' && control.options.dataItemName === key;
    });
  },

  hasClipboard: () => clipboard.length > 0,
}));

/** 被拖的东西是什么类型（决定容器接不接得住） */
function draggedType(drag: DragSource, doc: SheetContent): ControlTypeId | undefined {
  if (drag.kind === 'canvas') return doc.controls[drag.key]?.type;
  if (drag.kind === 'dataitem') return drag.dataItem?.controlType ?? defaultControlType(drag.dataItem?.propertyType ?? 0);
  return drag.type;
}

function computeHint(doc: SheetContent, drag: DragSource, target: DropTarget, view: SheetViewType): DropHint | null {
  const draggedKey = drag.kind === 'canvas' ? drag.key : undefined;
  // 现造的控件只用于算宽度和默认值；画布拖动时影子就是它自己
  const ghost = drag.kind === 'canvas' ? null : ghostControl(drag, doc);
  let placement: Placement | null;
  if (drag.kind === 'canvas') {
    placement = previewMove(doc, drag.key, target, view);
  } else {
    if (!ghost) return null;
    placement = resolvePlacement(doc, ghost, target, view);
  }
  if (!placement) return null;
  const parentKey = placement.parentKey;

  if (parentKey && isSheet(doc.controls[parentKey])) {
    const keys = (doc.controls[parentKey]?.columns ?? []).filter((k) => k !== draggedKey);
    return { parentKey, rowIndex: 0, beforeKey: keys[placement.index] ?? null, bar: false };
  }
  const rows = gridRows(doc, parentKey) ?? doc.layout;
  if (placement.newRow) {
    // 横条画在用户正指着的那一行下面。previewMove 给出的行号已经是那一行；
    // 现造的控件拿到的是插入位置，往前一行才是。空网格时画在底部放置区上。
    const after = drag.kind === 'canvas' ? placement.rowIndex : Math.max(0, Math.min(placement.rowIndex - 1, rows.length - 1));
    return { parentKey, rowIndex: after, beforeKey: null, bar: true };
  }
  const keys = (rows[placement.rowIndex] ?? []).filter((k) => k !== draggedKey);
  // 占位洞按落点的宽度渲染：要分栏时是这一档分到的宽度，否则就是被拖控件自己的宽度
  const span = placement.split
    ? splitSpans(keys.length + 1)[Math.min(placement.index, keys.length)]
    : drag.kind === 'canvas'
      ? spanOf(doc.controls[drag.key], view)
      : spanOf(ghost!, view);
  return { parentKey, rowIndex: placement.rowIndex, beforeKey: keys[placement.index] ?? null, bar: false, span };
}

function sameTarget(a: DropTarget | null, b: DropTarget | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return a.parentKey === b.parentKey && a.rowIndex === b.rowIndex && a.index === b.index && !!a.newRow === !!b.newRow;
}

/** 把一组控件包成一个只有 controls 的文档，好交给 cloneSubtree 换 key */
function asDoc(controls: FormControl[]): SheetContent {
  return {
    attributes: { code: '', schemaCode: '', name: '', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 },
    controls: Object.fromEntries(controls.map((control) => [control.key, control])),
    layout: [],
  };
}
