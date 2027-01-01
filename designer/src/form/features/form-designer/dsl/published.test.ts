import { describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec/enums';
import type { Sheet, SheetContent } from '@/spec/types';
import { createControl } from '../model/factory';
import { compileSheet, readPublished, roundTripDoc, stripPublishMeta } from './published';
import { toDsl } from './toDsl';

const attributes = (extra: Partial<SheetContent['attributes']> = {}): SheetContent['attributes'] => ({
  code: 'sheet1',
  schemaCode: 'm1',
  name: '报销单',
  layoutType: 'horizontal',
  borderMode: 'open',
  formFramework: 3,
  ...extra,
});

/** 一份带嵌套的小文档：根布局两行 + 容器 + 子表 */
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
    attributes: attributes({ customCss: '.ant-input { color: red }', customControlCss: { title: '.x { color: blue }' } }),
    controls: { title: text, amount: number, box, note: inner, sheet, col_amount: col },
    layout: [['title', 'amount'], ['box'], ['sheet']],
  };
}

function makeSheet(doc: SheetContent, published: Sheet['published']): Sheet {
  return { code: 'sheet1', schemaCode: 'm1', createdAt: 0, updatedAt: 0, draft: doc, published, history: [] };
}

describe('compileSheet', () => {
  it('编译结果不带 generatedAt，两次编译逐字节相同', () => {
    const doc = sampleDoc();
    const first = compileSheet(doc);
    const second = compileSheet(doc);
    expect(first.text).toBe(second.text);
    expect(first.dsl.generatedAt).toBeUndefined();
  });

  it('和 toDsl 的结构一致（只是序列化固定）', () => {
    const doc = sampleDoc();
    const { dsl } = toDsl(doc, { timestamp: null });
    expect(JSON.parse(compileSheet(doc).text)).toEqual(JSON.parse(JSON.stringify(dsl)));
  });

  it('布局引用缺失时给 warning，不影响编译', () => {
    const doc = sampleDoc();
    doc.layout.push(['ghost']);
    const { warnings, dsl } = compileSheet(doc);
    expect(warnings.some((message) => message.includes('ghost'))).toBe(true);
    expect(dsl.children.map((node) => node.key)).not.toContain('ghost');
  });
});

describe('roundTripDoc', () => {
  it('往返后布局、嵌套、样式都还原', () => {
    const result = roundTripDoc(sampleDoc());
    expect(result.fellBack).toBe(false);
    expect(result.doc.layout).toEqual([['title', 'amount'], ['box'], ['sheet']]);
    expect(result.doc.controls.box?.layout).toEqual([['note']]);
    expect(result.doc.controls.sheet?.columns).toEqual(['col_amount']);
    expect(result.doc.attributes.customCss).toContain('.ant-input');
  });

  it('控件上的规则字段原样保留', () => {
    const doc = sampleDoc();
    doc.controls.title!.options.requiredFormula = '[amount] 大于 100';
    const result = roundTripDoc(doc);
    expect(result.doc.controls.title?.options.requiredFormula).toBe('[amount] 大于 100');
  });

  it('往返后两个渲染用的关键字段（key、span）不变', () => {
    const doc = sampleDoc();
    const result = roundTripDoc(doc);
    expect(result.doc.controls.amount?.options.span).toBe(8);
    expect(Object.keys(result.doc.controls).sort()).toEqual(Object.keys(doc.controls).sort());
  });
});

describe('readPublished', () => {
  it('没有发布过返回 null', () => {
    expect(readPublished(makeSheet(sampleDoc(), null))).toBeNull();
  });

  it('新记录：由 DSL 回读，compiled = true', () => {
    const doc = sampleDoc();
    const { text } = compileSheet(doc);
    const sheet = makeSheet(doc, { ...doc, version: 2, publishedAt: 100, dsl: text });
    const published = readPublished(sheet);
    expect(published?.compiled).toBe(true);
    expect(published?.version).toBe(2);
    expect(published?.doc.controls.title?.options.name).toBe('标题');
    expect(published?.dsl).not.toBeNull();
  });

  it('发布记录里的 DSL 优先于 content：改了 content 也不影响渲染', () => {
    const doc = sampleDoc();
    const { text } = compileSheet(doc);
    // content 被改成只有一个控件的"另一个版本"，DSL 还是原来的
    const other: SheetContent = { attributes: attributes(), controls: {}, layout: [] };
    const published = readPublished(makeSheet(doc, { ...other, version: 1, publishedAt: 1, dsl: text }));
    expect(published?.compiled).toBe(true);
    expect(published?.doc.controls.title).toBeTruthy();
  });

  it('旧记录没有 dsl：按 content 回退，仍能渲染', () => {
    const doc = sampleDoc();
    const sheet = makeSheet(doc, { ...doc, version: 1, publishedAt: 1 });
    const published = readPublished(sheet);
    expect(published?.compiled).toBe(false);
    expect(published?.doc.controls.amount).toBeTruthy();
    // 旧记录也会就地编译一份 DSL 供导出
    expect(published?.dsl?.version).toBe(1);
  });

  it('DSL 不是合法 JSON 时按 content 回退并带诊断', () => {
    const doc = sampleDoc();
    const sheet = makeSheet(doc, { ...doc, version: 1, publishedAt: 1, dsl: '{ 这不是 JSON' });
    const published = readPublished(sheet);
    expect(published?.compiled).toBe(false);
    expect(published?.doc.controls.title).toBeTruthy();
  });

  it('DSL 里有认不出的控件类型：带 error 诊断并回退 content', () => {
    const doc = sampleDoc();
    const broken = JSON.stringify({
      $schema: 'https://procedo.local/schemas/form-dsl/v1.json',
      version: 1,
      form: { name: '坏的' },
      children: [{ key: 'a', type: 'no-such-control', props: {} }],
    });
    const sheet = makeSheet(doc, { ...doc, version: 3, publishedAt: 1, dsl: broken });
    const published = readPublished(sheet);
    expect(published?.compiled).toBe(false);
    expect(published?.diagnostics.some((item) => item.level === 'error')).toBe(true);
    expect(published?.doc.controls.title).toBeTruthy();
  });

  it('版本元信息不会被当成表单属性带进文档', () => {
    const doc = sampleDoc();
    const { text } = compileSheet(doc);
    const published = readPublished(makeSheet(doc, { ...doc, version: 4, publishedAt: 9, remarks: '备注', dsl: text }));
    const attrs = published!.doc.attributes as Record<string, unknown>;
    expect(attrs.version).toBeUndefined();
    expect(attrs.publishedAt).toBeUndefined();
    expect(attrs.remarks).toBeUndefined();
    expect(attrs.dsl).toBeUndefined();
  });
});

describe('stripPublishMeta', () => {
  it('只去掉发布元信息，其余字段原样', () => {
    const doc = sampleDoc();
    const stripped = stripPublishMeta({ ...doc, version: 1, publishedAt: 2, remarks: 'x', dsl: '{}' } as never);
    expect(Object.keys(stripped).sort()).toEqual(['attributes', 'controls', 'layout']);
    expect(stripped.controls.title?.options.name).toBe('标题');
  });
});
