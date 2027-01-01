import { describe, expect, it } from 'vitest';
import { defaultSeqSegments, parseSeqSegments, seqExample } from './SequenceNoEditor';

describe('单据号配置', () => {
  it('读出 JSON 字符串里的段；空的按一段流水号起步', () => {
    expect(parseSeqSegments('')).toEqual(defaultSeqSegments());
    expect(parseSeqSegments('坏了的')).toEqual(defaultSeqSegments());
    expect(parseSeqSegments(JSON.stringify([{ type: 'CONSTANT', value: 'BX' }]))).toEqual([{ type: 'CONSTANT', value: 'BX' }]);
  });

  it('按今天的日期、数据项名、开始值拼示例', () => {
    const segments = parseSeqSegments(
      JSON.stringify([
        { type: 'CONSTANT', value: 'BX' },
        { type: 'DATE', value: 'yyyyMMdd' },
        { type: 'DELIMITER', value: '-' },
        { type: 'SEQNO', value: { startValue: 12, maxLength: '6', leftPad: true, resetDate: 'DAY' } },
      ]),
    );
    expect(seqExample(segments, () => '', new Date(2026, 11, 5))).toBe('BX20261205-000012');
    expect(seqExample([{ type: 'SEQNO', value: { startValue: 3, maxLength: '4', leftPad: false } }], () => '', new Date())).toBe('3');
    expect(seqExample([{ type: 'PROPERTY', value: 'dept' }, { type: 'UID', value: 'a1' }], (code) => (code === 'dept' ? '部门' : ''))).toBe('部门a1');
  });
});
