import { describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec/enums';
import type { FormControl, SheetContent } from '@/spec/types';
import { createControl } from '../model/factory';
import { registerControlPlugin, unregisterAllControlPlugins } from '../plugins/registry';
import { fromDsl, reviewImportedDoc } from './fromDsl';
import { hasMigrationGap, migrateDsl } from './migrate';
import { toDsl } from './toDsl';
import { controlTypeCode, controlTypeFromCode } from './typeNames';

const attributes = (extra: Partial<SheetContent['attributes']> = {}): SheetContent['attributes'] => ({
  code: 'sheet1',
  schemaCode: 'm1',
  name: '报销单',
  layoutType: 'horizontal',
  borderMode: 'open',
  formFramework: 3,
  ...extra,
});

/** 建一份含嵌套结构的小文档 */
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

  const container = createControl({ type: FormControlType.FormContainer, framework: 3 }).control;
  container.key = 'box';
  container.options.name = '容器';
  const inner = createControl({ type: FormControlType.Textarea, framework: 3 }).control;
  inner.key = 'note';
  inner.options.name = '备注';
  inner.options.dataItemName = 'note';
  inner.parentKey = 'box';
  container.layout = [['note']];

  const tabs = createControl({ type: FormControlType.Tabs, framework: 3 }).control;
  tabs.key = 'tabs';
  tabs.options.name = '分包';
  const { syncTabPanels } = { syncTabPanels: (t: FormControl) => t.panels ?? [] } as never;
  void syncTabPanels;
  tabs.options.heads = [
    { key: 'tabsp1', title: '第一页' },
    { key: 'tabsp2', title: '第二页' },
  ];
  tabs.panels = ['tabsp1', 'tabsp2'];
  const panel2Child = createControl({ type: FormControlType.Date, framework: 3 }).control;
  panel2Child.key = 'date1';
  panel2Child.options.name = '日期';
  panel2Child.options.dataItemName = 'date1';
  panel2Child.parentKey = 'tabsp2';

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
    attributes: attributes({ customCss: '.ant-input { color: red }', customControlCss: { title: '.fd-field__label { color: blue }' } }),
    controls: {
      title: text,
      amount: number,
      box: container,
      note: inner,
      tabs,
      tabsp1: { key: 'tabsp1', type: FormControlType.TabsPanel, parentKey: 'tabs', options: {}, layout: [] },
      tabsp2: { key: 'tabsp2', type: FormControlType.TabsPanel, parentKey: 'tabs', options: {}, layout: [['date1']] },
      date1: panel2Child,
      sheet,
      col_amount: col,
    },
    layout: [
      ['title', 'amount'],
      ['box'],
      ['tabs'],
      ['sheet'],
    ],
  };
}

describe('typeNames', () => {
  it('内置控件用原版资产里的类型名', () => {
    expect(controlTypeCode(FormControlType.Text)).toBe('single-line');
    expect(controlTypeCode(FormControlType.Dropdown)).toBe('drop-down');
    expect(controlTypeCode(FormControlType.FormContainer)).toBe('form-container');
    // 资产里没有的类型退回枚举名转 kebab
    expect(controlTypeCode(FormControlType.TabsPanel)).toBe('tabs-panel');
    expect(controlTypeCode(FormControlType.AIFill)).toBe('ai-fill');
  });

  it('扩展控件原样', () => {
    expect(controlTypeCode('plugin:rating-star')).toBe('plugin:rating-star');
  });

  it('类型名能还原，并接受别名', () => {
    expect(controlTypeFromCode('single-line')).toBe(FormControlType.Text);
    // 枚举名转 kebab 的写法也认（Text → text）
    expect(controlTypeFromCode('text')).toBe(FormControlType.Text);
    expect(controlTypeFromCode('form-container')).toBe(FormControlType.FormContainer);
    expect(controlTypeFromCode('tabs-panel')).toBe(FormControlType.TabsPanel);
    expect(controlTypeFromCode('drop-down')).toBe(FormControlType.Dropdown);
    expect(controlTypeFromCode('plugin:rating-star')).toBe('plugin:rating-star');
  });

  it('也认枚举名和数字', () => {
    expect(controlTypeFromCode('Text')).toBe(FormControlType.Text);
    expect(controlTypeFromCode('TabsPanel')).toBe(FormControlType.TabsPanel);
    expect(controlTypeFromCode('1')).toBe(FormControlType.Text);
    expect(controlTypeFromCode(1)).toBe(FormControlType.Text);
  });

  it('认不出的返回 null', () => {
    expect(controlTypeFromCode('not-a-control')).toBeNull();
    expect(controlTypeFromCode(99999)).toBeNull();
    expect(controlTypeFromCode(null)).toBeNull();
  });

  it('每个内置类型都有唯一的名字，且都能还原', () => {
    const codes = new Set<string>();
    for (const [name, value] of Object.entries(FormControlType)) {
      const code = controlTypeCode(value);
      expect(codes.has(code), `${name} 的 ${code} 重复`).toBe(false);
      codes.add(code);
      expect(controlTypeFromCode(code)).toBe(value);
    }
  });
});

describe('toDsl', () => {
  it('导出成嵌套树，并带 schema 与版本', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: '2026-01-01T00:00:00.000Z' });
    expect(dsl.$schema).toContain('form-dsl');
    expect(dsl.version).toBe(1);
    expect(dsl.generatedAt).toBe('2026-01-01T00:00:00.000Z');
    expect(dsl.form.name).toBe('报销单');
    expect(dsl.form.framework).toBe(3);
  });

  it('行号写进节点，同一行的控件 row 相同', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: null });
    const title = dsl.children.find((n) => n.key === 'title')!;
    const amount = dsl.children.find((n) => n.key === 'amount')!;
    expect(title.row).toBe(0);
    expect(amount.row).toBe(0);
    expect(dsl.children.find((n) => n.key === 'box')!.row).toBe(1);
  });

  it('容器里的控件进 children', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: null });
    const box = dsl.children.find((n) => n.key === 'box')!;
    expect(box.type).toBe('form-container');
    expect(box.children?.map((c) => c.key)).toEqual(['note']);
  });

  it('标签页用 tabs 表示，每页带自己的 children', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: null });
    const tabs = dsl.children.find((n) => n.key === 'tabs')!;
    expect(tabs.children).toBeUndefined();
    expect(tabs.tabs?.map((t) => t.title)).toEqual(['第一页', '第二页']);
    expect(tabs.tabs?.[0]?.children).toEqual([]);
    expect(tabs.tabs?.[1]?.children?.map((c) => c.key)).toEqual(['date1']);
  });

  it('子表的列进 columns', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: null });
    const sheet = dsl.children.find((n) => n.key === 'sheet')!;
    expect(sheet.columns?.map((c) => c.key)).toEqual(['col_amount']);
  });

  it('样式单独成段', () => {
    const { dsl } = toDsl(sampleDoc(), { timestamp: null });
    expect(dsl.styles?.css).toContain('.ant-input');
    expect(dsl.styles?.controls?.title).toContain('color: blue');
  });

  it('主题写进 form.theme', () => {
    const doc = sampleDoc();
    doc.attributes.theme = { labelWidth: 120, spacingType: 'small' };
    const { dsl } = toDsl(doc, { timestamp: null });
    expect(dsl.form.theme).toEqual({ labelWidth: 120, spacingType: 'small' });
  });

  it('用到的扩展控件记在 plugins 里', () => {
    registerControlPlugin({ id: 'rating-star', title: '星级', version: '1.2.0' });
    const doc = sampleDoc();
    doc.controls['star'] = { key: 'star', type: 'plugin:rating-star', options: { name: '评分' } };
    doc.layout.push(['star']);
    const { dsl } = toDsl(doc, { timestamp: null });
    expect(dsl.plugins).toEqual([{ id: 'rating-star', version: '1.2.0', title: '星级' }]);
    unregisterAllControlPlugins();
  });

  it('布局引用不存在的控件时给诊断，而不是崩', () => {
    const doc = sampleDoc();
    doc.layout.push(['ghost']);
    const { dsl, diagnostics } = toDsl(doc, { timestamp: null });
    expect(diagnostics.some((d) => d.includes('ghost'))).toBe(true);
    expect(dsl.children.map((n) => n.key)).not.toContain('ghost');
  });
});

describe('fromDsl', () => {
  it('往返：导出再导入，布局与控件都还原', () => {
    const source = sampleDoc();
    const { dsl } = toDsl(source, { timestamp: null });
    const result = fromDsl(dsl, { baseAttributes: { schemaCode: 'm1' } });
    expect(result.diagnostics.filter((d) => d.level === 'error')).toEqual([]);
    expect(result.doc.layout).toEqual([
      ['title', 'amount'],
      ['box'],
      ['tabs'],
      ['sheet'],
    ]);
    expect(result.doc.controls.box?.layout).toEqual([['note']]);
    expect(result.doc.controls.sheet?.columns).toEqual(['col_amount']);
    expect(result.doc.controls.tabs?.panels).toHaveLength(2);
    const panel2 = result.doc.controls.tabs!.panels![1]!;
    expect(result.doc.controls[panel2]?.layout).toEqual([['date1']]);
  });

  it('往返：样式与主题保留', () => {
    const source = sampleDoc();
    source.attributes.theme = { labelWidth: 100, fontColor: '#333' };
    const { dsl } = toDsl(source, { timestamp: null });
    const result = fromDsl(dsl, { baseAttributes: { schemaCode: 'm1' } });
    expect(result.doc.attributes.customCss).toBe('.ant-input { color: red }');
    expect(result.doc.attributes.customControlCss).toEqual({ title: '.fd-field__label { color: blue }' });
    expect(result.doc.attributes.theme).toEqual({ labelWidth: 100, fontColor: '#333' });
  });

  it('往返：props 一个字段不丢', () => {
    const source = sampleDoc();
    source.controls.title!.options.maxLength = 20;
    source.controls.title!.options.requiredFormula = '[amount] 大于 100';
    const { dsl } = toDsl(source, { timestamp: null });
    const result = fromDsl(dsl, { baseAttributes: { schemaCode: 'm1' } });
    expect(result.doc.controls.title?.options.maxLength).toBe(20);
    expect(result.doc.controls.title?.options.requiredFormula).toBe('[amount] 大于 100');
  });

  it('往返两次字节相同（不含时间戳）', () => {
    const source = sampleDoc();
    const first = toDsl(source, { timestamp: null }).dsl;
    const rebuilt = fromDsl(first).doc;
    const second = toDsl(rebuilt, { timestamp: null }).dsl;
    expect(JSON.stringify(second)).toBe(JSON.stringify(first));
  });

  it('缺 key 自动生成并给警告', () => {
    const result = fromDsl(
      { $schema: '', version: 1, form: { name: 'x' }, children: [{ type: 'single-line', props: { name: '字段' } }] },
      { makeKey: () => 'generated1' },
    );
    expect(result.diagnostics.some((d) => d.code === 'dsl/generated-key')).toBe(true);
    expect(result.doc.controls.generated1).toBeTruthy();
    expect(result.changed).toBe(true);
  });

  it('key 重复自动改并给警告', () => {
    const result = fromDsl(
      {
        $schema: '',
        version: 1,
        form: { name: 'x' },
        children: [
          { key: 'a', type: 'single-line', props: {} },
          { key: 'a', type: 'single-line', props: {} },
        ],
      },
      { makeKey: () => 'newkey' },
    );
    expect(result.doc.controls.a).toBeTruthy();
    expect(result.doc.controls.newkey).toBeTruthy();
    expect(result.doc.layout).toEqual([['a'], ['newkey']]);
  });

  it('认不出的类型给 error 诊断并跳过该节点', () => {
    const result = fromDsl({ $schema: '', version: 1, form: { name: 'x' }, children: [{ key: 'a', type: 'nope', props: {} }] });
    expect(result.doc.layout).toEqual([]);
    expect(result.diagnostics.some((d) => d.code === 'dsl/unknown-type')).toBe(true);
  });

  it('不是对象直接拒收', () => {
    const result = fromDsl('nope');
    expect(result.diagnostics[0]?.code).toBe('dsl/not-object');
    expect(result.doc.controls).toEqual({});
  });

  it('缺 version 按 v1 处理', () => {
    const result = fromDsl({ form: { name: 'x' }, children: [] });
    expect(result.diagnostics.some((d) => d.level === 'error')).toBe(false);
    expect(result.doc.attributes.name).toBe('x');
  });

  it('未知字段照样带回来', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x', formComment: '备注', customFlag: true },
      children: [],
    });
    expect(result.doc.attributes.formComment).toBe('备注');
    expect(result.doc.attributes.customFlag).toBe(true);
  });

  it('样式指向不存在的控件时丢弃并警告', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x' },
      children: [{ key: 'a', type: 'single-line', props: {} }],
      styles: { controls: { ghost: '.x{color:red}', a: '.y{color:blue}' } },
    });
    expect(result.diagnostics.some((d) => d.code === 'dsl/styles-unknown-control')).toBe(true);
    expect(result.doc.attributes.customControlCss).toEqual({ a: '.y{color:blue}' });
  });

  it('子表列补上 parentKey', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x' },
      children: [
        {
          key: 'sheet',
          type: 'sheet',
          props: {},
          columns: [{ key: 'col1', type: 'number', props: {} }],
        },
      ],
    });
    expect(result.doc.controls.col1?.parentKey).toBe('sheet');
  });

  it('容器里的控件补上 parentKey', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x' },
      children: [{ key: 'box', type: 'form-container', props: {}, children: [{ key: 'inner', type: 'single-line', props: {} }] }],
    });
    expect(result.doc.controls.inner?.parentKey).toBe('box');
    expect(result.doc.controls.box?.layout).toEqual([['inner']]);
  });

  it('没有 row 的节点按顺序各占一行', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x' },
      children: [
        { key: 'a', type: 'single-line', props: {} },
        { key: 'b', type: 'number', props: {} },
      ],
    });
    expect(result.doc.layout).toEqual([['a'], ['b']]);
  });

  it('标签页的页签标题保留', () => {
    const result = fromDsl({
      $schema: '',
      version: 1,
      form: { name: 'x' },
      children: [{ key: 'tabs', type: 'tabs', props: {}, tabs: [{ title: '费用', children: [] }] }],
    });
    const heads = result.doc.controls.tabs?.options.heads as Array<{ title: string }>;
    expect(heads[0]?.title).toBe('费用');
    expect(result.doc.controls.tabs?.panels).toHaveLength(1);
  });
});

describe('reviewImportedDoc', () => {
  it('宽度超范围夹回来', () => {
    const doc = sampleDoc();
    doc.controls.title!.options.span = 99;
    const diagnostics = reviewImportedDoc(doc);
    expect(doc.controls.title?.options.span).toBe(24);
    expect(diagnostics.some((d) => d.code === 'dsl/span-range')).toBe(true);
  });

  it('布局引用缺失给 error', () => {
    const doc = sampleDoc();
    doc.layout.push(['ghost']);
    expect(reviewImportedDoc(doc).some((d) => d.code === 'dsl/ref-missing')).toBe(true);
  });

  it('同一控件出现在两处给警告', () => {
    const doc = sampleDoc();
    doc.layout.push(['title']);
    expect(reviewImportedDoc(doc).some((d) => d.code === 'dsl/ref-duplicated')).toBe(true);
  });

  it('绑定数据项但没写 dataItemName 时补上', () => {
    const doc = sampleDoc();
    delete doc.controls.title!.options.dataItemName;
    reviewImportedDoc(doc);
    expect(doc.controls.title?.options.dataItemName).toBe('title');
  });

  it('干净的文档没有诊断', () => {
    expect(reviewImportedDoc(sampleDoc())).toEqual([]);
  });
});

describe('migrateDsl', () => {
  it('当前版本不用迁移', () => {
    const result = migrateDsl({ version: 1, form: { name: 'x' }, children: [] });
    expect(result.steps).toBe(0);
    expect(result.diagnostics).toEqual([]);
  });

  it('缺版本按 v1 并警告', () => {
    const result = migrateDsl({ form: { name: 'x' }, children: [] });
    expect(result.diagnostics[0]?.code).toBe('dsl/assume-v1');
    expect(result.dsl.version).toBe(1);
  });

  it('太新的版本给 error', () => {
    const result = migrateDsl({ version: 99, form: { name: 'x' }, children: [] });
    expect(result.diagnostics.some((d) => d.code === 'dsl/too-new')).toBe(true);
  });

  it('v1 到当前版本没有迁移缺口', () => {
    expect(hasMigrationGap(1)).toBe(false);
  });
});
