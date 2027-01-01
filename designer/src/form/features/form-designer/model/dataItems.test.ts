import { describe, expect, it } from 'vitest';
import { DataItemType, FormControlType } from '@/spec';
import type { DataItem, FormControl } from '@/spec/types';
import { pendingDataItems, usedDataItemNames } from './dataItems';
import { defaultControlType } from './factory';

const controls: Record<string, FormControl> = {
  text1: { key: 'text1', type: FormControlType.Text, options: { name: '备注', dataItemName: 'text1' } },
  amount: { key: 'amount', type: FormControlType.Number, options: { name: '金额', dataItemName: 'amount' } },
  group1: { key: 'group1', type: FormControlType.Group, options: { name: '分组' } },
};

const stored: DataItem[] = [{ code: 'amount', schemaCode: 'm1', name: '金额', propertyType: DataItemType.Number, controlType: FormControlType.Number, isSystem: false }];

describe('待保存的数据项', () => {
  it('只列出画布上需要、但工作区里还没有的', () => {
    expect(pendingDataItems(controls, 'm1', stored)).toEqual([
      { code: 'text1', schemaCode: 'm1', name: '备注', propertyType: DataItemType.ShortText, controlType: FormControlType.Text, isSystem: false, pending: true },
    ]);
    // 其它业务模型里同名的数据项不算数
    const otherSchema: DataItem[] = [{ ...stored[0]!, code: 'text1', schemaCode: 'm2', name: '别人的' }];
    expect(pendingDataItems(controls, 'm1', [...stored, ...otherSchema]).map((item) => item.code)).toEqual(['text1']);
  });

  it('布局类控件不绑定数据项', () => {
    expect(usedDataItemNames({ group1: controls.group1! })).toEqual(new Set());
  });

  it('用掉的数据项编码：一个数据项只能对应一个控件', () => {
    expect(usedDataItemNames(controls)).toEqual(new Set(['text1', 'amount']));
  });
});

describe('数据项类型到控件类型', () => {
  it('常见类型有对应的默认控件，认不出的退回单行文本', () => {
    expect(defaultControlType(DataItemType.LongText)).toBe(FormControlType.Textarea);
    expect(defaultControlType(DataItemType.StaffMulti)).toBe(FormControlType.StaffMultiSelector);
    expect(defaultControlType(DataItemType.DropdownMulti)).toBe(FormControlType.DropdownMulti);
    expect(defaultControlType(DataItemType.Ocr)).toBe(FormControlType.Text);
  });
});
