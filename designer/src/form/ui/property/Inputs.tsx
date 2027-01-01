import { QuestionCircleOutlined } from '@ant-design/icons';
import { Checkbox, ColorPicker, DatePicker, Input, InputNumber, Radio, Select, Switch, Tooltip, TreeSelect } from 'antd';
import type { Dayjs } from 'dayjs';
import dayjs from 'dayjs';
import { useState, type ComponentType } from 'react';
import type { PropertyConduct } from '@/spec';
import { InputMethod } from '@/spec/enums';
import { getModalEditor, usePropertyModal } from './ModalHost';
import { relabel } from './terminology';
import { normalizeOptionsSet } from './optionsSet';

/**
 * 属性输入组件：按描述符的 type（原版的输入方式枚举）分发。
 * 每个组件只管"一个值怎么改"，写回文档、撤销历史都交给上层。
 */

export interface InputRenderProps {
  /** InputMethod 数值；未知值按文本处理 */
  type: unknown;
  value: unknown;
  descriptor: PropertyConduct;
  /** 所属控件的全部属性值（弹窗编辑器要读写多个字段） */
  values: Record<string, unknown>;
  /** 这个属性的名称 */
  fieldKey: string;
  /** typing=true 表示连续输入中，撤销时合并成一步 */
  onChange: (value: unknown, typing?: boolean) => void;
  /** 弹窗编辑器确定后，把多个字段的改动作为一步写回 */
  onPatch: (patch: Record<string, unknown>) => void;
  /** 一次输入结束（失焦） */
  onCommit?: () => void;
  disabled?: boolean;
}

const customInputs = new Map<string, ComponentType<InputRenderProps>>();

/** 登记一种自己的输入方式：描述符的 type 写这个名字就用这个组件渲染 */
export function registerInputType(type: string, component: ComponentType<InputRenderProps>): void {
  customInputs.set(type, component);
}

export function renderInput(props: InputRenderProps) {
  const custom = typeof props.type === 'string' ? customInputs.get(props.type) : undefined;
  if (custom) {
    const Component = custom;
    return <Component {...props} />;
  }
  // 本地版加的一种输入方式：颜色（原版的颜色都是写死在弹窗里的）
  if (props.type === 'color') return <ColorInput {...props} />;
  if (props.type === 'number') return <NumberInput {...props} />;
  const method = typeof props.type === 'number' ? props.type : Number(props.type);
  switch (method) {
    case InputMethod.Boolean:
    case InputMethod.Logic:
      return <BooleanInput {...props} />;
    case InputMethod.Dropdown:
      return <DropdownInput {...props} />;
    case InputMethod.Modal:
    case InputMethod.CustomModal:
      return <ModalInput {...props} />;
    case InputMethod.Date:
      return <DateInput {...props} />;
    case InputMethod.SelectTree:
    case InputMethod.Tree:
      return <TreeInput {...props} />;
    case InputMethod.Userpicker:
      return <UserPickerInput {...props} />;
    case InputMethod.Array:
      return <ArrayInput {...props} />;
    case InputMethod.Checkbox:
      return <CheckboxInput {...props} />;
    case InputMethod.RadioGroup:
      return <RadioGroupInput {...props} />;
    case InputMethod.CheckboxGroup:
      return <CheckboxGroupInput {...props} />;
    default:
      return <StringInput {...props} />;
  }
}

type InputProps = Omit<InputRenderProps, 'type'>;

type Options = Record<string, unknown>;

function optionsOf(descriptor: PropertyConduct): Options {
  return (descriptor.options ?? {}) as Options;
}

function listOf(options: Options): Array<{ value: unknown; label: string }> {
  const list = options.list;
  if (!Array.isArray(list)) return [];
  return list.map((item) => {
    if (item && typeof item === 'object' && 'value' in item) {
      const entry = item as { value: unknown; label?: unknown; name?: unknown };
      return { value: entry.value, label: String(entry.label ?? entry.name ?? entry.value) };
    }
    return { value: item, label: String(item) };
  });
}

function getIn(obj: unknown, path: string[]): unknown {
  let cur = obj;
  for (const key of path) {
    if (!cur || typeof cur !== 'object') return undefined;
    cur = (cur as Record<string, unknown>)[key];
  }
  return cur;
}

export function tipOf(descriptor: PropertyConduct): string | null {
  const tip = descriptor.tip;
  if (!tip) return null;
  if (typeof tip === 'string') return tip;
  const content = (tip as { content?: unknown }).content;
  return content ? String(content) : null;
}

export function PropertyTip({ content }: { content: string }) {
  if (!content) return null;
  return (
    <Tooltip title={content}>
      <QuestionCircleOutlined className="prop-tip-icon" />
    </Tooltip>
  );
}

/** 颜色：色板 + 十六进制文本 */
function ColorInput({ value, onChange, onCommit, disabled }: InputProps) {
  const color = typeof value === 'string' && value ? value : '#d4d5d6';
  return (
    <span className="prop-color">
      <ColorPicker size="small" disabled={disabled} value={color} onChangeComplete={(next) => onChange(next.toHexString())} />
      <Input size="small" className="prop-color__text" disabled={disabled} value={color} onChange={(e) => onChange(e.target.value, true)} onBlur={onCommit} />
    </span>
  );
}

/** 数字：原版的数值属性都走弹窗，这里给容器边框之类的简单数值用 */
function NumberInput({ value, descriptor, onChange, onCommit, disabled }: InputProps) {
  const options = optionsOf(descriptor);
  return (
    <InputNumber
      size="small"
      disabled={disabled}
      style={{ width: '100%' }}
      min={typeof options.min === 'number' ? options.min : undefined}
      max={typeof options.max === 'number' ? options.max : undefined}
      precision={typeof options.precision === 'number' ? options.precision : 0}
      value={typeof value === 'number' ? value : typeof value === 'string' && value ? Number(value) : null}
      onChange={(next) => onChange(typeof next === 'number' ? next : options.min ?? 0, true)}
      onBlur={onCommit}
    />
  );
}

function BooleanInput({ value, descriptor, onChange, disabled }: InputProps) {
  const valueMap = optionsOf(descriptor).valueMap as Record<string, unknown> | undefined;
  // valueMap 把开关状态映射成别的取值，例如 { true: "open", false: "close" }
  const checked = valueMap ? String(value) === String(valueMap.true) : value === true;
  return (
    <Switch
      size="small"
      disabled={disabled}
      checked={checked}
      onChange={(next) => onChange(valueMap ? (next ? valueMap.true : valueMap.false) : next)}
    />
  );
}

function StringInput({ value, descriptor, onChange, onCommit, disabled }: InputProps) {
  const options = optionsOf(descriptor);
  const text = value == null ? '' : String(value);
  const maxLength =
    (getIn(options, ['regexps', 'maxLength', 'len']) as number | undefined) ??
    (typeof options.maxLength === 'number' ? options.maxLength : undefined);
  const placeholder = typeof options.placeholder === 'string' ? options.placeholder : undefined;
  const [error, setError] = useState<string | null>(null);
  const multiline = options.multiLine === true || typeof options.autoSize === 'object';

  // 失焦时按描述符里的 regexps 校验一遍
  const validate = () => {
    const regexps = (options.regexps ?? {}) as Options;
    let message: string | null = null;
    const required = regexps.required;
    if (required && !text.trim()) message = String(required);
    const rules = Array.isArray(regexps.regexps) ? (regexps.regexps as Options[]) : [];
    for (const rule of rules) {
      if (message) break;
      // 导出的描述符里正则是 { __regexp: "..." } 形式
      const source = (rule.regexp as { __regexp?: string } | undefined)?.__regexp;
      if (!source || !text) continue;
      try {
        if (!new RegExp(source).test(text)) message = String(rule.message ?? '格式不正确');
      } catch {
        // 非法正则，忽略这条规则
      }
    }
    setError(message);
    onCommit?.();
  };

  const shared = {
    size: 'small' as const,
    disabled,
    maxLength,
    placeholder,
    value: text,
    status: error ? ('error' as const) : undefined,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (error) setError(null);
      onChange(e.target.value, true);
    },
    onBlur: validate,
  };
  return (
    <div className="prop-input">
      {multiline ? <Input.TextArea {...shared} autoSize={(options.autoSize as object | undefined) ?? { minRows: 2, maxRows: 4 }} /> : <Input {...shared} />}
      {error && <div className="prop-input__error">{error}</div>}
    </div>
  );
}

function DropdownInput({ value, descriptor, onChange, onCommit, disabled }: InputProps) {
  const options = optionsOf(descriptor);
  const multiple = options.multiple === true || Array.isArray(value);
  return (
    <Select
      size="small"
      disabled={disabled}
      allowClear
      style={{ width: '100%' }}
      options={listOf(options)}
      mode={multiple ? 'multiple' : undefined}
      value={value == null ? null : (value as never)}
      onChange={(next) => onChange(next as unknown)}
      onBlur={onCommit}
    />
  );
}

function RadioGroupInput({ value, descriptor, onChange, disabled }: InputProps) {
  const options = optionsOf(descriptor);
  // 选项多的（比如"无参与者"有六个）竖着排
  return (
    <Radio.Group
      size="small"
      disabled={disabled}
      className={options.vertical === true ? 'prop-radio--vertical' : undefined}
      options={listOf(options)}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function CheckboxGroupInput({ value, descriptor, onChange, disabled }: InputProps) {
  const checked = Array.isArray(value) ? (value as unknown[]) : [];
  return <Checkbox.Group disabled={disabled} options={listOf(optionsOf(descriptor))} value={checked} onChange={(next) => onChange(next as unknown[])} />;
}

function CheckboxInput({ value, onChange, disabled }: InputProps) {
  return <Checkbox disabled={disabled} checked={value === true} onChange={(e) => onChange(e.target.checked)} />;
}

function DateInput({ value, onChange, onCommit, disabled }: InputProps) {
  const parsed = typeof value === 'string' && value ? dayjs(value) : null;
  return (
    <DatePicker
      size="small"
      disabled={disabled}
      style={{ width: '100%' }}
      value={parsed as Dayjs | null}
      onChange={(next) => onChange(next ? next.format('YYYY-MM-DD') : '')}
      onBlur={onCommit}
    />
  );
}

function TreeInput({ value, descriptor, onChange, disabled }: InputProps) {
  const treeData = (optionsOf(descriptor).data as unknown[] | undefined) ?? [];
  return (
    <TreeSelect
      size="small"
      disabled={disabled || treeData.length === 0}
      style={{ width: '100%' }}
      treeData={treeData as never[]}
      value={value as never}
      placeholder={treeData.length === 0 ? '暂无可选数据' : '请选择'}
      allowClear
      onChange={(next) => onChange(next as unknown)}
    />
  );
}

/** 选人 / 选部门：纯前端没有组织架构数据，这里只展示一个只读占位。 */
function UserPickerInput({ value, disabled }: InputProps) {
  const count = Array.isArray(value) ? value.length : value ? 1 : 0;
  return (
    <Tooltip title="本地版没有组织架构数据，暂不支持选择">
      <Select size="small" disabled={disabled} style={{ width: '100%' }} value={null} placeholder={count ? `已选 ${count} 项` : '请选择'} />
    </Tooltip>
  );
}

function ArrayInput({ value, onChange, onCommit, disabled }: InputProps) {
  const items = Array.isArray(value) ? (value as string[]) : [];
  return (
    <Select
      size="small"
      disabled={disabled}
      mode="tags"
      tokenSeparators={[',', '，']}
      style={{ width: '100%' }}
      value={items}
      onChange={(next) => onChange(next)}
      onBlur={onCommit}
    />
  );
}

/** 弹窗型属性的入口按钮："已设置 / 未设置"。 */
function ModalInput({ value, descriptor, values, fieldKey, onPatch, disabled }: InputProps) {
  const host = usePropertyModal();
  const attrType = String(descriptor.attrType ?? '');
  const editor = getModalEditor(attrType);
  const isSet = isValueSet(attrType, value, values);

  const open = () => {
    host.open({
      attrType,
      title: relabel(descriptor.label) ?? attrType,
      values,
      fieldKey,
      editor: editor ?? undefined,
      onOk: (patch) => onPatch(patch),
    });
  };

  const text = isSet ? '已设置' : '未设置';
  if (!editor) {
    // 没有编辑器的设置（打印模板、自定义按钮、依赖后端的选人选表）本地版改不了，但导入的配置原样保留、也照常导出
    return (
      <Tooltip title="这个设置本地版不支持修改，导入的已有配置会原样保留">
        <button type="button" className={`prop-launcher ${isSet ? 'prop-launcher--set' : ''}`} disabled>
          {text}
        </button>
      </Tooltip>
    );
  }

  return (
    <button type="button" className={`prop-launcher ${isSet ? 'prop-launcher--set' : ''}`} disabled={disabled} onClick={open}>
      {text}
    </button>
  );
}

/** "是否已设置"：选项类看选项集里有没有选项，其余看值是否非空 */
function isValueSet(attrType: string, value: unknown, values: Record<string, unknown>): boolean {
  if (attrType.endsWith('Option')) {
    return normalizeOptionsSet(values.optionsSet ?? values.options).custom.length > 0;
  }
  if (value == null || value === '') return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === 'object') return Object.keys(value as object).length > 0;
  return true;
}
