import { produce, type Draft } from 'immer';
import { FormControlType, GRID_COLUMNS, type FormFramework } from '@/spec';
import type { ControlTypeId, FormControl, SheetContent, SheetViewType } from '@/spec/types';
import type { TabHead } from './factory';
import { controlAllowsInSheet, controlIsFullRow } from './controlMeta';

/**
 * 布局操作：全是 (doc) => doc 的纯函数，内部用 immer。
 * 画布拖动时用它们算提示线的位置，松手后由 store 正式提交（进撤销历史）。
 *
 * 嵌套规则（与原版一致）：所有控件都放在同一个扁平的 controls 里，
 * - 表单容器、标签页的每一页有自己的行布局 control.layout，里面的控件 parentKey 指向它
 * - 子表 control.columns 是列控件的 key 列表，列控件的 parentKey 指向子表
 * - 标签页 control.panels 是每一页（TabsPanel 控件）的 key
 */

export const MAX_COLUMNS = GRID_COLUMNS;

/** 落点：放进哪个容器、第几行、第几个位置 */
export interface DropTarget {
  /** 容器的 key（表单容器、标签页面板、子表）；不填表示表单的根布局 */
  parentKey?: string;
  rowIndex: number;
  index: number;
  /** true：在这一行下面新起一行（指针指到行底部的"另起一行"边缘带、或底部空白区）。
   *  不填时指到已有行的中部，放不下就和这一行平均分栏。 */
  newRow?: boolean;
}

type Doc = SheetContent;
type Rows = string[][];

/** "." 是原版里的换行标记，占 0 宽 */
export function isLineBreak(key: string): boolean {
  return key === '.';
}

/** 有自己的一行一行布局的控件：表单容器、标签页的每一页 */
type TypeOf<K extends keyof typeof FormControlType> = (typeof FormControlType)[K];
export type GridContainer = FormControl & { type: TypeOf<'FormContainer'> | TypeOf<'TabsPanel'> };
/** 子表 */
export type SheetControl = FormControl & { type: TypeOf<'Sheet'> };

export function isGridContainer(control: FormControl | undefined): control is GridContainer {
  return control?.type === FormControlType.FormContainer || control?.type === FormControlType.TabsPanel;
}

export function isSheet(control: FormControl | undefined): control is SheetControl {
  return control?.type === FormControlType.Sheet;
}

/** 能往里面放控件的：容器、标签页面板、子表 */
export function isDropContainer(control: FormControl | undefined): control is FormControl {
  return isGridContainer(control) || isSheet(control);
}

/** 子表的列只能是普通字段（原版 canNotAddToSheet 的反面；扩展控件看插件声明） */
export function canBeSheetColumn(type: ControlTypeId): boolean {
  return controlAllowsInSheet(type);
}

/** 容器接不接受这个类型的控件。不传容器就是根布局，什么都收。 */
export function accepts(container: FormControl | undefined, type: ControlTypeId): boolean {
  if (!container) return true;
  if (isSheet(container)) return canBeSheetColumn(type);
  // 标签页里不能再放标签页
  if (container.type === FormControlType.TabsPanel) return type !== FormControlType.Tabs;
  return true;
}

/** 控件占的栅格宽度。移动端视图下一律占满一行。 */
export function spanOf(control: FormControl | undefined, view: SheetViewType): number {
  if (view === 'mobile') return MAX_COLUMNS;
  const span = control?.options?.span;
  return typeof span === 'number' && span > 0 ? Math.min(MAX_COLUMNS, Math.round(span)) : MAX_COLUMNS;
}

/** 整行型控件 + 表单容器、网页嵌入：里面是 24 栅格，挤在一列里没法排 */
export function isFullRowType(type: ControlTypeId): boolean {
  if (controlIsFullRow(type)) return true;
  // 内置的表单容器和网页嵌入里是 24 栅格，挤在一列里没法排
  return type === FormControlType.FormContainer || type === FormControlType.Iframe;
}

export function isFullRow(control: FormControl | undefined): boolean {
  return !!control && isFullRowType(control.type);
}

/** 这一行已占用的宽度。excludeKey 用来排除正在拖动、还没真正移走的那个控件。 */
export function rowWidth(row: readonly string[], controls: Record<string, FormControl>, view: SheetViewType, excludeKey?: string): number {
  let width = 0;
  for (const key of row) {
    if (isLineBreak(key) || key === excludeKey) continue;
    width += spanOf(controls[key], view);
  }
  return width;
}

/** 某个网格容器（不传就是根布局）的行 */
export function gridRows(doc: Doc, parentKey?: string): Rows | null {
  if (!parentKey) return doc.layout;
  const container = doc.controls[parentKey];
  return isGridContainer(container) && Array.isArray(container.layout) ? container.layout : null;
}

function columnsOf(doc: Doc, sheetKey: string): string[] {
  return doc.controls[sheetKey]?.columns ?? [];
}

/** 控件现在在哪：哪个容器、第几行（子表算第 0 行）、第几个 */
export function locateControl(doc: Doc, key: string): DropTarget | null {
  const control = doc.controls[key];
  if (!control) return null;
  const parentKey = control.parentKey;
  if (parentKey && isSheet(doc.controls[parentKey])) {
    const index = columnsOf(doc, parentKey).indexOf(key);
    return index >= 0 ? { parentKey, rowIndex: 0, index } : null;
  }
  const rows = gridRows(doc, parentKey);
  if (!rows) return null;
  for (let rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    const index = rows[rowIndex]!.indexOf(key);
    if (index >= 0) return parentKey ? { parentKey, rowIndex, index } : { rowIndex, index };
  }
  return null;
}

/** 这个控件和它底下所有的子控件（容器里的、标签页里的、子表列） */
export function collectSubtree(doc: Doc, key: string): string[] {
  const out: string[] = [];
  const walk = (current: string) => {
    const control = doc.controls[current];
    if (!control || out.includes(current)) return;
    out.push(current);
    // 标签页的每一页：panels 和页签上的 key 是同一批，两处都看一遍，免得数据不一致时漏删
    const heads = control.type === FormControlType.Tabs && Array.isArray(control.options.heads) ? (control.options.heads as Array<{ key?: string }>) : [];
    for (const child of [...(control.layout ?? []).flat(), ...(control.panels ?? []), ...(control.columns ?? []), ...heads.map((head) => head.key)]) {
      if (child) walk(child);
    }
  };
  walk(key);
  return out;
}

/** 实际落点。newRow=true 表示这里会插入一个新行；split=true 表示这一行要平均分栏。 */
export interface Placement extends DropTarget {
  newRow: boolean;
  split?: boolean;
}

/** n 个控件平分 24 栏，余数从左往右一个一个补 */
export function splitSpans(count: number): number[] {
  const base = Math.floor(MAX_COLUMNS / Math.max(1, count));
  const remainder = MAX_COLUMNS - base * Math.max(1, count);
  return Array.from({ length: count }, (_, i) => base + (i < remainder ? 1 : 0));
}

/** 这一行能不能分栏：整行型控件要独占一行，不参与。'.' 换行标记不占宽度，无所谓。 */
function canSplitRow(row: readonly string[], controls: Record<string, FormControl>, excludeKey?: string): boolean {
  return row.every((key) => isLineBreak(key) || key === excludeKey || !isFullRow(controls[key]));
}

/** resolveInsertion 的可选项 */
interface InsertionOptions {
  /** 排除正在拖动、还没真正移走的控件 */
  excludeKey?: string;
  /** false：目标行放不下就另起一行，不动这一行里已有控件的宽度（再制用） */
  allowSplit?: boolean;
  /** 拖进来的控件能不能参与分栏：整行型控件独占一行，不可以 */
  splittable?: boolean;
}

/**
 * 落点规范化：
 * - 子表：按位置插进列里，没有宽度限制
 * - target.newRow：在目标行下面新起一行（rowIndex 允许 -1，表示插在最前面）
 * - 没给落点时追加到根布局末尾
 * - 目标行放不下（现有宽度 + 新控件宽度 > 24）时，和这一行平均分栏；
 *   有一方是整行型控件、或网页端视图以外（手机端一行一个），才另起一行
 */
function resolveInsertion(doc: Doc, span: number, view: SheetViewType, target: DropTarget | null, options: InsertionOptions = {}): Placement {
  const { excludeKey, allowSplit = true, splittable = true } = options;
  if (!target) {
    const rows = doc.layout;
    if (rows.length === 0) return { rowIndex: 0, index: 0, newRow: true };
    const last = rows.length - 1;
    const row = rows[last]!;
    return rowWidth(row, doc.controls, view, excludeKey) + span <= MAX_COLUMNS
      ? { rowIndex: last, index: row.length, newRow: false }
      : { rowIndex: rows.length, index: 0, newRow: true };
  }
  const { parentKey, newRow } = target;
  if (parentKey && isSheet(doc.controls[parentKey])) {
    const count = columnsOf(doc, parentKey).length;
    return { parentKey, rowIndex: 0, index: Math.max(0, Math.min(target.index, count)), newRow: false };
  }
  const rows = gridRows(doc, parentKey);
  if (!rows) {
    // 指向的容器已经不在了（比如撤销之后），退回根布局
    return resolveInsertion(doc, span, view, { rowIndex: target.rowIndex, index: target.index, newRow }, options);
  }
  const count = rows.length;
  if (newRow) {
    const at = Math.min(Math.max(target.rowIndex, -1), Math.max(0, count - 1));
    return { parentKey, rowIndex: at + 1, index: 0, newRow: true };
  }
  const rowIndex = Math.max(0, Math.min(target.rowIndex, count));
  if (rowIndex === count) return { parentKey, rowIndex, index: 0, newRow: true };
  const row = rows[rowIndex]!;
  const size = row.length - (excludeKey !== undefined && row.includes(excludeKey) ? 1 : 0);
  const index = Math.max(0, Math.min(target.index, size));
  if (rowWidth(row, doc.controls, view, excludeKey) + span > MAX_COLUMNS) {
    if (allowSplit && splittable && view === 'web' && canSplitRow(row, doc.controls, excludeKey)) {
      return { parentKey, rowIndex, index, newRow: false, split: true };
    }
    return { parentKey, rowIndex: rowIndex + 1, index: 0, newRow: true };
  }
  return { parentKey, rowIndex, index, newRow: false };
}

/** 算一个新控件放到 target 后实际会落在哪。画布用它画落点提示，与真正提交用的是同一套规则。 */
export function resolvePlacement(doc: Doc, control: FormControl, target: DropTarget | null, view: SheetViewType, allowSplit = true): Placement {
  return resolveInsertion(doc, spanOf(control, view), view, target, { allowSplit, splittable: !isFullRow(control) });
}

function placeControl(draft: Draft<Doc>, control: FormControl, target: DropTarget | null, view: SheetViewType, allowSplit = true): void {
  const placement = resolveInsertion(draft as unknown as Doc, spanOf(control, view), view, target, { allowSplit, splittable: !isFullRow(control) });
  const own = draft.controls[control.key];
  const container = placement.parentKey ? draft.controls[placement.parentKey] : undefined;
  if (!own || (placement.parentKey && !container)) return;

  if (container && isSheet(container)) {
    container.columns ??= [];
    container.columns.splice(placement.index, 0, control.key);
    own.parentKey = placement.parentKey;
    return;
  }
  const grid = container && isGridContainer(container) ? container : undefined;
  if (grid) {
    own.parentKey = placement.parentKey;
    grid.layout ??= [];
  } else {
    delete own.parentKey;
  }
  const rows = grid?.layout ?? draft.layout;
  if (placement.newRow) {
    rows.splice(placement.rowIndex, 0, [control.key]);
    return;
  }
  const row = rows[placement.rowIndex]!;
  row.splice(placement.index, 0, control.key);
  // 分栏：这一行里所有控件（含刚进来的）平均分 24 栏
  if (placement.split) {
    const spans = splitSpans(row.filter((key) => !isLineBreak(key)).length);
    let i = 0;
    for (const key of row) {
      if (isLineBreak(key)) continue;
      const neighbor = draft.controls[key];
      if (neighbor) neighbor.options.span = spans[i++]!;
    }
  }
}

/** 从布局里摘掉一个控件（控件本身还在 controls 里），顺手清掉因此变空的行 */
function removeFromLayout(doc: Doc, key: string): Doc {
  const target = doc.controls[key];
  if (!target) return doc;
  return produce(doc, (draft) => {
    const container = target.parentKey ? draft.controls[target.parentKey] : undefined;
    if (container && isSheet(container)) {
      container.columns = (container.columns ?? []).filter((k) => k !== key);
      return;
    }
    const rows = container && isGridContainer(container) ? container.layout : draft.layout;
    if (!rows) return;
    for (let i = rows.length - 1; i >= 0; i--) {
      const row = rows[i]!;
      const index = row.indexOf(key);
      if (index >= 0) row.splice(index, 1);
      if (row.length === 0) rows.splice(i, 1);
    }
  });
}

/** 彻底删掉一个控件：布局和控件表里都不留 */
function stripControl(doc: Doc, key: string): Doc {
  const next = removeFromLayout(doc, key);
  if (!next.controls[key]) return next;
  return produce(next, (draft) => {
    delete draft.controls[key];
  });
}

/**
 * 源行如果只有这一个控件，移走后整行消失，后面的行号整体前移一位。
 * 这里把目标行号换算成"移走之后"的行号。只在同一个网格里挪动时才需要。
 * newRow（另起一行）的目标行号是"插在这一行后面"，它自己那行消失时也要跟着换算：
 * 指着自己那行的底部（t === from）等于原地不动，换算后是 -1（插在最前面）。
 */
function adjustTargetAfterRemoval(doc: Doc, movedKey: string, target: DropTarget): DropTarget {
  const from = locateControl(doc, movedKey);
  const rows = from ? gridRows(doc, from.parentKey) : null;
  if (!from || !rows || rows[from.rowIndex]!.length !== 1) return target;
  if (target.newRow) {
    if (target.rowIndex >= from.rowIndex) return { ...target, rowIndex: target.rowIndex - 1 };
    return target;
  }
  if (from.rowIndex < target.rowIndex) {
    return { ...target, rowIndex: Math.max(0, target.rowIndex - 1) };
  }
  return target;
}

/**
 * 新增控件。不传落点则追加到根布局末尾。
 * extras 是跟着一起进来的控件（比如标签页的每一页），它们不占布局位置。
 * allowSplit=false 时目标行放不下就另起一行，不动这一行里已有控件的宽度（再制用）。
 */
export function insertControl(doc: Doc, control: FormControl, target: DropTarget | null, view: SheetViewType = 'web', extras: FormControl[] = [], allowSplit = true): Doc {
  return produce(doc, (draft) => {
    for (const extra of extras) draft.controls[extra.key] = extra;
    draft.controls[control.key] = control;
    placeControl(draft, control, target, view, allowSplit);
  });
}

/** 移动已有控件到新位置（可以在根布局和容器之间、不同容器之间移动） */
export function moveControl(doc: Doc, key: string, target: DropTarget | null, view: SheetViewType = 'web'): Doc {
  const control = doc.controls[key];
  if (!control) return doc;
  const targetParent = target?.parentKey;
  // 放进自己或者自己里面的容器，等于没动
  if (targetParent && collectSubtree(doc, key).includes(targetParent)) return doc;
  const adjusted = control.parentKey === targetParent && target ? adjustTargetAfterRemoval(doc, key, target) : target;
  const next = removeFromLayout(doc, key);
  return produce(next, (draft) => {
    placeControl(draft, draft.controls[key] as FormControl, adjusted, view);
  });
}

/**
 * 画布上拖动已有控件时，算"松手后会落在哪"。
 * 返回的行号是显示行号（被拖的控件还在原位），可以直接拿去画提示：
 * 行内插入是落点所在的那一行；另起一行时横条画在用户指着的那一行下面。
 */
export function previewMove(doc: Doc, key: string, target: DropTarget | null, view: SheetViewType = 'web'): Placement | null {
  const control = doc.controls[key];
  if (!control || !target) return null;
  const sameGrid = control.parentKey === target.parentKey;
  const from = sameGrid ? locateControl(doc, key) : null;
  const sourceRows = from ? gridRows(doc, from.parentKey) : null;
  // 被拖的控件独占一行时，它移走后这一行消失，后面的行整体上移一行
  const rowDisappears = !!from && !!sourceRows && sourceRows[from.rowIndex]?.length === 1;
  const adjusted = sameGrid && target ? adjustTargetAfterRemoval(doc, key, target) : target;
  const placement = resolveInsertion(removeFromLayout(doc, key), spanOf(control, view), view, adjusted, { splittable: !isFullRow(control) });
  const { parentKey } = placement;
  // 子表的列没有"新行"，算出来的就是最终位置
  if (parentKey && isSheet(doc.controls[parentKey])) return placement;
  const rows = gridRows(doc, parentKey) ?? doc.layout;
  if (placement.newRow) {
    // 横条画在用户指着的那一行下面；指着底部空白区（rowIndex === 行数）就夹到最后一行
    return { parentKey, rowIndex: Math.max(0, Math.min(target.rowIndex, rows.length - 1)), index: 0, newRow: true };
  }
  // 行内插入：把"移走之后"的行号换回显示用的行号——源行消失后，它后面的行在显示布局里都要 +1
  let displayRow = placement.rowIndex;
  if (rowDisappears && from) {
    displayRow = placement.rowIndex >= from.rowIndex ? placement.rowIndex + 1 : placement.rowIndex;
  }
  const shownRow = Math.min(displayRow, rows.length - 1);
  return { parentKey, rowIndex: shownRow, index: placement.index, newRow: false, split: placement.split };
}

/** 下一个可用的页 key：${标签页的 key}p1、p2…… */
function nextPanelKey(controls: Record<string, FormControl>, tabsKey: string): string {
  for (let n = 1; ; n++) {
    const key = `${tabsKey}p${n}`;
    if (!controls[key]) return key;
  }
}

/**
 * 给标签页换一套页签（改的是 draft）：还在的页保留（连同里面的控件），新页签配一个 TabsPanel，
 * 被删掉的页连同里面的控件一起删。页签上的 key 和 panels 都指向新的页。
 */
export function applyTabHeads(doc: SheetContent, tabsKey: string, heads: TabHead[]): void {
  const tabs = doc.controls[tabsKey];
  if (!tabs) return;
  const oldPanels = new Set(tabs.panels ?? []);
  const kept = new Set<string>();
  const panels: string[] = [];
  tabs.options.heads = heads.map((head) => {
    const key = head.key && oldPanels.has(head.key) ? head.key : nextPanelKey(doc.controls, tabsKey);
    if (!oldPanels.has(key)) {
      doc.controls[key] = { key, type: FormControlType.TabsPanel, parentKey: tabsKey, options: {}, layout: [] };
    }
    kept.add(key);
    panels.push(key);
    return { ...head, key };
  });
  tabs.panels = panels;
  for (const old of oldPanels) {
    if (kept.has(old)) continue;
    for (const key of collectSubtree(doc, old)) delete doc.controls[key];
  }
}

/** 给标签页换一套页签的纯函数版本 */
export function setTabHeads(doc: Doc, tabsKey: string, heads: TabHead[]): Doc {
  return produce(doc, (draft) => applyTabHeads(draft as unknown as Doc, tabsKey, heads));
}

/** 删除控件：连同它里面的一切（容器里的、标签页里的、子表列） */
export function removeControls(doc: Doc, keys: readonly string[]): Doc {
  const all = new Set<string>();
  for (const key of keys) for (const k of collectSubtree(doc, key)) all.add(k);
  let next = doc;
  for (const key of all) next = stripControl(next, key);
  return next;
}

/** 宽度取整并夹在 1–24 之间 */
export function clampSpan(span: number): number {
  return Math.max(1, Math.min(MAX_COLUMNS, Math.round(span)));
}

/** 调整宽度 */
export function setControlSpan(doc: Doc, key: string, span: number): Doc {
  return produce(doc, (draft) => {
    const control = draft.controls[key];
    if (control) control.options.span = clampSpan(span);
  });
}

/** 把一段行布局按 N 列重排：按先后顺序，每行 N 个，整行型控件独占一行 */
function reflowRows(rows: Rows, controls: Record<string, FormControl>, framework: number): void {
  const next: string[][] = [[]];
  let used = 0;
  for (const key of rows.flat()) {
    const control = controls[key];
    if (!control || isLineBreak(key)) continue;
    if (used === framework) {
      next.push([]);
      used = 0;
    }
    if (isFullRow(control)) {
      if (next[next.length - 1]!.length > 0) next.push([key]);
      else next[next.length - 1]!.push(key);
      control.options.span = MAX_COLUMNS;
      used = framework;
    } else {
      next[next.length - 1]!.push(key);
      control.options.span = MAX_COLUMNS / framework;
      used += 1;
    }
  }
  const kept = next.filter((row) => row.length > 0);
  rows.splice(0, rows.length, ...kept);
}

/**
 * 切换栅格模式（对应原版的 onFormFrameworkChange）：
 * - 切到固定列数：根布局和每个容器里的行都按原有顺序重新排
 * - 切到自由布局：什么都不重排，每个控件保留现在的宽度，之后各自调
 * 子表的列不参与（它们本来就不按 24 栏排）。
 */
export function applyFramework(doc: Doc, framework: FormFramework): Doc {
  return produce(doc, (draft) => {
    draft.attributes.formFramework = framework;
    if (framework === 5) return;
    const controls = draft.controls as unknown as Record<string, FormControl>;
    reflowRows(draft.layout, controls, framework);
    for (const control of Object.values(draft.controls)) {
      if (isGridContainer(control) && Array.isArray(control.layout)) reflowRows(control.layout, controls, framework);
    }
  });
}
