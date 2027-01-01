import { ColumnWidthOutlined, CopyOutlined, DeleteOutlined } from '@ant-design/icons';
import { useDraggable } from '@dnd-kit/core';
import { Dropdown, Tooltip } from 'antd';
import { memo, type PointerEvent as ReactPointerEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useTf } from '@/app/i18nUtils';
import type { SheetViewType } from '@/spec/types';
import { useDesigner } from '../model/designerStore';
import { gridRows, isFullRow, rowWidth } from '../model/layoutOps';
import { useDataLocale } from '../model/options';
import { removeSelectedWithToast } from '../removeSelectedWithToast';
import { AbstractControl } from './AbstractControl';
import { containerFrame } from './containerFrame';
import { controlId } from './dnd';
import { GridRows } from './Row';

interface ControlItemProps {
  /** 画布上的控件 key */
  controlKey: string;
  /** 所在容器（表单容器、标签页的某一页）的 key；不传表示根布局 */
  parentKey?: string;
  rowIndex: number;
  /** 占的栅格宽度 */
  span: number;
}

/**
 * 画布上的一个控件：负责选中、拖动、工具栏（复制 / 删除）和拖边缘调宽。
 *
 * 分成两层：这一层订阅拖放上下文（dnd-kit 的上下文在拖动开始、结束、跨行时都会变，
 * 所有 useDraggable 的使用方会跟着重渲染），所以尽量薄；真正的控件内容放在 ControlContent 里，
 * 它只在自己的数据变化时才渲染。
 */
export const ControlItem = memo(function ControlItem({ controlKey, parentKey, rowIndex, span }: ControlItemProps) {
  const selected = useDesigner((s) => s.selection.includes(controlKey));
  const dragging = useDesigner((s) => s.drag?.kind === 'canvas' && s.drag.key === controlKey);
  const multi = useDesigner((s) => s.selection.length > 1);
  const view = useDesigner((s) => s.view);
  // 整行型控件（子表、标签页、容器……）宽度恒为整行，不给调
  const fullRow = useDesigner((s) => isFullRow(s.doc.controls[controlKey]));
  const selectKey = useDesigner((s) => s.selectKey);
  // 落点只认"行"（见 dnd.ts），所以这里只需要可拖动，不需要把自己注册成放置目标
  const { attributes, listeners, setNodeRef } = useDraggable({ id: controlId(controlKey), data: { key: controlKey } });

  // 按下就选中，而不是等 click：拖动结束后浏览器会补发一次 click，用它判断选中与否不可靠。
  // 注意不能在 JSX 里另写一个 onPointerDown 把 dnd-kit 的同名监听覆盖掉，要在这里串起来。
  const onPointerDown = (event: ReactPointerEvent) => {
    listeners?.onPointerDown?.(event);
    event.stopPropagation();
    selectKey(controlKey, event.shiftKey || event.ctrlKey || event.metaKey);
  };

  if (!useDesigner.getState().doc.controls[controlKey]) return null;

  const width = `${(span / 24) * 100}%`;
  // 手机端一行一个，没有宽度可调；网页端任何布局下都能调（切栅格模式时会重新排列）
  const widthTools = view === 'web' && !fullRow;

  return (
    <div
      ref={setNodeRef}
      {...attributes}
      data-control-key={controlKey}
      className={['fd-item', selected ? 'fd-item--selected' : '', dragging ? 'fd-item--dragging' : ''].filter(Boolean).join(' ')}
      style={{ flex: `0 0 ${width}`, maxWidth: width }}
      onPointerDown={onPointerDown}
    >
      <ControlContent controlKey={controlKey} view={view} />
      {selected && !dragging && !multi && <ControlItemToolbar width={widthTools ? { key: controlKey, span } : undefined} />}
      {widthTools && <ResizeHandle controlKey={controlKey} parentKey={parentKey} rowIndex={rowIndex} span={span} />}
    </div>
  );
});

/** 容器里面、标签页某一页里面的行。放在模块级，引用保持稳定。 */
const renderNestedGrid = (parentKey: string) => <GridRows parentKey={parentKey} emptyHint="inner" />;

/** 控件内容：标签 + 设计态控件。容器类控件的内容区见 containers.tsx。 */
const ControlContent = memo(function ControlContent({ controlKey, view }: { controlKey: string; view: SheetViewType }) {
  const control = useDesigner((s) => s.doc.controls[controlKey]);
  const layoutType = useDesigner((s) => s.doc.attributes.layoutType);
  const locale = useDataLocale();
  if (!control) return null;
  return (
    <div className="fd-item__box">
      <AbstractControl control={control} view={view} locale={locale} layoutType={layoutType}>
        {containerFrame(control, true, renderNestedGrid)}
      </AbstractControl>
    </div>
  );
});

/** 宽度快捷档：整行和几个常用比例（24 栏制）。i18n 为 true 的走语言包，其余是语言无关的比例符号 */
export const WIDTH_PRESETS: Array<{ value: number; label: string; i18n?: boolean }> = [
  { value: 24, label: 'widthFull', i18n: true },
  { value: 18, label: '¾' },
  { value: 16, label: '⅔' },
  { value: 12, label: '½' },
  { value: 8, label: '⅓' },
  { value: 6, label: '¼' },
];

export function ControlItemToolbar({ width }: { width?: { key: string; span: number } }) {
  const tf = useTf();
  const { t } = useTranslation();
  const duplicateSelected = useDesigner((s) => s.duplicateSelected);
  return (
    <div className="fd-item__toolbar" onPointerDown={(e) => e.stopPropagation()}>
      {width && (
        <Dropdown
          trigger={['click']}
          menu={{
            items: WIDTH_PRESETS.map(({ value, label, i18n }) => ({ key: String(value), label: i18n ? t(`shell.designer.${label}`) : label })),
            selectable: true,
            selectedKeys: WIDTH_PRESETS.some(({ value }) => value === width.span) ? [String(width.span)] : [],
            onClick: ({ key }) => useDesigner.getState().setSpan(width.key, Number(key), 'push'),
          }}
        >
          <Tooltip title={t('shell.designer.widthMenu')}>
            <button type="button" className="fd-item__tool" onClick={(e) => e.preventDefault()}>
              <ColumnWidthOutlined />
            </button>
          </Tooltip>
        </Dropdown>
      )}
      <Tooltip title={`${tf('languages.Apps.FormDesignPage.copy')} (Ctrl+D)`}>
        <button type="button" className="fd-item__tool" onClick={duplicateSelected}>
          <CopyOutlined />
        </button>
      </Tooltip>
      <Tooltip title={`${tf('languages.Apps.FormDesignPage.delete')} (Delete)`}>
        <button type="button" className="fd-item__tool" onClick={removeSelectedWithToast}>
          <DeleteOutlined />
        </button>
      </Tooltip>
    </div>
  );
}

/** 右下角的调宽把手（悬停或选中时出现）：拖动时按 24 栏取整，不能超过这一行剩余的宽度。 */
function ResizeHandle({ controlKey, parentKey, rowIndex, span }: { controlKey: string; parentKey?: string; rowIndex: number; span: number }) {
  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    // 悬停时把手就在，但宽度工具栏只给选中的控件：拖把手之前先选中
    useDesigner.getState().selectKey(controlKey);
    const rowEl = (event.currentTarget as HTMLElement).closest<HTMLElement>('.fd-row');
    const itemEl = (event.currentTarget as HTMLElement).closest<HTMLElement>('.fd-item');
    if (!rowEl || !itemEl) return;
    const rect = rowEl.getBoundingClientRect();
    // 控件不一定从行首开始，宽度按"指针到控件左边缘"算
    const itemLeft = itemEl.getBoundingClientRect().left;
    // 连续拖动期间关掉宽度补间（每一帧都在改 span，过渡会拖着指针走），松手后的最后一次改动才补间到位
    itemEl.classList.add('fd-item--resizing');

    const onMove = (ev: PointerEvent) => {
      const state = useDesigner.getState();
      const row = gridRows(state.doc, parentKey)?.[rowIndex] ?? [];
      const others = rowWidth(row, state.doc.controls, state.view, controlKey);
      const raw = Math.round(((ev.clientX - itemLeft) / rect.width) * 24);
      const next = Math.max(1, Math.min(24 - others, raw));
      if (next !== span) state.setSpan(controlKey, next, 'merge');
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      itemEl.classList.remove('fd-item--resizing');
      useDesigner.getState().endMerge();
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  return <div className="fd-item__resize" onPointerDown={onPointerDown} />;
}
