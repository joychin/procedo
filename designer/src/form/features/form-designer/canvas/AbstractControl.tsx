import { QuestionCircleOutlined } from '@ant-design/icons';
import { Tooltip } from 'antd';
import type { ReactNode } from 'react';
import { hasLabel, isLayoutType } from '@/spec';
import type { FormControlType } from '@/spec/enums';
import type { ControlTypeId, FormControl, SheetViewType } from '@/spec/types';
import { isPluginType } from '../plugins/registry';
import type { DataLocale } from '../model/options';
import { getControlName } from '../model/options';
import { DesignWidget } from './controls/DesignWidget';

/**
 * 字段：标签 + 设计态控件。对应原版的 abstract-control + h-label + base-control。
 * 布局类控件（分组标题、描述说明、分割线等）没有标签；扩展控件一律有标签。
 * 传了 children 就用它代替设计态控件（容器类控件要在这里放自己的内容区，见 containers.tsx）。
 */
export function AbstractControl({
  control,
  view,
  locale,
  layoutType,
  children,
  required,
}: {
  control: FormControl;
  view: SheetViewType;
  locale: DataLocale;
  layoutType: 'horizontal' | 'vertical';
  children?: ReactNode;
  /** 必填星号。不传按"配了必填规则就显示"算；可交互预览里按规则算出来再传进来 */
  required?: boolean;
}) {
  const name = getControlName(control, locale);
  const tips = typeof control.options.tips === 'string' ? control.options.tips : '';
  const isLayout = controlHasNoLabel(control.type);
  const showLabel = !isLayout && control.options.labelVisible !== false;
  const vertical = layoutType === 'vertical' || view === 'mobile';
  const shownRequired = required ?? isRequired(control.options);
  const content = children ?? <DesignWidget control={control} view={view} locale={locale} />;

  if (!showLabel) {
    return (
      <div className="fd-field fd-field--no-label">
        <div className="fd-field__control">{content}</div>
      </div>
    );
  }

  return (
    <div className={`fd-field ${vertical ? 'fd-field--vertical' : 'fd-field--horizontal'}`}>
      <label className="fd-field__label" title={name}>
        <span className="fd-field__name">
          {shownRequired && <span className="fd-field__required">*</span>}
          <span className="fd-ellipsis">{name}</span>
        </span>
        {tips && (
          <Tooltip title={tips}>
            <QuestionCircleOutlined className="fd-field__tip" />
          </Tooltip>
        )}
      </label>
      <div className="fd-field__control">{content}</div>
    </div>
  );
}

/** 布局类控件（没有标签那种）。扩展控件一律按有标签处理。 */
function controlHasNoLabel(type: ControlTypeId): boolean {
  if (isPluginType(type)) return false;
  return isLayoutType(type as FormControlType) || !hasLabel(type as FormControlType);
}

/** 是否显示必填星号。原版"是否必填"是一个条件公式，只有非空时才算必填。 */
export function isRequired(options: FormControl['options']): boolean {
  const value = options.requiredFormula;
  if (value == null || value === '') return false;
  if (value === false) return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === 'object') return Object.keys(value).length > 0;
  return value !== 'false';
}
