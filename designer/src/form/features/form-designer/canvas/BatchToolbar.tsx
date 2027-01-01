import { ColumnWidthOutlined, CopyOutlined, DeleteOutlined } from '@ant-design/icons';
import { Dropdown, Tooltip } from 'antd';
import { memo, type PointerEvent as ReactPointerEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useDesigner } from '../model/designerStore';
import { isFullRow } from '../model/layoutOps';
import { removeSelectedWithToast } from '../removeSelectedWithToast';
import { WIDTH_PRESETS } from './ControlItem';

/**
 * 多选时浮在画布顶部的批量工具条：已选数量、宽度档、复制、删除。
 * 单个控件的工具栏（ControlItemToolbar）在多选时会隐藏，批量操作都走这里。
 */
export const BatchToolbar = memo(function BatchToolbar() {
  const { t } = useTranslation();
  const count = useDesigner((s) => s.selection.length);
  // 有能调宽度的控件（非整行型）才给宽度档；全选了子表、容器这类就只剩复制和删除
  const spanAble = useDesigner((s) => s.selection.some((key) => !isFullRow(s.doc.controls[key])));
  if (count < 2) return null;

  const onPointerDown = (event: ReactPointerEvent) => event.stopPropagation();

  return (
    <div className="fd-batch" onPointerDown={onPointerDown}>
      <div className="fd-batch__bar">
        <span className="fd-batch__count">{t('shell.designer.multiSelected', { n: count })}</span>
        {spanAble && (
          <Dropdown
            trigger={['click']}
            menu={{
              items: WIDTH_PRESETS.map(({ value, label, i18n }) => ({ key: String(value), label: i18n ? t(`shell.designer.${label}`) : label })),
              onClick: ({ key }) => useDesigner.getState().setSpanMulti(useDesigner.getState().selection, Number(key)),
            }}
          >
            <Tooltip title={t('shell.designer.widthMenu')}>
              <button type="button" className="fd-item__tool" onClick={(e) => e.preventDefault()}>
                <ColumnWidthOutlined />
              </button>
            </Tooltip>
          </Dropdown>
        )}
        <Tooltip title="Ctrl+D">
          <button type="button" className="fd-item__tool" onClick={() => useDesigner.getState().duplicateSelected()}>
            <CopyOutlined />
          </button>
        </Tooltip>
        <Tooltip title="Delete">
          <button type="button" className="fd-item__tool" onClick={removeSelectedWithToast}>
            <DeleteOutlined />
          </button>
        </Tooltip>
      </div>
    </div>
  );
});
