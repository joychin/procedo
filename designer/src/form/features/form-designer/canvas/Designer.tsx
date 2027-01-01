import { DndContext, DragOverlay, PointerSensor, useSensor, useSensors, type DragEndEvent, type DragMoveEvent, type DragStartEvent, type Modifier } from '@dnd-kit/core';
import { memo, useCallback, useMemo, useRef, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import type { ControlTypeId, DataItem } from '@/spec/types';
import { useDesigner, ghostControl } from '../model/designerStore';
import { spanOf, type DropTarget } from '../model/layoutOps';
import { useDataLocale } from '../model/options';
import { formScopeClass, CustomStyleHost } from '../styles/CustomStyleHost';
import { AbstractControl } from './AbstractControl';
import { containerFrame } from './containerFrame';
import { computeDropTarget, computeTargetAt, currentPointer, parseDragSource, resetDropHysteresis, rowCollisionDetection, startPointerTracking } from './dnd';
import { GridRows } from './Row';

interface DesignerDndProps {
  children: ReactNode;
  onDropPalette: (type: ControlTypeId, target: DropTarget | null) => void;
  onDropDataItem: (dataItem: DataItem, target: DropTarget | null) => void;
}

/**
 * 整个设计区的拖放上下文：左侧面板、画布、右侧属性面板都在里面。
 * 拖动过程只改 store 里的 drag / dropTarget，文档在松手那一刻才变（一次提交、一步撤销）。
 */
export const DesignerDnd = memo(function DesignerDnd({ children, onDropPalette, onDropDataItem }: DesignerDndProps) {
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));
  // 拖动期间跟踪真实指针位置（见 dnd.ts 的说明）
  const stopTrackingRef = useRef<(() => void) | null>(null);

  // 这几个回调必须保持引用稳定：DndContext 一旦重渲染，所有 useDraggable / useDroppable 的使用方（整张画布）都会跟着重渲染
  const onDragStart = useCallback(({ active }: DragStartEvent) => {
    const source = parseDragSource(active.id);
    if (!source) return;
    if (source.kind === 'dataitem') source.dataItem = (active.data.current as { dataItem?: DataItem } | undefined)?.dataItem;
    resetDropHysteresis();
    stopTrackingRef.current?.();
    stopTrackingRef.current = startPointerTracking();
    useDesigner.getState().setDrag(source);
  }, []);

  const onDragMove = useCallback((event: DragMoveEvent) => {
    const store = useDesigner.getState();
    if (store.drag) store.setDropTarget(computeDropTarget(event));
  }, []);

  const onDragEnd = useCallback(({ activatorEvent, delta }: DragEndEvent) => {
    const store = useDesigner.getState();
    const { drag } = store;
    // 落点按松手时的指针位置重新算一遍（dnd-kit 的 over 比指针慢一步），再用 store 的校验规则过一遍：
    // 接不住的类型 / 容器套自己等情况会得到 null
    // 松手时的落点按真实指针位置重算（dnd-kit 的 over 比指针慢一步）
    const point = currentPointer(activatorEvent, delta);
    if (drag && point) store.setDropTarget(computeTargetAt(point.x, point.y));
    const target = useDesigner.getState().dropTarget;
    if (drag && target) {
      if (drag.kind === 'canvas') store.moveControl(drag.key, target);
      else if (drag.kind === 'palette') onDropPalette(drag.type, target);
      else if (drag.dataItem) onDropDataItem(drag.dataItem, target);
    }
    resetDropHysteresis();
    stopTrackingRef.current?.();
    stopTrackingRef.current = null;
    store.setDrag(null);
  }, [onDropPalette, onDropDataItem]);

  const onDragCancel = useCallback(() => {
    resetDropHysteresis();
    stopTrackingRef.current?.();
    stopTrackingRef.current = null;
    useDesigner.getState().setDrag(null);
  }, []);

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={rowCollisionDetection}
      onDragStart={onDragStart}
      onDragMove={onDragMove}
      onDragEnd={onDragEnd}
      onDragCancel={onDragCancel}
    >
      {children}
      <DragGhost />
    </DndContext>
  );
});

/**
 * 画布：根布局的行 + 底部放置区。
 * 落点提示由 store 按 (容器, 行号) 分发，每一行自己订阅属于自己的那一条，所以这里不需要知道拖放细节。
 */
export const DesignerSurface = memo(function DesignerSurface() {
  const view = useDesigner((s) => s.view);
  const dragging = useDesigner((s) => s.drag !== null);
  const attributes = useDesigner((s) => s.doc.attributes);
  const controls = useDesigner((s) => s.doc.controls);
  // 表单级 / 控件级自定义样式的作用域必须挂在这个根节点上（见 styles/CustomStyleHost）
  const scope = formScopeClass(typeof attributes.code === 'string' && attributes.code ? attributes.code : 'form');

  // 点在空白处取消选中。点到控件上（包括容器里面的空白，那算容器的）不会走到这里：控件自己会拦下事件
  const onBackgroundPointerDown = (event: ReactPointerEvent) => {
    if (event.button !== 0) return;
    if ((event.target as HTMLElement).closest('[data-control-key]')) return;
    if (useDesigner.getState().selection.length > 0) useDesigner.getState().clearSelection();
  };

  return (
    <div className={`fd-form fd-form--${view} ${dragging ? 'fd-form--dragging' : ''} ${scope}`} onPointerDown={onBackgroundPointerDown}>
      <CustomStyleHost attributes={attributes} controls={controls} />
      <GridRows emptyHint="root" />
    </div>
  );
});

const GHOST_PADDING = 16;
const GHOST_ANCHOR = { x: 12, y: 14 };

/** 从面板拖入时，让"影子"的左上角贴着指针，而不是沿用它在小方块里的相对位置 */
const pinToPointer: Modifier = ({ transform, activatorEvent, activeNodeRect }) => {
  const event = activatorEvent as { clientX?: number; clientY?: number } | undefined;
  if (!activeNodeRect || typeof event?.clientX !== 'number' || typeof event.clientY !== 'number') return transform;
  return {
    ...transform,
    x: transform.x + (event.clientX - activeNodeRect.left) - GHOST_ANCHOR.x,
    y: transform.y + (event.clientY - activeNodeRect.top) - GHOST_ANCHOR.y,
  };
};

/** 跟着指针走的"影子" */
function DragGhost() {
  const drag = useDesigner((s) => s.drag);
  const view = useDesigner((s) => s.view);
  const layoutType = useDesigner((s) => s.doc.attributes.layoutType);
  // 落点提示始终带着这一档的栅格宽度（分栏时是分到的宽度）：影子按它预览"松手后有多宽"
  const hintSpan = useDesigner((s) => s.dropHint?.span);
  const locale = useDataLocale();

  // drag 在整个拖动过程中是同一个对象，所以影子只造一次（createControl 会生成随机 key）
  const ghost = useMemo(() => (drag ? ghostControl(drag, useDesigner.getState().doc) : null), [drag]);

  if (!drag || !ghost) return null;
  // 没有落点（容器接不住等）时按控件自己的宽度显示；原控件拖动中已隐藏，不能再用它的矩形
  const width = canvasWidth() * ((hintSpan ?? spanOf(ghost, view)) / 24) - GHOST_PADDING;

  return (
    // dropAnimation 保持关闭：松手时占位洞在原位换成真控件，影子再飞过去反而画蛇添足
    <DragOverlay dropAnimation={null} modifiers={drag.kind === 'canvas' ? undefined : [pinToPointer]}>
      <div className="fd-ghost" style={{ width }}>
        <div className="fd-item__box">
          <AbstractControl control={ghost} view={view} locale={locale} layoutType={layoutType}>
            {containerFrame(ghost, false)}
          </AbstractControl>
        </div>
      </div>
    </DragOverlay>
  );
}

function canvasWidth(): number {
  return document.querySelector<HTMLElement>('.fd-form')?.clientWidth || 720;
}
