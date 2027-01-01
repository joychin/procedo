import { Input, Rate, Segmented, Tag } from 'antd';
import type { ControlPlugin } from '../registry';

/**
 * 示例插件包：演示扩展控件的四种典型形态，同时也是插件契约的活文档。
 *
 * 1. `rating-star` —— 最简单的：一个受控组件 + 两个属性
 * 2. `money-input` —— 带校验的：validate 返回错误文案，运行态由核心显示
 * 3. `tag-picker` —— 多值：值是一个数组，选项来自选项集式的属性
 * 4. `section-note` —— 不绑数据项的展示型控件（dataItem: false）
 *
 * 插件只 import 注册表里的类型和 antd / React，不依赖设计器内部实现，
 * 复制出去就是一份独立的插件包。
 */

/** 星级评分 */
const ratingStar: ControlPlugin = {
  id: 'rating-star',
  title: '星级评分',
  icon: 'h-icon-all-star-o',
  version: '1.0.0',
  defaults: { max: 5, allowHalf: false },
  dataItemType: 2, // Number
  properties: [
    {
      title: '评分设置',
      fields: {
        max: { label: '最高分', type: 'number', options: { min: 1, max: 10 } },
        allowHalf: { label: '允许半星', type: 0 },
      },
    },
  ],
  design: ({ options }) => <Rate disabled count={Number(options.max) || 5} allowHalf={options.allowHalf === true} />,
  runtime: ({ options, value, onChange, disabled, status }) => (
    <div data-status={status}>
      <Rate
        count={Number(options.max) || 5}
        allowHalf={options.allowHalf === true}
        disabled={disabled}
        value={typeof value === 'number' ? value : 0}
        onChange={onChange}
      />
    </div>
  ),
  validate: (value, options) => {
    const max = Number(options.max) || 5;
    if (typeof value === 'number' && (value < 0 || value > max)) return `评分必须在 0 到 ${max} 之间`;
    return null;
  },
};

/** 金额输入：带货币前缀与整数校验 */
const moneyInput: ControlPlugin = {
  id: 'money-input',
  title: '金额',
  icon: 'h-icon-all-number',
  version: '1.0.0',
  defaults: { currency: 'CNY', max: 0 },
  dataItemType: 2, // Number
  properties: [
    {
      title: '金额设置',
      fields: {
        currency: {
          label: '币种',
          type: 2,
          options: {
            list: [
              { value: 'CNY', label: '人民币' },
              { value: 'USD', label: '美元' },
              { value: 'EUR', label: '欧元' },
            ],
          },
        },
        max: { label: '上限（0 表示不限）', type: 'number', options: { min: 0 } },
      },
    },
  ],
  design: ({ options }) => <Input disabled prefix={currencySymbol(options.currency)} placeholder="请输入金额" />,
  runtime: ({ options, value, onChange, disabled, status }) => (
    <Input
      prefix={currencySymbol(options.currency)}
      disabled={disabled}
      status={status}
      inputMode="decimal"
      value={value == null ? '' : String(value)}
      placeholder="请输入金额"
      onChange={(event) => {
        const text = event.target.value.trim();
        // 只收数字，避免半路把 "12." 这种中间态交给核心再被格式化掉
        if (text === '' || /^\d*\.?\d{0,2}$/.test(text)) onChange(text === '' ? '' : Number(text));
      }}
      onBlur={(event) => onChange(event.target.value === '' ? '' : Number(event.target.value))}
    />
  ),
  validate: (value, options) => {
    if (value === '' || value == null) return null;
    if (typeof value !== 'number' || Number.isNaN(value)) return '请输入有效的金额';
    const max = Number(options.max);
    if (max > 0 && value > max) return `金额不能超过 ${currencySymbol(options.currency)}${max}`;
    return null;
  },
};

function currencySymbol(currency: unknown): string {
  switch (currency) {
    case 'USD':
      return '$';
    case 'EUR':
      return '€';
    default:
      return '¥';
  }
}

/** 标签选择：值是字符串数组，选项写在属性里（演示多值控件） */
const tagPicker: ControlPlugin = {
  id: 'tag-picker',
  title: '标签选择',
  icon: 'h-icon-all-tag-o',
  version: '1.0.0',
  defaults: { tags: ['紧急', '常规', '低优先级'], multiple: true },
  properties: [
    {
      title: '标签设置',
      fields: {
        tags: { label: '可选标签（逗号分隔）', type: 1, options: { placeholder: '紧急, 常规' } },
        multiple: { label: '可多选', type: 0 },
      },
    },
  ],
  design: ({ options }) => (
    <div className="fd-example-tags">
      {resolveTags(options.tags).map((tag) => (
        <Tag key={tag}>{tag}</Tag>
      ))}
    </div>
  ),
  runtime: ({ options, value, onChange, disabled }) => {
    const tags = resolveTags(options.tags);
    const multiple = options.multiple !== false;
    const current = Array.isArray(value) ? value.map(String) : value == null || value === '' ? [] : [String(value)];
    if (multiple) {
      return (
        <div className="fd-example-tags">
          {tags.map((tag) => {
            const active = current.includes(tag);
            return (
              <Tag.CheckableTag
                key={tag}
                checked={active}
                onChange={(next) => onChange(next ? [...current, tag] : current.filter((item) => item !== tag))}
              >
                {tag}
              </Tag.CheckableTag>
            );
          })}
        </div>
      );
    }
    const selected = current[0];
    if (disabled) return <span>{selected ?? '未选择'}</span>;
    return (
      <Segmented
        size="small"
        value={selected}
        options={tags}
        onChange={(next) => onChange(next)}
      />
    );
  },
};

/** tags 属性是逗号分隔字符串；也容忍用户不小心写成数组 */
function resolveTags(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String).filter(Boolean);
  if (typeof raw === 'string') return raw.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean);
  return [];
}

/** 说明型控件：不产生数据，只是给表单加一段提示 */
const sectionNote: ControlPlugin = {
  id: 'section-note',
  title: '说明块',
  icon: 'h-icon-all-description',
  version: '1.0.0',
  dataItem: false,
  fullRow: true,
  defaults: { text: '这里可以写一段说明，不占用数据项。', tone: 'info' },
  properties: [
    {
      title: '说明内容',
      fields: {
        text: { label: '文本', type: 1, options: { multiLine: true } },
        tone: {
          label: '样式',
          type: 2,
          options: {
            list: [
              { value: 'info', label: '提示' },
              { value: 'warning', label: '警告' },
              { value: 'success', label: '成功' },
            ],
          },
        },
      },
    },
  ],
  design: ({ options }) => (
    <div className={`fd-example-note fd-example-note--${String(options.tone ?? 'info')}`}>{String(options.text ?? '')}</div>
  ),
  runtime: ({ options }) => (
    <div className={`fd-example-note fd-example-note--${String(options.tone ?? 'info')}`}>{String(options.text ?? '')}</div>
  ),
};

/** 示例插件全集 */
export const demoPlugins: ControlPlugin[] = [ratingStar, moneyInput, tagPicker, sectionNote];
