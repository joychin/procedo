import type { ReactNode } from 'react';
import { relabel } from './terminology';
import type { PropertyConduct } from '@/spec';
import { PropertyTip, renderInput, tipOf } from './Inputs';
import './property.css';

/** 属性值按路径取：key 可以写成 styleInfo.borderWidth */
export function valueAt(values: Record<string, unknown>, key: string): unknown {
  if (!key.includes('.')) return values[key];
  let current: unknown = values;
  for (const part of key.split('.')) {
    if (!current || typeof current !== 'object') return undefined;
    current = (current as Record<string, unknown>)[part];
  }
  return current;
}

/**
 * 属性面板：把"分组 + 属性描述符"渲染成一排排的"label + 输入"。
 * 描述符来自原版导出的数据（label、输入方式、选项、校验），面板本身不含业务逻辑。
 */

export interface PropertyItem {
  key: string;
  descriptor: PropertyConduct;
}

export interface PropertyGroup {
  title?: string;
  items: PropertyItem[];
}

export interface PropertyPanelProps {
  groups: PropertyGroup[];
  values: Record<string, unknown>;
  onChange: (key: string, value: unknown, typing: boolean) => void;
  onPatch: (patch: Record<string, unknown>) => void;
  onCommit?: () => void;
  disabled?: boolean;
  /** 没有任何属性时的提示 */
  empty?: ReactNode;
}

export function PropertyPanel({ groups, values, onChange, onPatch, onCommit, disabled, empty }: PropertyPanelProps) {
  const visible = groups.map((group) => ({
    ...group,
    items: group.items.filter(({ descriptor }) => descriptor.display !== false && descriptor.hidden !== true),
  }));
  const total = visible.reduce((sum, group) => sum + group.items.length, 0);

  if (total === 0 && empty) return <div className="prop-panel__empty">{empty}</div>;

  return (
    <div className="prop-panel">
      {visible.map((group, gi) =>
        group.items.length === 0 ? null : (
          <section key={group.title ?? gi} className="prop-group">
            {group.title && <div className="prop-group__title">{group.title}</div>}
            {group.items.map(({ key, descriptor }) => {
              const options = (descriptor.options ?? {}) as Record<string, unknown>;
              const required = !!(options.regexps as { required?: unknown } | undefined)?.required;
              const label = relabel(descriptor.label ?? descriptor.title) ?? key;
              const tip = tipOf(descriptor);
              // 整行的说明文字这类字段没有标签，标签列也不画
              const hasLabel = descriptor.span !== 'full' || descriptor.label !== undefined || descriptor.title !== undefined || !!tip;
              return (
                <div key={key} className={`prop-field ${descriptor.span === 'full' ? 'prop-field--full' : ''}`} data-field={key}>
                  {hasLabel && (
                    <div className={`prop-field__label ${required ? 'prop-field__label--required' : ''}`} title={label}>
                      <span className="prop-field__label-text">{label}</span>
                      {tip && <PropertyTip content={tip} />}
                    </div>
                  )}
                  <div className="prop-field__control">
                    {renderInput({
                      type: descriptor.type,
                      value: valueAt(values, key),
                      descriptor,
                      values,
                      fieldKey: key,
                      disabled: disabled || options.disabled === true,
                      onChange: (value, typing) => onChange(key, value, typing === true),
                      onPatch,
                      onCommit,
                    })}
                  </div>
                </div>
              );
            })}
          </section>
        ),
      )}
    </div>
  );
}
