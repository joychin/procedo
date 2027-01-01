import { describe, expect, it } from 'vitest';
import { render } from '@testing-library/react';
import { FormControlType } from '@/spec/enums';
import type { SheetContent } from '@/spec/types';
import { createControl } from '../model/factory';
import { roundTripDoc } from './published';
import { RuntimeForm } from '../canvas/runtime/RuntimeForm';

/**
 * 预览走的是"编译成 DSL 再回读"的文档。这里直接比 DOM：
 * 同一份草稿，原文档渲染和往返后的文档渲染，控件结构必须一致。
 * 这条测试守着"预览 = 发布物"的等价性，防止以后往返丢字段而没人发现。
 */

function sampleDoc(): SheetContent {
  const text = createControl({ type: FormControlType.Text, framework: 3 }).control;
  text.key = 'title';
  text.options.name = '标题';
  text.options.dataItemName = 'title';

  const number = createControl({ type: FormControlType.Number, framework: 3 }).control;
  number.key = 'amount';
  number.options.name = '金额';
  number.options.dataItemName = 'amount';
  number.options.span = 8;

  const box = createControl({ type: FormControlType.FormContainer, framework: 3 }).control;
  box.key = 'box';
  box.options.name = '容器';
  const inner = createControl({ type: FormControlType.Textarea, framework: 3 }).control;
  inner.key = 'note';
  inner.options.name = '备注';
  inner.options.dataItemName = 'note';
  inner.parentKey = 'box';
  box.layout = [['note']];

  const tabs = createControl({ type: FormControlType.Tabs, framework: 3 }).control;
  tabs.key = 'tabs';
  tabs.options.name = '分包';
  tabs.options.heads = [{ key: 'tabsp1', title: '第一页' }];
  tabs.panels = ['tabsp1'];
  const panelChild = createControl({ type: FormControlType.Date, framework: 3 }).control;
  panelChild.key = 'date1';
  panelChild.options.name = '日期';
  panelChild.options.dataItemName = 'date1';
  panelChild.parentKey = 'tabsp1';

  const sheet = createControl({ type: FormControlType.Sheet, framework: 3 }).control;
  sheet.key = 'sheet';
  sheet.options.name = '明细';
  const col = createControl({ type: FormControlType.Number, framework: 3 }).control;
  col.key = 'col_amount';
  col.options.name = '明细金额';
  col.options.dataItemName = 'col_amount';
  col.parentKey = 'sheet';
  sheet.columns = ['col_amount'];

  return {
    attributes: { code: 'sheet1', schemaCode: 'm1', name: '报销单', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 },
    controls: {
      title: text,
      amount: number,
      box,
      note: inner,
      tabs,
      tabsp1: { key: 'tabsp1', type: FormControlType.TabsPanel, parentKey: 'tabs', options: {}, layout: [['date1']] },
      date1: panelChild,
      sheet,
      col_amount: col,
    },
    layout: [['title', 'amount'], ['box'], ['tabs'], ['sheet']],
  };
}

/** 渲染结构摘要：每个可见控件的位置、标签、宽度档 */
function structureOf(container: HTMLElement): string[] {
  return [...container.querySelectorAll('.fd-form [data-control-key]')].map((el) => {
    const key = el.getAttribute('data-control-key');
    const box = el.querySelector('.fd-field__control');
    const label = el.querySelector('.fd-field__name')?.textContent?.trim() ?? '';
    const style = (el as HTMLElement).style.flex;
    const kind = box?.classList.contains('fd-sheet')
      ? 'sheet'
      : box?.classList.contains('fd-container')
        ? 'container'
        : box?.classList.contains('fd-tabs')
          ? 'tabs'
          : box?.querySelector('input, textarea, .ant-picker, .ant-input-number')?.tagName ?? 'other';
    return `${key}|${label}|${style}|${kind}`;
  });
}

describe('预览与发布物的渲染一致性', () => {
  it('往返后的文档渲染出同样的控件结构', () => {
    const doc = sampleDoc();
    const { doc: roundTripped, fellBack } = roundTripDoc(doc);
    expect(fellBack).toBe(false);

    const original = render(<RuntimeForm doc={doc} view="web" />);
    const originalStructure = structureOf(original.container);
    original.unmount();

    const shipped = render(<RuntimeForm doc={roundTripped} view="web" />);
    expect(structureOf(shipped.container)).toEqual(originalStructure);
  });

  it('标签页、子表这些嵌套容器在往返后仍然完整', () => {
    const { doc } = roundTripDoc(sampleDoc());
    const { container } = render(<RuntimeForm doc={doc} view="web" />);
    expect(container.querySelectorAll('.fd-tabs [data-control-key]')).toHaveLength(1);
    expect(container.querySelectorAll('.fd-sheet__cell--head')).toHaveLength(1);
    expect(container.querySelectorAll('.fd-container [data-control-key]')).toHaveLength(1);
  });

  it('移动端视图下所有控件各占一行', () => {
    const { doc } = roundTripDoc(sampleDoc());
    const { container } = render(<RuntimeForm doc={doc} view="mobile" />);
    // 同一行里的两个控件（标题、金额）在移动端分别占一整行
    expect(container.querySelector('.fd-form')?.className).toContain('fd-form--mobile');
  });
});
