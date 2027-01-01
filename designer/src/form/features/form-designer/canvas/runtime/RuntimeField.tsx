import { Checkbox, DatePicker, Input, InputNumber, Radio, Rate, Select, Switch, TimePicker } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { createContext, useContext, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useStore } from 'zustand';
import { FormControlType } from '@/spec';
import type { FormControl, SheetViewType } from '@/spec/types';
import type { DataLocale } from '../../model/options';
import { resolveOptionLabels, useDataLocale } from '../../model/options';
import { DesignWidget } from '../controls/DesignWidget';
import { PluginRuntimeWidget } from '../controls/pluginRender';
import { isPluginType } from '../../plugins/registry';
import type { RuntimeStore } from './runtimeStore';

/** 预览期间的取值上下文：每个字段从里面读自己的值和规则 */
export const RuntimeContext = createContext<RuntimeStore | null>(null);

export function useRuntime(): RuntimeStore {
  const runtime = useContext(RuntimeContext);
  if (!runtime) throw new Error('useRuntime 必须在 <RuntimeForm> 内使用');
  return runtime;
}

const text = (value: unknown) => (value == null ? '' : String(value));
const list = (value: unknown): string[] => (Array.isArray(value) ? value.map((item) => String(item)) : []);

/**
 * 可交互预览里的一个字段：读自己的值和规则，按控件类型给一个能输入的控件。
 * 依赖后端数据的（选人、关联表单、地址库）和只读的系统字段，沿用设计态的样子。
 */
export function RuntimeField({ control, view }: { control: FormControl; view: SheetViewType }) {
  const { t } = useTranslation();
  const runtime = useRuntime();
  const locale = useDataLocale();
  const key = control.key;
  const value = useStore(runtime, (s) => s.values[key] ?? s.computed[key]);
  const readonly = useStore(runtime, (s) => s.rules[key]?.readonly === true);
  const error = useStore(runtime, (s) => (s.rules[key]?.visible ? s.errors[key] : undefined));
  const set = (next: unknown) => runtime.getState().set(key, next);

  return (
    <>
      {renderWidget(control, view, locale, value, set, readonly, error ? 'error' : undefined)}
      {/* 扩展控件：插件自己负责渲染，值的存取和校验仍走核心 */}
      {error && <div className="fd-runtime__error">{t(error === 'invalid' ? 'shell.designer.preview.invalid' : 'shell.designer.preview.required')}</div>}
    </>
  );
}

function renderWidget(
  control: FormControl,
  view: SheetViewType,
  locale: DataLocale,
  value: unknown,
  set: (next: unknown) => void,
  readonly: boolean,
  status: 'error' | undefined,
): ReactNode {
  const full = { width: '100%' as const };
  const placeholder = String(control.options.placeholder || '请输入');
  if (isPluginType(control.type)) {
    return <PluginRuntimeWidget control={control} view={view} locale={locale} value={value} onChange={set} disabled={readonly} status={status} />;
  }
  switch (control.type) {
    case FormControlType.Text:
    case FormControlType.Phone:
    case FormControlType.Url:
    case FormControlType.CustomText:
      return (
        <Input
          value={text(value)}
          disabled={readonly}
          status={status}
          placeholder={placeholder}
          maxLength={typeof control.options.maxLength === 'number' ? control.options.maxLength : undefined}
          allowClear
          onChange={(e) => set(e.target.value)}
        />
      );
    case FormControlType.Textarea:
      return <Input.TextArea rows={3} value={text(value)} disabled={readonly} status={status} placeholder={placeholder} onChange={(e) => set(e.target.value)} />;
    case FormControlType.Number:
      return (
        <InputNumber
          style={full}
          value={typeof value === 'number' ? value : value === '' || value == null ? null : Number(value)}
          disabled={readonly}
          status={status}
          placeholder={placeholder}
          precision={typeof control.options.precision === 'number' ? control.options.precision : undefined}
          onChange={(next) => set(next)}
        />
      );
    case FormControlType.Date: {
      const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : 'YYYY-MM-DD';
      return <DatePicker style={full} value={value ? dayjs(text(value)) : null} disabled={readonly} status={status} format={format} placeholder="请选择日期" onChange={(_, dateText) => set(dateText)} />;
    }
    case FormControlType.Time: {
      const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : 'HH:mm';
      return <TimePicker style={full} value={value ? dayjs(text(value), format) : null} disabled={readonly} status={status} format={format} placeholder="请选择时间" onChange={(_, timeText) => set(timeText)} />;
    }
    case FormControlType.DateRange:
    case FormControlType.TimeRange: {
      const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : control.type === FormControlType.TimeRange ? 'HH:mm' : 'YYYY-MM-DD';
      const range = list(value);
      const parse = (item: string) => (item ? dayjs(item, format) : null);
      const RangePicker = control.type === FormControlType.TimeRange ? TimePicker.RangePicker : DatePicker.RangePicker;
      return (
        <RangePicker
          style={full}
          value={range.length === 2 ? ([parse(range[0]!), parse(range[1]!)] as [Dayjs | null, Dayjs | null]) : null}
          disabled={readonly}
          status={status}
          format={format}
          onChange={(_, dateText) => set(dateText as [string, string])}
        />
      );
    }
    case FormControlType.NumberRange: {
      const range = list(value);
      return (
        <div className="fd-range">
          <InputNumber style={full} value={range[0] ? Number(range[0]) : null} disabled={readonly} placeholder="最小值" onChange={(next) => set([next, range[1] ?? ''])} />
          <span className="fd-range__sep">—</span>
          <InputNumber style={full} value={range[1] ? Number(range[1]) : null} disabled={readonly} placeholder="最大值" onChange={(next) => set([range[0] ?? '', next])} />
        </div>
      );
    }
    case FormControlType.Rate:
      return <Rate value={typeof value === 'number' ? value : 0} disabled={readonly} onChange={(next) => set(next)} />;
    case FormControlType.Logic:
      return <Switch checked={value === true || value === 'true'} disabled={readonly} onChange={(next) => set(next)} />;
    case FormControlType.Radio: {
      const labels = resolveOptionLabels(control, locale);
      const vertical = control.options.direction === 'vertical' || view === 'mobile';
      return (
        <Radio.Group className={vertical ? 'fd-options fd-options--vertical' : 'fd-options'} value={text(value)} disabled={readonly} onChange={(e) => set(e.target.value)}>
          {labels.map((label) => (
            <Radio key={label} value={label}>
              {label}
            </Radio>
          ))}
        </Radio.Group>
      );
    }
    case FormControlType.Checkbox: {
      const labels = resolveOptionLabels(control, locale);
      const vertical = control.options.direction === 'vertical' || view === 'mobile';
      return (
        <Checkbox.Group className={vertical ? 'fd-options fd-options--vertical' : 'fd-options'} value={list(value)} disabled={readonly} onChange={(next) => set(next)}>
          {labels.map((label) => (
            <Checkbox key={label} value={label}>
              {label}
            </Checkbox>
          ))}
        </Checkbox.Group>
      );
    }
    case FormControlType.Dropdown:
    case FormControlType.DropdownMulti: {
      const labels = resolveOptionLabels(control, locale);
      const multiple = control.type === FormControlType.DropdownMulti;
      return (
        <Select
          style={full}
          disabled={readonly}
          status={status}
          allowClear
          mode={multiple ? 'multiple' : undefined}
          value={multiple ? list(value) : text(value) || null}
          placeholder={String(control.options.emptyValue || '请选择')}
          options={labels.map((label) => ({ value: label, label }))}
          onChange={(next) => set(next)}
        />
      );
    }
    case FormControlType.Address:
      return (
        <div className="fd-stack">
          <Input disabled placeholder="请选择省 / 市 / 区" suffix={<span className="fd-widget-icon">（预览未接入地址库）</span>} />
          <Input value={text(value)} disabled={readonly} status={status} placeholder="请输入详细地址" onChange={(e) => set(e.target.value)} />
        </div>
      );
    case FormControlType.ApprovalOpinion:
      return <Input.TextArea rows={3} value={text(value)} disabled={readonly} status={status} placeholder="请填写审批意见" onChange={(e) => set(e.target.value)} />;
    case FormControlType.Formula:
      return <Input readOnly value={text(value)} placeholder="计算结果（自动计算）" />;
    default:
      // 选人、关联表单、附件、系统字段……沿用设计态的样子；按钮也走这里（它的动作要靠流程）
      return <DesignWidget control={control} view={view} locale={locale} />;
  }
}
