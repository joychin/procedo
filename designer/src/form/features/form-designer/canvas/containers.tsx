import { PlusOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { useDraggable, useDroppable } from '@dnd-kit/core';
import { Select, Tabs, Tag } from 'antd';
import { Fragment, memo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useTf } from '@/app/i18nUtils';
import { FormControlType } from '@/spec';
import type { FormControl } from '@/spec/types';
import { useDesigner } from '../model/designerStore';
import { useFormDoc, useDocControl } from './FormDocContext';
import { createControl, type TabHead } from '../model/factory';
import { getControlName, localize, presetButtons, useDataLocale } from '../model/options';
import { isRequired } from './AbstractControl';
import { ControlItemToolbar } from './ControlItem';
import { IconFont } from './IconFont';
import { controlId, sheetColumnsId } from './dnd';
import { useFlipSiblings } from './useFlipSiblings';

const NO_KEYS: string[] = [];
const NO_WIDTHS: Array<number | undefined> = [];
/** 子表一列的默认宽度 */
const DEFAULT_COLUMN_WIDTH = 150;
/** 网页嵌入一行的高度（原版按行数算高度） */
const IFRAME_ROW_HEIGHT = 56;

export interface FrameProps {
  control: FormControl;
  /** 设计态：表头的列可以拖动、列条可以接收拖放（需要 dnd-kit 上下文）。预览里传 false */
  design: boolean;
  /** 怎么渲染里面的网格（容器里、标签页某一页里）。不传就只画个占位：拖动时的影子不需要里面的小行 */
  renderGrid?: (parentKey: string) => ReactNode;
}

function stopPropagation(event: ReactPointerEvent) {
  event.stopPropagation();
}

function columnWidth(control: FormControl | undefined): number {
  const own = control?.options.width;
  return typeof own === 'number' && own > 0 ? own : DEFAULT_COLUMN_WIDTH;
}

// ---------- 容器 ----------

interface BorderStyle {
  borderWidth?: number;
  lineColor?: string;
  borderRadius?: number;
}

/** 表单容器：一个带边框的区域，里面和根布局一样是一行一行的 */
export function ContainerFrame({ control, renderGrid }: FrameProps) {
  const tf = useTf();
  const locale = useDataLocale();
  const style = control.options.styleInfo as BorderStyle | undefined;
  return (
    <div
      className="fd-container"
      style={{
        borderWidth: typeof style?.borderWidth === 'number' ? style.borderWidth : 1,
        borderColor: style?.lineColor || '#d4d5d6',
        borderRadius: typeof style?.borderRadius === 'number' ? style.borderRadius : 2,
      }}
    >
      {renderGrid ? (
        renderGrid(control.key)
      ) : (
        <div className="fd-frame-placeholder">{tf('languages.Apps.FormDesignPage.dragToContainer', { name: getControlName(control, locale) })}</div>
      )}
    </div>
  );
}

// ---------- 标签页 ----------

interface TabsStyle {
  style?: string;
  fontSize?: number;
  textColor?: string;
  blod?: boolean;
  italic?: boolean;
}

/** 标签页：每个页签对应一个 TabsPanel 控件（key 存在页签上），里面是一个网格 */
export function TabsFrame({ control, renderGrid }: FrameProps) {
  const locale = useDataLocale();
  const [active, setActive] = useState<string | undefined>(undefined);
  const heads = Array.isArray(control.options.heads) ? (control.options.heads as TabHead[]) : [];
  const panels = control.panels ?? [];
  const style = control.options.styleInfo as TabsStyle | undefined;
  const font: CSSProperties | undefined =
    style?.textColor || style?.fontSize || style?.blod || style?.italic
      ? {
          color: style.textColor || undefined,
          fontSize: style.fontSize || undefined,
          fontWeight: style.blod ? 600 : undefined,
          fontStyle: style.italic ? 'italic' : undefined,
        }
      : undefined;

  const current = heads.some((head) => head.key === active) ? active : (heads.find((head) => head.active)?.key ?? heads[0]?.key);

  return (
    <Tabs
      className="fd-tabs"
      activeKey={current}
      onChange={setActive}
      type={style?.style === 'card' ? 'card' : 'line'}
      items={heads.map((head, index) => {
        const panelKey = head.key ?? panels[index];
        return {
          key: panelKey ?? `tab-${index}`,
          label: <span style={font}>{localize({ name_i18n: head.name_i18n, name: head.title ?? head.name }, locale, `Tab ${index + 1}`)}</span>,
          children:
            panelKey && renderGrid ? (
              <div className="fd-tabs__panel">{renderGrid(panelKey)}</div>
            ) : (
              <div className="fd-tabs__panel fd-tabs__panel--placeholder" />
            ),
        };
      })}
    />
  );
}

// ---------- 子表 ----------

/** 汇总行的统计方式（原版的 statisticMode，文案沿用原版） */
const STATISTIC_MODES = [
  { value: 'none', label: '不统计' },
  { value: 'sum', label: '求和' },
  { value: 'avg', label: '平均值' },
  { value: 'min', label: '最小值' },
  { value: 'max', label: '最大值' },
];

/** 子表：表头（每一列是一个控件，可以拖动、可以拖入）+ 几行空行示意 + 可选的汇总行 */
export function SheetFrame({ control, design }: FrameProps) {
  const locale = useDataLocale();
  const doc = useFormDoc();
  const designerColumns = useDesigner((s) => (doc ? undefined : s.doc.controls[control.key]?.columns));
  const designerWidths = useDesigner(useShallow((s) => (doc ? NO_WIDTHS : (s.doc.controls[control.key]?.columns ?? []).map((key) => columnWidth(s.doc.controls[key])))));
  const columns = (doc ? doc.controls[control.key]?.columns : designerColumns) ?? NO_KEYS;
  const widths = doc ? columns.map((key) => columnWidth(doc.controls[key])) : designerWidths;
  const rows = Math.max(1, Math.floor(Number(control.options.rows) || 2));
  const buttons = presetButtons(control).filter((button) => button.visible !== false);

  return (
    <div className="fd-sheet">
      {buttons.length > 0 && (
        <div className="fd-sheet__tools" onPointerDown={stopPropagation}>
          {buttons.map((button) => (
            <Tag key={button.code} className="fd-sheet__button">
              {localize(button, locale, button.name)}
            </Tag>
          ))}
        </div>
      )}
      <div className="fd-sheet__table">
        {design ? (
          <SheetHead sheetKey={control.key} columns={columns} />
        ) : (
          <div className="fd-sheet__head">
            {columns.map((key) => (
              <StaticColumn key={key} controlKey={key} />
            ))}
          </div>
        )}
        {Array.from({ length: rows }, (_, index) => (
          <div key={index} className="fd-sheet__row">
            {columns.map((key, i) => (
              <span key={key} className="fd-sheet__cell fd-sheet__cell--body" style={{ width: widths[i] }} />
            ))}
          </div>
        ))}
        {control.options.showTotal === true && (
          <div className="fd-sheet__row fd-sheet__row--total" onPointerDown={stopPropagation}>
            <span className="fd-sheet__cell fd-sheet__cell--label">汇总</span>
            {columns.map((key) => (
              <TotalCell key={key} controlKey={key} design={design} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** 表头：整条是放置目标（往里拖就是加一列），每一列自己又是可以拖走的控件 */
const SheetHead = memo(function SheetHead({ sheetKey, columns }: { sheetKey: string; columns: string[] }) {
  const { t } = useTranslation();
  const tf = useTf();
  const headRef = useRef<HTMLDivElement | null>(null);
  const { setNodeRef } = useDroppable({ id: sheetColumnsId(sheetKey), data: { parentKey: sheetKey, rowIndex: 0 } });
  // 占位洞画在哪一列前面；null 表示排在最后，undefined 表示这一条上没有提示
  const beforeKey = useDesigner((s) => {
    const hint = s.dropHint;
    return hint && hint.parentKey === sheetKey && !hint.bar ? hint.beforeKey : undefined;
  });
  useFlipSiblings(headRef);

  const setHeadRef = (node: HTMLDivElement | null) => {
    headRef.current = node;
    setNodeRef(node);
  };

  const addColumn = () => {
    const store = useDesigner.getState();
    const n = columns.length + 1;
    const { control } = createControl({ type: FormControlType.Text, framework: store.doc.attributes.formFramework });
    control.options.name = t('shell.designer.newColumn', { n });
    store.insertControl(control, { parentKey: sheetKey, rowIndex: 0, index: columns.length });
  };

  return (
    <div ref={setHeadRef} data-drop-id={sheetColumnsId(sheetKey)} className="fd-sheet__head">
      {columns.map((key) => (
        <Fragment key={key}>
          {beforeKey === key && (
            <span className="fd-drop-hole fd-drop-hole--col">
              <span className="fd-drop-hole__label">{tf('shell.designer.dropHere')}</span>
            </span>
          )}
          <SheetColumn key={key} controlKey={key} />
        </Fragment>
      ))}
      {beforeKey === null && (
        <span className="fd-drop-hole fd-drop-hole--col">
          <span className="fd-drop-hole__label">{tf('shell.designer.dropHere')}</span>
        </span>
      )}
      <button type="button" className="fd-sheet__add" title={t('shell.designer.addColumn')} onPointerDown={stopPropagation} onClick={addColumn}>
        <PlusOutlined />
      </button>
    </div>
  );
});

/** 表头里的一列 */
const SheetColumn = memo(function SheetColumn({ controlKey }: { controlKey: string }) {
  const locale = useDataLocale();
  const control = useDesigner((s) => s.doc.controls[controlKey]);
  const selected = useDesigner((s) => s.selection.includes(controlKey));
  const selectKey = useDesigner((s) => s.selectKey);
  const { attributes, listeners, setNodeRef } = useDraggable({ id: controlId(controlKey), data: { key: controlKey } });

  if (!control) return null;

  // 和画布上的控件一样：按下就选中，拖动交给 dnd-kit
  const onPointerDown = (event: ReactPointerEvent) => {
    listeners?.onPointerDown?.(event);
    event.stopPropagation();
    selectKey(controlKey, event.shiftKey || event.ctrlKey || event.metaKey);
  };

  return (
    <div
      ref={setNodeRef}
      {...attributes}
      data-control-key={controlKey}
      className={`fd-sheet__cell fd-sheet__cell--head ${selected ? 'fd-sheet__cell--selected' : ''}`}
      style={{ width: columnWidth(control) }}
      onPointerDown={onPointerDown}
    >
      {isRequired(control.options) && <span className="fd-field__required">*</span>}
      <span className="fd-ellipsis">{getControlName(control, locale)}</span>
      {selected && <ControlItemToolbar />}
    </div>
  );
});

/** 预览里的表头列：只显示名称 */
const StaticColumn = memo(function StaticColumn({ controlKey }: { controlKey: string }) {
  const locale = useDataLocale();
  const control = useDocControl(controlKey);
  if (!control) return null;
  return (
    <span className="fd-sheet__cell fd-sheet__cell--head" style={{ width: columnWidth(control) }}>
      {isRequired(control.options) && <span className="fd-field__required">*</span>}
      <span className="fd-ellipsis">{getControlName(control, locale)}</span>
    </span>
  );
});

/** 汇总行的一个格子：设计态里数值列可以选统计方式，其它列划一道；预览里只显示选中 / 默认的统计方式 */
const TotalCell = memo(function TotalCell({ controlKey, design }: { controlKey: string; design: boolean }) {
  const control = useDocControl(controlKey);
  const updateOptions = useDesigner((s) => s.updateOptions);
  if (!control) return null;
  const style = { width: columnWidth(control) };
  if (control.type !== FormControlType.Number) {
    return (
      <span className="fd-sheet__cell fd-sheet__cell--dash" style={style}>
        —
      </span>
    );
  }
  const mode = typeof control.options.statisticMode === 'string' ? control.options.statisticMode : 'none';
  const label = STATISTIC_MODES.find((item) => item.value === mode)?.label ?? STATISTIC_MODES[0]!.label;
  if (!design) {
    return (
      <span className="fd-sheet__cell" style={style}>
        {label}
      </span>
    );
  }
  return (
    <span className="fd-sheet__cell" style={style}>
      <Select
        size="small"
        variant="borderless"
        style={{ width: '100%' }}
        value={mode}
        options={STATISTIC_MODES}
        onChange={(value) => updateOptions(controlKey, { statisticMode: value })}
      />
    </span>
  );
});

// ---------- 网页嵌入 ----------

/** 网页嵌入：设计态只画一个带链接图标的占位框 */
export function IframeFrame({ control }: FrameProps) {
  const { t } = useTranslation();
  const rows = Math.max(1, Math.floor(Number(control.options.maxRows) || 2));
  const url = typeof control.options.iframeLinkUrl === 'string' ? control.options.iframeLinkUrl : '';
  return (
    <div className="fd-iframe" style={{ height: rows * IFRAME_ROW_HEIGHT + 20 }}>
      <IconFont type="h-icon-all-link-o" className="fd-widget-icon" />
      <span className="fd-ellipsis">{url || t('shell.designer.iframeNoUrl')}</span>
    </div>
  );
}
