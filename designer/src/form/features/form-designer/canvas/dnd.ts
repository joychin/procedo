import { pointerWithin, type CollisionDetection, type DragMoveEvent } from '@dnd-kit/core';
import type { ControlTypeId } from '@/spec/types';
import type { DropTarget } from '../model/layoutOps';
import { useDesigner, type DragSource } from '../model/designerStore';

/**
 * 拖放的 id 约定与落点计算。
 * 只有"放置目标"（布局里的行、子表的列条）是 droppable，但落点不取 dnd-kit 算的 over——
 * 它比 pointermove 慢一步，行底 12px 的"另起一行"边缘带会接不住——而是按指针位置对放置目标的矩形做命中（computeTargetAt）。
 * 行内插到第几个由指针横坐标和各控件的中线比较得出。
 *
 * 拖动中画布会在落点渲染一个真实宽度的占位洞（Row.tsx），兄弟控件让位——
 * 洞本身会把右侧的兄弟（连同嵌套容器）推右洞宽的距离，所以落点计算做了两件事：
 * ① 坐标补偿（compensateHole）：指针在洞右侧的同一行时平移回洞宽，落点等价于"洞没占位"的布局；
 * ② 序号滞回（applyIndexHysteresis）：指针越过中线不足 DROP_HYSTERESIS 不切换，避免来回跳动。
 *
 * 嵌套时每个容器里的行号都会从 0 开始，所以放置目标的 id 要带上所在容器的 key。
 */

const ROW_PREFIX = 'row:';
const COLUMNS_PREFIX = 'cols:';
const CONTROL_PREFIX = 'ctrl:';
const PALETTE_PREFIX = 'palette:';
const DATAITEM_PREFIX = 'dataitem:';

/**
 * 落点序号的滞回带（px）。占位洞会把兄弟控件往两边推，中线跟着洞走：
 * 指针在洞边缘小幅移动时，中线反复穿越会造成落点来回跳动。所以换序号前要求
 * 指针真正越过边界控件的中线这个距离，否则保持上一次的落点。
 */
export const DROP_HYSTERESIS = 12;

/** 上一次算出的落点序号（拖动过程中记忆，见 applyIndexHysteresis） */
let lastIndex: { id: string; index: number } | null = null;

/** 拖动开始、结束或指针离开所有放置目标时清掉滞回记忆 */
export function resetDropHysteresis(): void {
  lastIndex = null;
}

/**
 * 按滞回规则决定这次用哪个落点序号（纯函数，方便单测）。
 * mids 是兄弟控件在主轴上的中线。想换序号时，看隔着的那道边界：
 * 往左缩一格看前一个的中线，往右扩一格看后一个的中线；指针越过中线不足 DROP_HYSTERESIS 就不动。
 */
export function applyIndexHysteresis(
  prev: { id: string; index: number } | null,
  id: string,
  raw: number,
  mids: readonly number[],
  at: number,
): number {
  if (!prev || prev.id !== id || prev.index === raw) return raw;
  const mid = mids[raw < prev.index ? prev.index - 1 : prev.index];
  if (mid === undefined) return raw;
  const direction = raw < prev.index ? -1 : 1;
  return (at - mid) * direction < DROP_HYSTERESIS ? prev.index : raw;
}

/** 布局里的一行。parentKey 是它所在的容器（表单容器、标签页的某一页），不传表示表单的根布局。 */
export const rowId = (rowIndex: number, parentKey?: string) => `${ROW_PREFIX}${parentKey ?? ''}:${rowIndex}`;
/** 子表的列条：整条是一个放置目标，往里放就是加一列 */
export const sheetColumnsId = (sheetKey: string) => `${COLUMNS_PREFIX}${sheetKey}`;
export const controlId = (key: string) => `${CONTROL_PREFIX}${key}`;
export const paletteId = (type: ControlTypeId) => `${PALETTE_PREFIX}${type}`;
export const dataItemId = (code: string) => `${DATAITEM_PREFIX}${code}`;

export function parseDragSource(id: string | number): DragSource | null {
  const raw = String(id);
  if (raw.startsWith(CONTROL_PREFIX)) return { kind: 'canvas', key: raw.slice(CONTROL_PREFIX.length) };
  if (raw.startsWith(PALETTE_PREFIX)) {
    // 内置控件是数字编码，扩展控件是 plugin:<id> 字符串
    const rest = raw.slice(PALETTE_PREFIX.length);
    const type = /^-?\d+$/.test(rest) ? (Number(rest) as ControlTypeId) : (rest as ControlTypeId);
    return { kind: 'palette', type };
  }
  if (raw.startsWith(DATAITEM_PREFIX)) return { kind: 'dataitem', dataItemCode: raw.slice(DATAITEM_PREFIX.length) };
  return null;
}

function isPlaceTarget(id: string): boolean {
  return id.startsWith(ROW_PREFIX) || id.startsWith(COLUMNS_PREFIX);
}

/** 只把"放置目标"当作落点候选；指针同时落在里外几层上时（控件套容器），取最里层的那个 */
export const rowCollisionDetection: CollisionDetection = (args) => {
  const targets = args.droppableContainers.filter((container) => isPlaceTarget(String(container.id)));
  const hits = pointerWithin({ ...args, droppableContainers: targets });
  if (hits.length < 2) return hits;
  const areaOf = (id: string | number) => {
    const rect = args.droppableRects.get(String(id));
    return rect ? rect.width * rect.height : Number.POSITIVE_INFINITY;
  };
  return [...hits].sort((a, b) => areaOf(a.id) - areaOf(b.id));
};

/** 行底部这么高的范围算"另起一行"的边缘带：指针指到这里，就是在这一行下面新起一行，而不是和它拼行 */
const NEW_ROW_BAND = 12;

/** 把放置目标写在 DOM 上的 id（row:${parentKey}:${rowIndex} 或 cols:${sheetKey}）解析回来 */
function parseDropId(id: string): { parentKey?: string; rowIndex: number } {
  if (id.startsWith(COLUMNS_PREFIX)) return { parentKey: id.slice(COLUMNS_PREFIX.length), rowIndex: 0 };
  const rest = id.slice(ROW_PREFIX.length);
  const at = rest.lastIndexOf(':');
  const rowIndex = Number(rest.slice(at + 1));
  return { parentKey: rest.slice(0, at) || undefined, rowIndex: Number.isFinite(rowIndex) ? rowIndex : 0 };
}

interface HitTarget {
  node: HTMLElement;
  rect: DOMRect;
  parentKey?: string;
  rowIndex: number;
}

/** 指针命中的放置目标：所有放置目标里包含指针、面积最小的那个（控件套容器时取最里层） */
export function hitDropTarget(x: number, y: number): HitTarget | null {
  let best: HitTarget | null = null;
  let bestArea = Number.POSITIVE_INFINITY;
  for (const node of document.querySelectorAll<HTMLElement>('[data-drop-id]')) {
    const rect = node.getBoundingClientRect();
    // 隐藏的行（没激活的标签页里）不接拖放
    if (rect.width === 0 && rect.height === 0) continue;
    if (x < rect.left || x > rect.right || y < rect.top || y > rect.bottom) continue;
    const area = rect.width * rect.height;
    if (area >= bestArea) continue;
    bestArea = area;
    best = { node, rect, ...parseDropId(node.dataset.dropId ?? '') };
  }
  return best;
}

/** 当前画布上占位洞的位置与宽度；没有就是 null */
interface HoleOffset {
  width: number;
  left: number;
  row: DOMRect | null;
  rowEl: HTMLElement | null;
}

function currentHole(): HoleOffset | null {
  const hole = document.querySelector<HTMLElement>('.fd-drop-hole');
  if (!hole || hole.offsetWidth === 0) return null;
  const rect = hole.getBoundingClientRect();
  return { width: rect.width, left: rect.left, row: hole.parentElement?.getBoundingClientRect() ?? null, rowEl: hole.parentElement };
}

/**
 * 占位洞借走的坐标补偿：洞是真实占位的，它右侧的兄弟（连同嵌套容器）都被推右了洞宽的距离。
 * 指针落在同一行、洞右侧时，把横坐标平移回去——落点计算等价于"洞没占位时"的布局，
 * 瞄准嵌套容器才不会被洞推着跑。指针压在洞上时按洞左缘算（插到这里，且仍在这行的矩形里）。
 */
function compensateHole(x: number, y: number, hole: HoleOffset | null): number {
  if (!hole || !hole.row || y < hole.row.top || y > hole.row.bottom) return x;
  if (x < hole.left) return x;
  const shifted = x - hole.width;
  return shifted < hole.left ? hole.left : shifted;
}

/** 指针位置对应的落点。拖动过程中和松手时用的是同一套规则。 */
export function computeTargetAt(x: number, y: number): DropTarget | null {
  // 占位洞把右侧的兄弟推右了洞宽：先补偿横坐标，落点按"洞没占位"的布局算
  const hole = currentHole();
  const cx = compensateHole(x, y, hole);
  const hit = hitDropTarget(cx, y);
  if (!hit) {
    resetDropHysteresis();
    return null;
  }
  const base = { parentKey: hit.parentKey, rowIndex: hit.rowIndex };
  // 指到行的底部边缘带：在这一行下面另起一行
  if (y >= hit.rect.bottom - NEW_ROW_BAND) {
    resetDropHysteresis();
    return { ...base, index: 0, newRow: true };
  }

  const drag = useDesigner.getState().drag;
  const draggedKey = drag?.kind === 'canvas' ? drag.key : null;
  // 只看这个目标的直接子控件：容器里面的控件归它自己所在的行。
  // 占位洞没有 data-control-key，不会被算进兄弟里
  const items = [...hit.node.querySelectorAll<HTMLElement>(':scope > [data-control-key]')].filter(
    (el) => el.dataset.controlKey !== draggedKey,
  );
  // 手机视图里一行竖着排，位置改按纵坐标比
  const vertical = getComputedStyle(hit.node).flexDirection.startsWith('column');
  const at = vertical ? y : cx;
  // 中线用 offsetLeft/Top（布局位置）算，不用 getBoundingClientRect——后者会把
  // 让位补间动画的 transform 算进去，中线跟着动画走，落点会在边界附近来回跳。
  // 行和子表表头都是 position:relative，直接子控件的 offset 参照系就是它们自己。
  const hitRect = hit.rect;
  const holeInThisRow = hole != null && hit.node === hole.rowEl;
  const holeLeft = hole?.left ?? Number.POSITIVE_INFINITY;
  const mids = items.map((el) => {
    let mid: number;
    if (el.offsetParent === hit.node) {
      mid = vertical
        ? hitRect.top + el.offsetTop + el.offsetHeight / 2
        : hitRect.left + el.offsetLeft + el.offsetWidth / 2;
    } else {
      const rect = el.getBoundingClientRect();
      mid = vertical ? rect.top + rect.height / 2 : rect.left + rect.width / 2;
    }
    // 洞就在这一行里时，洞右侧的兄弟中线也要减回洞宽，和补偿后的横坐标对上
    if (!vertical && hole != null && holeInThisRow && mid >= holeLeft - 1) mid -= hole.width;
    return mid;
  });
  let raw = items.length;
  for (let i = 0; i < mids.length; i++) {
    if (at < mids[i]!) {
      raw = i;
      break;
    }
  }
  const id = hit.node.dataset.dropId ?? '';
  const index = applyIndexHysteresis(lastIndex, id, raw, mids, at);
  lastIndex = { id, index };
  return { ...base, index };
}

/**
 * 拖动过程中的真实指针位置。
 *
 * 早先是用 `activatorEvent.clientX + delta.x` 反推的，但 delta 是 dnd-kit 在"文档坐标"里
 * 累计的位移：拖动到视口边缘触发自动滚动时，delta 会把滚动量也算进去，
 * 指针其实还在原地，反推出来的坐标却已经飞出画布（实测能从 y=379 跳到 y=-332，
 * 落点因此算成 null，松手就什么也没放下）。所以直接记录 pointermove 的视口坐标。
 */
let trackedPointer: { x: number; y: number } | null = null;

/** 开始跟踪指针位置（拖动开始时调用） */
export function startPointerTracking(): () => void {
  if (typeof window === 'undefined') return () => undefined;
  const onMove = (event: PointerEvent) => {
    trackedPointer = { x: event.clientX, y: event.clientY };
  };
  window.addEventListener('pointermove', onMove, { passive: true, capture: true });
  return () => {
    window.removeEventListener('pointermove', onMove, { capture: true });
    trackedPointer = null;
  };
}

/** 当前指针位置：优先用跟踪到的，没有就退回 activator + delta */
export function currentPointer(activatorEvent: unknown, delta: { x: number; y: number }): { x: number; y: number } | null {
  if (trackedPointer) return trackedPointer;
  const activator = activatorEvent as { clientX?: number; clientY?: number } | undefined;
  if (typeof activator?.clientX !== 'number') return null;
  return { x: activator.clientX + delta.x, y: (activator.clientY ?? activator.clientX) + delta.y };
}

export function computeDropTarget(event: DragMoveEvent): DropTarget | null {
  const point = currentPointer(event.activatorEvent, event.delta);
  return point ? computeTargetAt(point.x, point.y) : null;
}
