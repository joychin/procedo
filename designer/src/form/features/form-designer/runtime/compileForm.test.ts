import { describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec/enums';
import type { DataItem, FormControl, SheetContent } from '@/spec/types';
import { compileForm } from './compileForm';
import { demoPlugins } from '../plugins/demo';
import { registerControlPlugins } from '../plugins/registry';

registerControlPlugins(demoPlugins);

function control(key: string, type: FormControlType, options: Record<string, unknown> = {}): FormControl {
  return { key, type, options: { name: options.name ?? key, ...options } };
}

function doc(controls: FormControl[], layout: string[][]): SheetContent {
  return {
    attributes: {
      code: 'f',
      schemaCode: 'f',
      name: '测试表单',
      layoutType: 'horizontal',
      borderMode: 'open',
      formFramework: 3,
    },
    controls: Object.fromEntries(controls.map((item) => [item.key, item])),
    layout,
  };
}

const row = (...keys: string[]) => keys;

describe('compileForm——标量字段映射（ui-system-design §6.2 / PUIForm 词表）', () => {
  it('文本/数值/多行文本/日期/逻辑 → 对应 schema 与 widget；required 静态 true 进 required 数组', () => {
    const out = compileForm(
      doc(
        [
          control('title', FormControlType.Text, { dataItemName: 'title', name: '标题', span: 24, placeholder: '请输入标题', requiredFormula: 'true' }),
          control('amount', FormControlType.Number, { dataItemName: 'amount', name: '金额', span: 8, defaultValue: '3000' }),
          control('reason', FormControlType.Textarea, { dataItemName: 'reason', name: '事由', span: 24 }),
          control('due', FormControlType.Date, { dataItemName: 'due', name: '到期日', span: 8, defaultValue: 'none' }),
          control('urgent', FormControlType.Logic, { dataItemName: 'urgent', name: '加急', span: 8, defaultValue: 'true' }),
        ],
        [row('title'), row('amount', 'reason', 'due', 'urgent')],
      ),
    );

    expect(out.input.required).toEqual(['title']);
    expect(out.input.properties.title).toMatchObject({ type: 'string', title: '标题' });
    expect(out.input.properties.amount).toMatchObject({ type: 'number', title: '金额', default: 3000 });
    expect(out.input.properties.due).toMatchObject({ type: 'string', format: 'date', title: '到期日' });
    expect(out.input.properties.due.default).toBeUndefined();
    expect(out.input.properties.urgent).toMatchObject({ type: 'boolean', title: '加急', default: true });

    expect(out.form_layout.fields.title).toEqual({ widget: 'input', span: 24, placeholder: '请输入标题' });
    expect(out.form_layout.fields.amount).toEqual({ widget: 'number', span: 8 });
    expect(out.form_layout.fields.reason.widget).toBe('textarea');
    expect(out.form_layout.fields.due.widget).toBe('date');
    expect(out.form_layout.fields.urgent.widget).toBe('switch');
    expect(out.form_layout.labelPosition).toBe('top');
    expect(out.form_layout.version).toBe(1);
    expect(out.form_layout.sections).toEqual([{ key: 'main', title: '', keys: ['title', 'amount', 'reason', 'due', 'urgent'] }]);
    expect(out.diagnostics).toEqual([]);
  });

  it('界面显示名优先 name_i18n；没有显式 dataItemName 时字段名 = 控件 key', () => {
    const out = compileForm(
      doc(
        [
          { key: 'project', type: FormControlType.Text, options: { name_i18n: { zh: '项目名称' }, span: 12 } },
        ],
        [row('project')],
      ),
    );
    expect(out.input.properties.project.title).toBe('项目名称');
    expect(out.form_layout.fields.project.span).toBe(12);
  });

  it('同一份文档编译两次字节相同（无时间戳，可作发布产物）', () => {
    const document = doc(
      [control('title', FormControlType.Text, { span: 24 }), control('n', FormControlType.Number, { span: 8 })],
      [row('title'), row('n')],
    );
    expect(JSON.stringify(compileForm(document))).toBe(JSON.stringify(compileForm(document)));
  });

  it('span 缺省回落 PUIForm defaultSpan：textarea/subtable 24，其余 12；上限 24', () => {
    const out = compileForm(
      doc(
        [
          control('a', FormControlType.Text, { span: '' }),
          control('b', FormControlType.Textarea, { span: 0 }),
          control('c', FormControlType.Text, { span: 99 }),
        ],
        [row('a', 'b', 'c')],
      ),
    );
    expect(out.form_layout.fields.a.span).toBe(12);
    expect(out.form_layout.fields.b.span).toBe(24);
    expect(out.form_layout.fields.c.span).toBe(24);
  });
});

describe('compileForm——枚举（单选/下拉统一落 select）', () => {
  it('optionsSet.custom → enum 取值 + props.options 显示名', () => {
    const out = compileForm(
      doc(
        [
          control('type', FormControlType.Radio, {
            span: 24,
            optionsSet: {
              optionsType: 'custom',
              custom: [
                { code: 'o1', value: '差旅费', name_i18n: { zh: '差旅费' } },
                { code: 'o2', value: '招待费', name_i18n: { zh: '业务招待费' } },
              ],
            },
          }),
          control('level', FormControlType.Dropdown, {
            span: 12,
            optionsSet: {
              optionsType: 'custom',
              custom: [{ code: 'p', value: 'normal', name: '普通' }],
            },
          }),
        ],
        [row('type', 'level')],
      ),
    );
    expect(out.input.properties.type).toMatchObject({ type: 'string', enum: ['差旅费', '招待费'] });
    expect(out.form_layout.fields.type.widget).toBe('select');
    expect(out.form_layout.fields.type.props).toEqual({
      options: [
        { label: '差旅费', value: '差旅费' },
        { label: '业务招待费', value: '招待费' },
      ],
    });
    expect(out.input.properties.level.enum).toEqual(['normal']);
    expect(out.form_layout.fields.level.props).toEqual({ options: [{ label: '普通', value: 'normal' }] });
  });

  it('选项集为空或依赖后端（字典/业务模型）→ 仍生成 select 字段但告警 options-unresolved', () => {
    const out = compileForm(
      doc([control('src', FormControlType.Dropdown, { span: 12, optionsSet: { optionsType: 'dictionary', dictionary: { '1': {} } } })], [row('src')]),
    );
    expect(out.input.properties.src).toEqual({ type: 'string', title: 'src' });
    expect(out.form_layout.fields.src.widget).toBe('select');
    expect(out.diagnostics.map((d) => d.code)).toEqual(['options-unresolved']);
  });
});

describe('compileForm——嵌套布局与分组', () => {
  it('容器/标签页按画布顺序拍平；分组标题切成 sections', () => {
    const controls: FormControl[] = [
      control('g1', FormControlType.Group, { name: '基本信息' }),
      control('g2', FormControlType.Group, { name: '费用信息' }),
      control('box', FormControlType.FormContainer),
      control('panelA', FormControlType.TabsPanel),
      control('tabs', FormControlType.Tabs),
      control('name', FormControlType.Text, { span: 12 }),
      control('inside', FormControlType.Textarea, { span: 24 }),
      control('tabbed', FormControlType.Number, { span: 8 }),
      control('fee', FormControlType.Number, { span: 8 }),
    ];
    // box.layout = [[name, inside]]；tabs.panels = [panelA]；panelA.layout = [[tabbed]]
    controls[2]!.layout = [['name', 'inside']];
    controls[3]!.layout = [['tabbed']];
    controls[3]!.parentKey = 'tabs';
    controls[4]!.panels = ['panelA'];

    const out = compileForm(doc(controls, [row('g1', 'box'), row('g2'), row('tabs', 'fee')]));

    expect(out.form_layout.sections).toEqual([
      { key: 'section_1', title: '基本信息', keys: ['name', 'inside'] },
      { key: 'section_2', title: '费用信息', keys: ['tabbed', 'fee'] },
    ]);
    expect(Object.keys(out.form_layout.fields)).toEqual(['name', 'inside', 'tabbed', 'fee']);
  });
});

describe('compileForm——子表与不支持的控件', () => {
  it('子表 → array<object>，列表按列控件生成属性（numeric 才用 number）', () => {
    const sheet = control('items', FormControlType.Sheet, { name: '明细', span: 24 });
    const qty = control('qty', FormControlType.Number, { name: '数量' });
    qty.parentKey = 'items';
    const item = control('item', FormControlType.Text, { name: '品名' });
    item.parentKey = 'items';
    sheet.columns = ['qty', 'item'];
    const out = compileForm(doc([sheet, qty, item], [row('items')]));

    expect(out.input.properties.items).toMatchObject({
      type: 'array',
      title: '明细',
      items: {
        type: 'object',
        properties: {
          qty: { type: 'number', title: '数量' },
          item: { type: 'string', title: '品名' },
        },
      },
    });
    expect(out.form_layout.fields.items).toEqual({ widget: 'subtable', span: 24 });
    expect(out.input.required).not.toContain('items');
  });

  it('多选/关联表单等没有运行时 widget 的业务控件：跳过并告警；系统控件与展示控件静默跳过', () => {
    const out = compileForm(
      doc(
        [
          control('ok', FormControlType.Text, { span: 24 }),
          control('multi', FormControlType.Checkbox, { name: '多选', span: 12 }),
          control('rel', FormControlType.RelevanceForm, { name: '关联单据', span: 12 }),
          control('seq', FormControlType.SequenceNo, { name: '单据号' }),
          control('divider', FormControlType.DivisionLine, { name: '分割线' }),
          control('title', FormControlType.Title, { name: '标题' }),
        ],
        [row('ok'), row('multi', 'rel'), row('seq', 'divider', 'title')],
      ),
    );
    expect(Object.keys(out.input.properties)).toEqual(['ok']);
    expect(out.diagnostics.map((d) => [d.key, d.code])).toEqual([
      ['multi', 'unsupported-control'],
      ['rel', 'unsupported-control'],
    ]);
  });

  it('扩展控件：金额插件 → amount widget（number）；未登记的扩展控件告警跳过', () => {
    const out = compileForm(
      doc(
        [
          control('cost', 'plugin:money-input' as never, { name: '费用', span: 12, dataItemName: 'cost' }),
          control('stars', 'plugin:rating-star' as never, { name: '满意度', span: 12, dataItemName: 'stars' }),
          control('tags', 'plugin:tag-picker' as never, { name: '标签', span: 12, dataItemName: 'tags' }),
          control('note', 'plugin:section-note' as never, { name: '说明', span: 24 }),
        ],
        [row('cost', 'stars', 'tags'), row('note')],
      ),
    );
    expect(out.input.properties.cost).toMatchObject({ type: 'number', title: '费用' });
    expect(out.form_layout.fields.cost.widget).toBe('amount');
    expect(out.form_layout.fields.stars.widget).toBe('number');
    expect(out.diagnostics.map((d) => [d.key, d.code])).toEqual([['tags', 'unsupported-control']]);
  });
});

describe('compileForm——必填与重复字段', () => {
  it('条件必填不静默猜测：不进 required，产出 conditional-required 告警', () => {
    const out = compileForm(
      doc([control('a', FormControlType.Text, { span: 24, requiredFormula: '[other] == "x"' })], [row('a')]),
    );
    expect(out.input.required).toEqual([]);
    expect(out.diagnostics.map((d) => d.code)).toEqual(['conditional-required']);
  });

  it('两个控件绑同一数据项 → 后者跳过并告警 duplicate-field', () => {
    const out = compileForm(
      doc(
        [
          control('a', FormControlType.Text, { dataItemName: 'same', span: 12 }),
          control('b', FormControlType.Text, { dataItemName: 'same', span: 12 }),
        ],
        [row('a', 'b')],
      ),
    );
    expect(Object.keys(out.input.properties)).toEqual(['same']);
    expect(out.diagnostics.map((d) => [d.key, d.code])).toEqual([['b', 'duplicate-field']]);
  });

  it('空表单 → 空的 input 与空 sections，无诊断', () => {
    const out = compileForm(doc([], []));
    expect(out.input).toEqual({ type: 'object', properties: {}, required: [] });
    expect(out.form_layout.sections).toEqual([{ key: 'main', title: '', keys: [] }]);
    expect(out.diagnostics).toEqual([]);
  });
});

describe('compileForm——模型字段级规则（接通运行时）', () => {
  const field = (code: string, extra: Partial<DataItem> = {}): DataItem => ({
    code,
    schemaCode: 'expense',
    name: code,
    propertyType: 0,
    isSystem: false,
    ...extra,
  });
  const fields: DataItem[] = [
    field('amount', { name: '报销金额', propertyType: 2, requiredFormula: 'true' }),
    field('reason', { name: '报销事由', requiredFormula: '[amount] 大于等于 100', verifyFormula: '[reason] 不为空' }),
    field('note', { name: '备注', defaultValue: '默认说明' }),
  ];

  it('字段级必填为静态 true → 控件没配也进 input.required（模型上配一次，所有表单生效）', () => {
    const out = compileForm(
      doc([control('amount', FormControlType.Number, { span: 12 })], [row('amount')]),
      fields,
    );
    expect(out.input.required).toEqual(['amount']);
    expect(out.diagnostics).toEqual([]);
  });

  it('默认值：控件没配回落字段默认值；控件配了以控件为准', () => {
    const out = compileForm(
      doc(
        [
          control('note', FormControlType.Text, { span: 12 }),
          control('reason', FormControlType.Text, { span: 12, defaultValue: '手填' }),
        ],
        [row('note', 'reason')],
      ),
      fields,
    );
    expect(out.input.properties.note.default).toBe('默认说明');
    expect(out.input.properties.reason.default).toBe('手填');
  });

  it('字段级条件必填 → 不静默猜测：不进 required，产出 conditional-required 告警', () => {
    const out = compileForm(
      doc([control('reason', FormControlType.Text, { span: 24 })], [row('reason')]),
      fields,
    );
    expect(out.input.required).toEqual([]);
    expect(out.diagnostics.map((d) => d.code)).toEqual(['conditional-required']);
  });

  it('不传字段（旧调用）行为不变：字段级必填不生效', () => {
    const out = compileForm(doc([control('amount', FormControlType.Number, { span: 12 })], [row('amount')]));
    expect(out.input.required).toEqual([]);
  });
});
