import { Button, Input, Select, Space } from 'antd';
import type { TextAreaRef } from 'antd/es/input/TextArea';
import { useRef, useState } from 'react';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { useEditorContext } from './context';

/**
 * 条件 / 公式编辑器。
 * 原版是一个带"芯片"的 contenteditable 编辑器；这里用等价的轻量做法：
 * 文本域 + 数据项下拉插入 `{数据项编码}` + 运算符按钮。
 * 公式格式与原版一致：数据项用花括号包起来，常量用双引号，多个条件用 && / || 连接。
 */
export const FormulaEditor: ModalEditorComponent = ({ values, commit, fieldKey }) => {
  const { dataItems } = useEditorContext();
  const field = fieldKey ?? '';
  const [text, setText] = useState(() => (typeof values[field] === 'string' ? (values[field] as string) : ''));
  const textareaRef = useRef<TextAreaRef>(null);

  const write = (next: string) => {
    setText(next);
    commit({ [field]: next });
  };

  const insert = (snippet: string) => {
    const el = textareaRef.current?.resizableTextArea?.textArea;
    if (!el) {
      write(text + snippet);
      return;
    }
    const { selectionStart, selectionEnd } = el;
    const next = text.slice(0, selectionStart) + snippet + text.slice(selectionEnd);
    write(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = selectionStart + snippet.length;
      el.setSelectionRange(pos, pos);
    });
  };

  const testValue = String(values.defaultValue ?? '');
  const result = evaluate(text, testValue);

  return (
    <div className="fd-formula-editor">
      <div className="fd-formula-editor__tools">
        <Select
          size="small"
          style={{ width: 220 }}
          placeholder="插入数据项"
          showSearch
          optionFilterProp="label"
          value={null}
          options={dataItems.map((item) => ({ value: item.code, label: `${item.name} (${item.code})` }))}
          onSelect={(code: string | null) => {
            if (code) insert(`{${code}}`);
          }}
        />
        <Space size={4} wrap>
          {['===', '!==', '>', '<', '>=', '<=', '&&', '||', '(', ')', '"'].map((op) => (
            <Button key={op} size="small" onClick={() => insert(` ${op} `)}>
              {op}
            </Button>
          ))}
        </Space>
      </div>
      <Input.TextArea
        ref={textareaRef}
        rows={6}
        style={{ fontFamily: 'SFMono-Regular, Consolas, monospace' }}
        value={text}
        placeholder={'示例：{amount} > 1000 && {expense_type} === "差旅费"'}
        onChange={(e) => write(e.target.value)}
      />
      <div className="fd-formula-editor__hint">
        {text.trim() ? (
          result.ok ? (
            <span>语法检查通过（以默认值 {testValue || '（空）'} 试算：{result.value ? '成立' : '不成立'}）</span>
          ) : (
            <span className="fd-formula-editor__error">{result.error}</span>
          )
        ) : (
          <span>留空表示不设置条件</span>
        )}
      </div>
    </div>
  );
};

/**
 * 试算：把 {code} 换成默认值后用 Function 求值。
 * 只是给用户一个即时反馈，不是运行时的公式引擎。
 */
function evaluate(formula: string, defaultValue: string): { ok: boolean; value?: unknown; error?: string } {
  if (!/^[\w\s{}().,!&|=<>"'+\-*/%?:[\]]*$/.test(formula)) return { ok: false, error: '包含不支持的字符' };
  const expr = formula.replace(/\{(\w+)\}/g, (_m, code: string) => `__v_${code}`);
  if (/\b(?!(?:true|false|null)\b)[A-Za-z_]/.test(expr.replace(/__v_\w+/g, ''))) {
    return { ok: false, error: '公式里有未知标识符：数据项请用花括号包起来' };
  }
  const names = [...formula.matchAll(/\{(\w+)\}/g)].map((m) => `__v_${m[1]}`);
  try {
    // 只求值用户自己写的公式：字符和标识符已在上面限定死，访问不到任何全局对象
    const fn = new Function(...names, `return (${expr});`) as (...args: unknown[]) => unknown;
    const value = fn(...names.map(() => (defaultValue === '' ? null : defaultValue)));
    return { ok: true, value };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : '公式有误' };
  }
}
