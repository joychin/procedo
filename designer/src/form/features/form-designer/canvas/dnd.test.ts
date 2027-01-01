import { describe, expect, it } from 'vitest';
import { DROP_HYSTERESIS, applyIndexHysteresis } from './dnd';

/** 兄弟控件的中线：四个各占一栏的控件，中线在 100/200/300/400 */
const MIDS = [100, 200, 300, 400];

describe('applyIndexHysteresis', () => {
  it('没有记忆（拖动刚开始）时直接用指针算出的落点', () => {
    expect(applyIndexHysteresis(null, 'row::0', 2, MIDS, 305)).toBe(2);
  });

  it('换了一行（id 变了）不留滞回', () => {
    const prev = { id: 'row::1', index: 2 };
    expect(applyIndexHysteresis(prev, 'row::0', 0, MIDS, 195)).toBe(0);
  });

  it('序号没变时原样返回', () => {
    const prev = { id: 'row::0', index: 2 };
    expect(applyIndexHysteresis(prev, 'row::0', 2, MIDS, 210)).toBe(2);
  });

  it('往左缩：越过中线不足滞回带就保持上一次的落点', () => {
    const prev = { id: 'row::0', index: 2 };
    // 指针在边界（items[1] 中线 200）左侧 5px，不足 12px：不切换
    expect(applyIndexHysteresis(prev, 'row::0', 1, MIDS, 200 - 5)).toBe(2);
    // 越过滞回带：接受新落点
    expect(applyIndexHysteresis(prev, 'row::0', 1, MIDS, 200 - DROP_HYSTERESIS)).toBe(1);
    expect(applyIndexHysteresis(prev, 'row::0', 1, MIDS, 180)).toBe(1);
  });

  it('往右扩：同样要越过边界中线一个滞回带', () => {
    const prev = { id: 'row::0', index: 1 };
    // 边界是 items[1]（中线 200），指针在它右侧 5px：不切换
    expect(applyIndexHysteresis(prev, 'row::0', 2, MIDS, 205)).toBe(1);
    expect(applyIndexHysteresis(prev, 'row::0', 2, MIDS, 200 + DROP_HYSTERESIS)).toBe(2);
  });

  it('边界控件不存在时（缩到最左、扩到最右）直接接受新落点', () => {
    const prev = { id: 'row::0', index: 0 };
    expect(applyIndexHysteresis(prev, 'row::0', 4, MIDS, 999)).toBe(4);
    const prevAtEnd = { id: 'row::0', index: 4 };
    expect(applyIndexHysteresis(prevAtEnd, 'row::0', 0, MIDS, 5)).toBe(0);
  });
});
