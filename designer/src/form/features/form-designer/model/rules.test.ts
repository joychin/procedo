import { describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec/enums';
import type { DataItem, FormControl } from '@/spec/types';
import { computedValues, evaluateFormula, evaluateRule, fieldRulesByControl, initialValueOf, rulesOf } from './rules';

const control = (key: string, type: FormControlType, options: Record<string, unknown> = {}): FormControl => ({ key, type, options });

describe('规则求值（可交互预览用）', () => {
  it('公式：{code} 换成取值；文本框里的数字按数值算', () => {
    expect(evaluateFormula('{a}+{b}', { a: 1, b: 2 })).toEqual({ ok: true, value: 3 });
    expect(evaluateFormula('{a}+{b}', { a: '4', b: '6' })).toEqual({ ok: true, value: 10 });
    expect(evaluateFormula('{a} * 2 > 10', { a: 6 })).toEqual({ ok: true, value: true });
    expect(evaluateFormula('', {})).toEqual({ ok: true, value: '' });
  });

  it('公式里不能出现数据项以外的标识符', () => {
    expect(evaluateFormula('alert(1)', {})).toEqual({ ok: false });
    expect(evaluateFormula('window.x', {})).toEqual({ ok: false });
    expect(evaluateFormula('{a} +', { a: 1 })).toEqual({ ok: false });
  });

  it('条件：比较、为空、包含、且 / 或', () => {
    expect(evaluateRule('[amount] 大于 1000', { amount: 1500 })).toBe(true);
    expect(evaluateRule('[amount] 大于 1000', { amount: 1000 })).toBe(false);
    expect(evaluateRule('[amount] 大于 1000', { amount: '1500' })).toBe(true);
    // 左边没值：为真 -> 真，其余比较 -> 假
    expect(evaluateRule('[amount] 大于 1000', {})).toBe(false);
    expect(evaluateRule('[purpose] 为空', {})).toBe(true);
    expect(evaluateRule('[purpose] 不为空', { purpose: 'x' })).toBe(true);
    expect(evaluateRule('[type] 等于 [差旅] && [amount] 大于 100', { type: '差旅', amount: 200 })).toBe(true);
    expect(evaluateRule('[type] 等于 [差旅] && [amount] 大于 100', { type: '办公', amount: 200 })).toBe(false);
    expect(evaluateRule('[type] 等于 [差旅] || [amount] 大于 1000', { type: '办公', amount: 2000 })).toBe(true);
    expect(evaluateRule('[purpose] 包含 [报销]', { purpose: '报销申请' })).toBe(true);
    expect(evaluateRule('[purpose] 不包含 [报销]', { purpose: '差旅' })).toBe(true);
    // 多选的值：等于 = 其中之一
    expect(evaluateRule('[tags] 等于 [a]', { tags: ['a', 'b'] })).toBe(true);
    expect(evaluateRule('[paid] 等于 true', { paid: true })).toBe(true);
    expect(evaluateRule('[paid] 等于 [true]', { paid: 'true' })).toBe(true);
  });

  it('条件：空串是没配，true / false 是恒真 / 恒假', () => {
    expect(evaluateRule('', {})).toBe(false);
    expect(evaluateRule('true', {})).toBe(true);
    expect(evaluateRule('false', {})).toBe(false);
    expect(evaluateRule(undefined, {})).toBe(false);
  });

  it('条件右值：动态时间、引用别的数据项、表达式', () => {
    expect(evaluateRule('[a] 大于 {"value":"b","valueType":"currentModel"}', { a: 5, b: 3 })).toBe(true);
    expect(evaluateRule('[a] 大于 {"value":"b","valueType":"currentModel"}', { a: 3, b: 5 })).toBe(false);
    expect(evaluateRule('[a] 等于 {"value":"{b} * 2","valueType":"EXPRESSION"}', { a: 6, b: 3 })).toBe(true);
    expect(evaluateRule('[a] 等于 {"value":"{b} * 2","valueType":"EXPRESSION"}', { a: 7, b: 3 })).toBe(false);
    const today = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    const todayText = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;
    expect(evaluateRule('[d] 等于 {"value":"today","valueType":"today"}', { d: todayText })).toBe(true);
    expect(evaluateRule('[d] 大于 {"value":"yesterday","valueType":"yesterday"}', { d: todayText })).toBe(true);
    expect(evaluateRule('[d] 小于 {"value":"today","valueType":"today"}', { d: todayText })).toBe(false);
  });

  it('默认值：none 为空，current 取当前时间', () => {
    expect(initialValueOf(control('a', FormControlType.Text, { defaultValue: 'none' }))).toBeUndefined();
    expect(initialValueOf(control('a', FormControlType.Text, { defaultValue: '' }))).toBeUndefined();
    expect(initialValueOf(control('a', FormControlType.Text, { defaultValue: '张三' }))).toBe('张三');
    expect(initialValueOf(control('a', FormControlType.Logic, { defaultValue: 'true' }))).toBe(true);
    const date = String(initialValueOf(control('a', FormControlType.Date, { defaultValue: 'current' })));
    expect(date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(String(initialValueOf(control('a', FormControlType.Time, { defaultValue: 'current' })))).toMatch(/^\d{2}:\d{2}$/);
  });

  it('计算规则的值、每个控件的显示 / 必填 / 只读', () => {
    const controls: Record<string, FormControl> = {
      a: control('a', FormControlType.Number),
      b: control('b', FormControlType.Number),
      total: control('total', FormControlType.Number, { computeFormula: '{a}+{b}' }),
      double: control('double', FormControlType.Number, { computeFormula: '{total} * 2' }),
      note: control('note', FormControlType.Text, { displayFormula: '[total] 大于等于 10' }),
      req: control('req', FormControlType.Text, { requiredFormula: '[a] 不为空' }),
      ro: control('ro', FormControlType.Text, { readonlyCondition: '[total] 大于等于 10' }),
      flag: control('flag', FormControlType.Text, { readonlyFormula: true }),
      hidden: control('hidden', FormControlType.Text, { visible: false }),
    };
    const values = { a: 4, b: 6 };
    const computed = computedValues(controls, values);
    // 引用了别的计算结果的公式也要拿到值
    expect(computed).toEqual({ total: 10, double: 20 });
    const rules = rulesOf(controls, { ...values, ...computed });
    expect(rules.note!.visible).toBe(true);
    expect(rules.req!.required).toBe(true);
    expect(rules.ro!.readonly).toBe(true);
    expect(rules.flag!.readonly).toBe(true);
    expect(rules.hidden).toEqual({ visible: false, required: false, readonly: false });
    expect(rules.a).toEqual({ visible: true, required: false, readonly: false });

    const less = computedValues(controls, { a: 1, b: 2 });
    const rules2 = rulesOf(controls, { a: 1, b: 2, ...less });
    // 总额不到 10：不显示，也不再只读
    expect(rules2.note!.visible).toBe(false);
    expect(rules2.ro!.readonly).toBe(false);
    expect(rulesOf(controls, { a: '', b: 2 }).req!.required).toBe(false);
  });
});

describe('模型字段级规则（必填/校验）与控件级合并', () => {
  const field = (code: string, extra: Partial<DataItem> = {}): DataItem => ({
    code,
    schemaCode: 'expense',
    name: code,
    propertyType: 0,
    isSystem: false,
    ...extra,
  });

  it('fieldRulesByControl：按绑定字段编码索引（dataItemName 优先，否则控件 key）', () => {
    const controls: Record<string, FormControl> = {
      amount: control('amount', FormControlType.Number),
      other: control('other', FormControlType.Number, { dataItemName: 'cost' }),
    };
    const fields = [
      field('amount', { requiredFormula: 'true', verifyFormula: '[amount] 大于等于 1' }),
      field('cost', { requiredFormula: 'true' }),
    ];
    const out = fieldRulesByControl(controls, fields);
    expect(out.required).toEqual({ amount: 'true', other: 'true' });
    expect(out.verify).toEqual({ amount: '[amount] 大于等于 1' });
  });

  it('rulesOf 合并：字段级必填条件为真时 required=true（控件自己没配也算）', () => {
    const controls: Record<string, FormControl> = { a: control('a', FormControlType.Text) };
    expect(rulesOf(controls, {}, { a: 'true' }).a!.required).toBe(true);
    expect(rulesOf(controls, { b: 1 }, { a: '[b] 大于等于 5' }).a!.required).toBe(false);
    expect(rulesOf(controls, { b: 6 }, { a: '[b] 大于等于 5' }).a!.required).toBe(true);
    // 不传字段规则照旧
    expect(rulesOf(controls, {}).a!.required).toBe(false);
  });
});
