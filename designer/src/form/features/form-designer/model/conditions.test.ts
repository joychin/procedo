import { describe, expect, it } from 'vitest';
import { DataItemType } from '@/spec/enums';
import { dateRangeOf, formatConditions, operatorsOf, parseConditions, parseDynamic } from './conditions';

describe('条件字符串（与原版格式一致）', () => {
  it('解析原版的条件字符串', () => {
    expect(parseConditions('[amount] 大于 1000 && [expense_type] 等于 [差旅费]')).toEqual({
      match: 'and',
      conditions: [
        { code: 'amount', operator: '大于', value: '1000' },
        { code: 'expense_type', operator: '等于', value: '差旅费' },
      ],
    });
    // 操作符也接受符号写法；为空 / 不为空没有值
    expect(parseConditions('[a] == 1 || [b] 为空')).toEqual({
      match: 'or',
      conditions: [
        { code: 'a', operator: '等于', value: '1' },
        { code: 'b', operator: '为空', value: '' },
      ],
    });
    // 值里可以有空格
    expect(parseConditions('[purpose] 包含 [报销 申请]')).toMatchObject({ conditions: [{ code: 'purpose', operator: '包含', value: '报销 申请' }] });
    // 动态值是花括号里的 JSON
    expect(parseConditions('[occurred_at] 大于 {"value":"today","valueType":"today"}')).toEqual({
      match: 'and',
      conditions: [{ code: 'occurred_at', operator: '大于', value: '{"value":"today","valueType":"today"}' }],
    });
  });

  it('空、true、false 表示没有条件', () => {
    expect(parseConditions('')).toEqual({ match: 'and', conditions: [] });
    expect(parseConditions('true').conditions).toEqual([]);
    expect(parseConditions(undefined).conditions).toEqual([]);
    expect(parseConditions(false).conditions).toEqual([]);
  });

  it('认不出来的片段原样保留，等用户处理', () => {
    const rule = parseConditions('[a] 等于 1 && 随便写的');
    expect(rule.conditions[1]).toEqual({ code: '', operator: '等于', value: '随便写的' });
  });

  it('拼回字符串：没选数据项的行丢掉，文本值加方括号', () => {
    expect(
      formatConditions({
        match: 'and',
        conditions: [
          { code: 'amount', operator: '大于', value: '1000' },
          { code: '', operator: '等于', value: '1' },
          { code: 'purpose', operator: '包含', value: '报销' },
        ],
      }),
    ).toBe('[amount] 大于 1000 && [purpose] 包含 [报销]');
    expect(formatConditions({ match: 'or', conditions: [{ code: 'b', operator: '不为空', value: 'x' }] })).toBe('[b] 不为空');
    expect(formatConditions({ match: 'or', conditions: [{ code: 'paid', operator: '等于', value: 'true' }] })).toBe('[paid] 等于 true');
  });

  it('解析再拼回去，结果不变', () => {
    const original = '[amount] 大于 1000 && [type] 包含 [差旅]';
    expect(formatConditions(parseConditions(original))).toBe(original);
    // 符号写法的操作符会被换成文字写法
    expect(formatConditions(parseConditions('[amount] >= 1000 && [type] != [差旅]'))).toBe('[amount] 大于等于 1000 && [type] 不等于 [差旅]');
  });

  it('操作符按数据项类型给', () => {
    expect(operatorsOf(DataItemType.Number)).toEqual(['为空', '不为空', '等于', '不等于', '大于', '小于', '大于等于', '小于等于']);
    expect(operatorsOf(DataItemType.Logic)).toEqual(['等于']);
    expect(operatorsOf(DataItemType.ShortText)).toEqual(['为空', '不为空', '等于', '不等于', '包含', '不包含']);
    expect(operatorsOf(DataItemType.StaffSingle)).toEqual(['为空', '不为空', '包含', '不包含']);
    expect(operatorsOf(DataItemType.RelevanceForm)).toEqual(['为空', '不为空']);
    // 子表、附件这类没法比较
    expect(operatorsOf(DataItemType.Sheet)).toEqual([]);
    expect(operatorsOf(DataItemType.Attachment)).toEqual([]);
  });

  it('日期取值换算成时间范围', () => {
    const now = new Date(2026, 11, 5, 15, 30);
    const day = (y: number, m: number, d: number) => new Date(y, m, d).getTime();
    expect(dateRangeOf('2026-12-05', now)).toEqual({ start: day(2026, 11, 5), end: day(2026, 11, 6) });
    expect(dateRangeOf('2026/12/05', now)).toEqual({ start: day(2026, 11, 5), end: day(2026, 11, 6) });
    expect(dateRangeOf('{"value":"today","valueType":"today"}', now)).toEqual({ start: day(2026, 11, 5), end: day(2026, 11, 6) });
    expect(dateRangeOf('{"value":"yesterday","valueType":"yesterday"}', now)).toEqual({ start: day(2026, 11, 4), end: day(2026, 11, 5) });
    expect(dateRangeOf('{"value":"thisMonth","valueType":"dynamicRange"}', now)).toEqual({ start: day(2026, 11, 1), end: day(2027, 0, 1) });
    // 2026-12-05 是周六，本周从周一 11-30 算
    expect(dateRangeOf('{"value":"thisWeek","valueType":"dynamicRange"}', now)).toEqual({ start: day(2026, 10, 30), end: day(2026, 11, 7) });
    expect(dateRangeOf('{"value":"lastYear","valueType":"dynamicRange"}', now)).toEqual({ start: day(2025, 0, 1), end: day(2026, 0, 1) });
    expect(dateRangeOf('不是日期', now)).toBeNull();
    expect(parseDynamic('[abc]')).toBeNull();
    expect(parseDynamic('{"value":"x","valueType":"EXPRESSION"}')).toEqual({ value: 'x', valueType: 'EXPRESSION' });
  });
});
