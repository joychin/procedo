import { useDroppable } from '@dnd-kit/core';
import { Fragment, memo, useRef } from 'react';
import { useTf } from '@/app/i18nUtils';
import { useShallow } from 'zustand/react/shallow';
import { useDesigner, type DesignerState, type DropHint } from '../model/designerStore';
import { spanOf } from '../model/layoutOps';
import { ControlItem } from './ControlItem';
import { rowId } from './dnd';
import { useFlipSiblings } from './useFlipSiblings';

interface RowProps {
  /** 所在容器（表单容器、标签页的某一页）的 key；不传表示表单的根布局 */
  parentKey?: string;
  rowIndex: number;
  rowKeys: readonly string[];
}

const NO_KEYS: string[][] = [];

/** 落点提示按 (容器, 行号) 分发：每一行只认落在自己身上的那一条 */
function ownHint(s: DesignerState, parentKey: string | undefined, rowIndex: number): DropHint | null {
  const hint = s.dropHint;
  return hint && hint.parentKey === parentKey && hint.rowIndex === rowIndex ? hint : null;
}

/**
 * 画布上的一行。rowKeys 的引用没变就不会重渲染。
 * 这里刻意不订阅"是否在拖动"：那个状态一变，几十行会一起重渲染，拖动中的样式统一挂在 .fd-form--dragging 上。
 * 拖动中落点渲染成一个真实宽度的占位洞（兄弟控件没有 flex-basis 变化，位置挪动交给 useFlipSiblings 补间）。
 */
export const Row = memo(function Row({ parentKey, rowIndex, rowKeys }: RowProps) {
  const rowRef = useRef<HTMLDivElement | null>(null);
  const { setNodeRef } = useDroppable({ id: rowId(rowIndex, parentKey), data: { parentKey, rowIndex } });
  const spans = useDesigner(useShallow((s) => rowKeys.map((key) => spanOf(s.doc.controls[key], s.view))));
  const hint = useDesigner((s) => ownHint(s, parentKey, rowIndex));
  const hole = hint && !hint.bar ? hint : null;
  useFlipSiblings(rowRef);

  const setRowRef = (node: HTMLDivElement | null) => {
    rowRef.current = node;
    setNodeRef(node);
  };

  return (
    <div ref={setRowRef} data-drop-id={rowId(rowIndex, parentKey)} data-row={`${parentKey ?? ''}:${rowIndex}`} className="fd-row">
      {rowKeys.map((key, index) => (
        <Fragment key={key}>
          {hole && hole.beforeKey === key && <DropHole span={hole.span} />}
          <ControlItem controlKey={key} parentKey={parentKey} rowIndex={rowIndex} span={spans[index] ?? 24} />
        </Fragment>
      ))}
      {hole && hole.beforeKey === null && <DropHole span={hole.span} />}
      {hint?.bar && <span className="fd-drop-bar" />}
    </div>
  );
});

/** 拖动中落点处的占位洞：宽度按这一档会分到的栅格数。没有 data-control-key，落点命中不会把它当成兄弟 */
function DropHole({ span }: { span?: number }) {
  const tf = useTf();
  const width = `${((span ?? 24) / 24) * 100}%`;
  return (
    <span className="fd-drop-hole" style={{ flex: `0 0 ${width}`, maxWidth: width }}>
      <span className="fd-drop-hole__label">{tf('shell.designer.dropHere')}</span>
    </span>
  );
}

type EmptyHint = 'root' | 'inner';

interface GridRowsProps {
  parentKey?: string;
  /** 网格里一行都没有时显示的提示；不传不显示 */
  emptyHint?: EmptyHint;
}

/** 一个网格（根布局，或者某个容器里面的）的全部行，最后跟一个底部放置区。 */
export function GridRows({ parentKey, emptyHint }: GridRowsProps) {
  const rows = useDesigner((s): string[][] | undefined => (parentKey ? s.doc.controls[parentKey]?.layout : s.doc.layout)) ?? NO_KEYS;
  return (
    <>
      {rows.map((rowKeys, rowIndex) => (
        <Row key={rowIndex} parentKey={parentKey} rowIndex={rowIndex} rowKeys={rowKeys} />
      ))}
      <TrailingRow parentKey={parentKey} rowIndex={rows.length} emptyHint={emptyHint} />
    </>
  );
}

interface TrailingRowProps {
  parentKey?: string;
  rowIndex: number;
  /** 网格里一行都没有时显示的提示 */
  emptyHint?: EmptyHint;
}

/** 网格底部的空白放置区：把东西拖到这里就追加为新的一行。 */
export function TrailingRow({ parentKey, rowIndex, emptyHint }: TrailingRowProps) {
  // isOver 只在拖动过程中才可能为真
  const { setNodeRef, isOver } = useDroppable({ id: rowId(rowIndex, parentKey), data: { parentKey, rowIndex } });
  const highlighted = useDesigner((s) => ownHint(s, parentKey, rowIndex)?.bar === true);
  const className = ['fd-row', 'fd-row--trailing', isOver ? 'fd-row--trailing-over' : '', highlighted ? 'fd-row--highlight' : '']
    .filter(Boolean)
    .join(' ');

  return (
    <div ref={setNodeRef} data-drop-id={rowId(rowIndex, parentKey)} data-row={`${parentKey ?? ''}:${rowIndex}`} className={className}>
      {rowIndex === 0 && emptyHint && <EmptyHint kind={emptyHint} />}
      {highlighted && <span className="fd-drop-bar" />}
    </div>
  );
}

/** 空网格的提示文字。拖动过程中不显示，免得和落点提示挤在一起。 */
function EmptyHint({ kind }: { kind: EmptyHint }) {
  const tf = useTf();
  const dragging = useDesigner((s) => s.drag !== null);
  if (dragging) return null;
  return (
    <span className="fd-grid__empty">
      {kind === 'root' ? tf('languages.Apps.FormDesignPage.clickOrDragControl') : tf('shell.designer.dragIntoGrid')}
    </span>
  );
}
