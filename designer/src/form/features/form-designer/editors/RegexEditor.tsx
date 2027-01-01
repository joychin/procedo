import { Alert, Input, Select, Space } from 'antd';
import { useState } from 'react';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';

/** 常用正则预设 */
const PRESETS = [
  { label: '手机号', value: '^1[3-9]\\d{9}$' },
  { label: '邮箱', value: '^[\\w.-]+@[\\w-]+(\\.[\\w-]+)+$' },
  { label: '身份证号', value: '(^\\d{15}$)|(^\\d{17}[0-9Xx]$)' },
  { label: '网址', value: '^https?://' },
  { label: '邮政编码', value: '^\\d{6}$' },
  { label: '整数', value: '^-?\\d+$' },
  { label: '数字', value: '^-?\\d+(\\.\\d+)?$' },
  { label: '中文', value: '^[\\u4e00-\\u9fa5]+$' },
  { label: '字母、数字、下划线', value: '^[A-Za-z0-9_]+$' },
];

/** 正则校验编辑器：写回 regexp（表达式）和 regexpText（不匹配时的提示）。 */
export const RegexEditor: ModalEditorComponent = ({ values, commit }) => {
  const [pattern, setPattern] = useState(() => String(values.regexp ?? ''));
  const [message, setMessage] = useState(() => String(values.regexpText ?? ''));
  const [sample, setSample] = useState('');

  const write = (next: { regexp?: string; regexpText?: string }) => {
    if (next.regexp !== undefined) setPattern(next.regexp);
    if (next.regexpText !== undefined) setMessage(next.regexpText);
    commit(next);
  };

  let regex: RegExp | null = null;
  let regexError = '';
  if (pattern.trim()) {
    try {
      regex = new RegExp(pattern);
    } catch (err) {
      regexError = err instanceof Error ? err.message : '正则表达式有误';
    }
  }

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <div>
        <div className="fd-editor-label">常用规则</div>
        <Select
          size="small"
          style={{ width: '100%' }}
          placeholder="选择一个预设，可再修改"
          value={null}
          options={PRESETS.map((item) => ({ value: item.value, label: `${item.label}  ${item.value}` }))}
          onSelect={(value: string | null) => {
            if (value) write({ regexp: value });
          }}
        />
      </div>
      <div>
        <div className="fd-editor-label">正则表达式</div>
        <Input size="small" value={pattern} placeholder="^[A-Za-z0-9_]+$" onChange={(e) => write({ regexp: e.target.value })} />
        {regexError && <Alert style={{ marginTop: 6 }} type="error" showIcon message={regexError} />}
      </div>
      <div>
        <div className="fd-editor-label">不匹配时的提示</div>
        <Input size="small" value={message} maxLength={200} placeholder="请输入符合要求的 内容" onChange={(e) => write({ regexpText: e.target.value })} />
      </div>
      {regex && (
        <div>
          <div className="fd-editor-label">试一试</div>
          <Input size="small" value={sample} placeholder="输入一段文本测试是否匹配" onChange={(e) => setSample(e.target.value)} />
          {sample && (
            <Alert
              style={{ marginTop: 6 }}
              type={regex.test(sample) ? 'success' : 'warning'}
              showIcon
              message={regex.test(sample) ? '匹配' : '不匹配'}
            />
          )}
        </div>
      )}
    </Space>
  );
};
