import { beforeEach, describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec';
import type { FormControl, SheetContent } from '@/spec/types';
import { createControl } from './factory';
import { applyFramework, insertControl, locateControl, moveControl, previewMove, removeControls, rowWidth, setControlSpan, splitSpans } from './layoutOps';
import { useDesigner } from './designerStore';

function makeDoc(layout: string[][] = [], controls: FormControl[] = []): SheetContent {
  const doc: SheetContent = {
    attributes: { code: 's1', schemaCode: 'm1', name: '测试表单', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 },
    controls: {},
    layout: [],
  };
  let next = doc;
  for (const control of controls) next = insertControl(next, control, null);
  if (layout.length) next = { ...next, layout };
  return next;
}

function control(key: string, span: number, type: FormControlType = FormControlType.Text): FormControl {
  return { key, type, options: { name: key, span } };
}

describe('createControl', () => {
  it('按栅格模式给默认宽度，并为需要数据项的控件生成数据项', () => {
    const { control: text, newDataItem } = createControl({ type: FormControlType.Text, framework: 3 });
    expect(text.options.span).toBe(8);
    expect(text.options.placeholder).toBe('请输入');
    expect(text.options.maxLength).toBe(200);
    expect(newDataItem).toMatchObject({ code: text.key, propertyType: 0 });
  });

  it('整行型控件占满 24 栏，自由布局下默认也占满', () => {
    expect(createControl({ type: FormControlType.Textarea, framework: 3 }).control.options.span).toBe(24);
    expect(createControl({ type: FormControlType.Text, framework: 5 }).control.options.span).toBe(24);
  });

  it('绑定数据项时 key 就是数据项编码', () => {
    const { control: bound } = createControl({
      type: FormControlType.Number,
      framework: 4,
      dataItem: { code: 'amount', schemaCode: 'm1', name: '金额', propertyType: 2, isSystem: false },
    });
    expect(bound.key).toBe('amount');
    expect(bound.options.dataItemName).toBe('amount');
    expect(bound.options.name).toBe('金额');
    expect(bound.options.span).toBe(6);
  });

  it('业务模型里给数据项配的默认规则会带进新控件', () => {
    const { control } = createControl({
      type: FormControlType.Number,
      framework: 3,
      dataItem: {
        code: 'amount',
        schemaCode: 'm1',
        name: '金额',
        propertyType: 2,
        isSystem: false,
        defaultValue: 0,
        requiredFormula: '[amount] 不为空',
        verifyFormula: '[amount] 大于 0',
        displayFormula: '',
      },
    });
    expect(control.options.defaultValue).toBe(0);
    expect(control.options.requiredFormula).toBe('[amount] 不为空');
    expect(control.options.verifyFormula).toBe('[amount] 大于 0');
    // 数据项上没配的不会被改
    expect(control.options.displayFormula).toBe('');
  });
});

describe('layoutOps', () => {
  it('一行放不下时另起一行', () => {
    const doc = makeDoc([], [control('a', 8), control('b', 8), control('c', 8), control('d', 8)]);
    expect(doc.layout).toEqual([['a', 'b', 'c'], ['d']]);
  });

  it('整行型控件独占一行', () => {
    const doc = makeDoc([], [control('a', 8), control('big', 24, FormControlType.Textarea), control('b', 8)]);
    expect(doc.layout).toEqual([['a'], ['big'], ['b']]);
  });

  it('splitSpans：平分 24 栏，余数从左往右补', () => {
    expect(splitSpans(1)).toEqual([24]);
    expect(splitSpans(2)).toEqual([12, 12]);
    expect(splitSpans(3)).toEqual([8, 8, 8]);
    expect(splitSpans(5)).toEqual([5, 5, 5, 5, 4]);
  });

  it('指定落点插入；目标行已满时和这一行平均分栏', () => {
    const doc = makeDoc([['a', 'b', 'c']], [control('a', 8), control('b', 8), control('c', 8)]);
    const shared = insertControl(doc, control('x', 8), { rowIndex: 0, index: 1 });
    expect(shared.layout).toEqual([['a', 'x', 'b', 'c']]);
    expect(['a', 'x', 'b', 'c'].map((key) => shared.controls[key]!.options.span)).toEqual([6, 6, 6, 6]);

    const roomy = makeDoc([['a', 'b']], [control('a', 8), control('b', 8)]);
    expect(insertControl(roomy, control('x', 8), { rowIndex: 0, index: 1 }).layout).toEqual([['a', 'x', 'b']]);
  });

  it('整行型控件不分栏：指到已满的行就另起一行', () => {
    const doc = makeDoc([['a', 'big']], [control('a', 8), control('big', 16, FormControlType.Textarea)]);
    const next = insertControl(doc, control('x', 8), { rowIndex: 0, index: 1 });
    expect(next.layout).toEqual([['a', 'big'], ['x']]);
    expect(next.controls.a!.options.span).toBe(8);
    // 显式要求另起一行（拖到行的底部边缘带）时也一样
    expect(insertControl(doc, control('x', 8), { rowIndex: 0, index: 1, newRow: true }).layout).toEqual([['a', 'big'], ['x']]);
  });

  it('显式另起一行：插在指定的那一行后面', () => {
    const doc = makeDoc([['a', 'b'], ['c']], [control('a', 8), control('b', 8), control('c', 8)]);
    expect(insertControl(doc, control('x', 8), { rowIndex: 0, index: 0, newRow: true }).layout).toEqual([['a', 'b'], ['x'], ['c']]);
  });

  it('手机端一行一个：放不下就另起一行，不分栏', () => {
    const doc = makeDoc([['a', 'b']], [control('a', 8), control('b', 8)]);
    const next = insertControl(doc, control('x', 8), { rowIndex: 0, index: 1 }, 'mobile');
    expect(next.layout).toEqual([['a', 'b'], ['x']]);
    expect(next.controls.a!.options.span).toBe(8);
  });

  it('移动控件：源行被清空时，目标行号自动校正', () => {
    // a 独占第一行，往第二行拖：a 走后第一行消失，原来的第二行变成第一行
    const doc = makeDoc([['a'], ['b', 'c']], [control('a', 8), control('b', 8), control('c', 8)]);
    const next = moveControl(doc, 'a', { rowIndex: 1, index: 0 });
    expect(next.layout).toEqual([['a', 'b', 'c']]);
    expect(locateControl(next, 'a')).toEqual({ rowIndex: 0, index: 0 });
  });

  it('移动控件：行内换位', () => {
    const doc = makeDoc([['a', 'b', 'c']], [control('a', 8), control('b', 8), control('c', 8)]);
    expect(moveControl(doc, 'c', { rowIndex: 0, index: 0 }).layout).toEqual([['c', 'a', 'b']]);
  });

  it('删除控件同时清掉空行', () => {
    const doc = makeDoc([['a'], ['b', 'c']], [control('a', 24), control('b', 12), control('c', 12)]);
    const next = removeControls(doc, ['a']);
    expect(next.layout).toEqual([['b', 'c']]);
    expect(next.controls.a).toBeUndefined();
  });

  it('调整宽度', () => {
    const doc = makeDoc([['a', 'b', 'c']], [control('a', 8), control('b', 8), control('c', 8)]);
    expect(rowWidth(doc.layout[0]!, doc.controls, 'web')).toBe(24);
    expect(setControlSpan(doc, 'a', 99).controls.a!.options.span).toBe(24);
    expect(setControlSpan(doc, 'a', 0).controls.a!.options.span).toBe(1);
  });
});

describe('layoutOps：切换控件分布', () => {
  const build = (layout: string[][], controls: FormControl[]) => makeDoc(layout, controls);
  const big = (key: string) => control(key, 24, FormControlType.Textarea);

  it('三列切二列：按先后顺序重新排成每行两个', () => {
    const doc = build([['a', 'b', 'c'], ['d', 'e']], [control('a', 8), control('b', 8), control('c', 8), control('d', 8), control('e', 8)]);
    const next = applyFramework(doc, 2);
    expect(next.layout).toEqual([['a', 'b'], ['c', 'd'], ['e']]);
    expect(Object.values(next.controls).map((c) => c.options.span)).toEqual([12, 12, 12, 12, 12]);
    // 任何一行都不超宽
    for (const row of next.layout) expect(rowWidth(row, next.controls, 'web')).toBeLessThanOrEqual(24);
  });

  it('整行型控件独占一行', () => {
    const doc = build([['a', 'big', 'b']], [control('a', 8), big('big'), control('b', 8)]);
    const next = applyFramework(doc, 3);
    expect(next.layout).toEqual([['a'], ['big'], ['b']]);
    expect(next.controls.big!.options.span).toBe(24);
  });

  it('切到自由布局：不重排，保留现在的宽度', () => {
    const doc = build([['a', 'b', 'c']], [control('a', 8), control('b', 8), control('c', 8)]);
    const next = applyFramework(doc, 5);
    expect(next.layout).toEqual(doc.layout);
    expect(next.controls.a!.options.span).toBe(8);
    expect(next.attributes.formFramework).toBe(5);
  });
});

describe('layoutOps：拖动已有控件', () => {
  const keysOf = (doc: SheetContent) => doc.layout.map((row) => row.join(','));
  const build = (layout: string[][], controls: FormControl[]) => makeDoc(layout, controls);

  it('移动只是换位置，控件本身不能丢', () => {
    const doc = build([['a'], ['b']], [control('a', 8), control('b', 8)]);
    const next = moveControl(doc, 'a', { rowIndex: 1, index: 1 });
    expect(next.layout).toEqual([['b', 'a']]);
    expect(Object.keys(next.controls).sort()).toEqual(['a', 'b']);
    expect(next.controls.a!.options).toEqual(doc.controls.a!.options);
  });

  it('目标行放不下时和这一行平均分栏；源行被清空就消失', () => {
    const doc = build([['a'], ['b', 'c', 'd']], [control('a', 8), control('b', 8), control('c', 8), control('d', 8)]);
    const next = moveControl(doc, 'a', { rowIndex: 1, index: 1 });
    expect(next.layout).toEqual([['b', 'a', 'c', 'd']]);
    expect(['b', 'a', 'c', 'd'].map((key) => next.controls[key]!.options.span)).toEqual([6, 6, 6, 6]);
    // 目标行在源行前面：挤进目标行，源行照常消失
    const other = build([['x', 'a'], ['b']], [control('x', 8), control('a', 16), control('b', 8)]);
    const moved = moveControl(other, 'b', { rowIndex: 0, index: 1 });
    expect(moved.layout).toEqual([['x', 'b', 'a']]);
    expect(['x', 'b', 'a'].map((key) => moved.controls[key]!.options.span)).toEqual([8, 8, 8]);
  });

  it('整行型控件挪进已满的行：还是另起一行', () => {
    const doc = build([['a'], ['b', 'big']], [control('a', 8), control('b', 8), control('big', 16, FormControlType.Textarea)]);
    expect(moveControl(doc, 'a', { rowIndex: 1, index: 0 }).layout).toEqual([['b', 'big'], ['a']]);
    // 指到行的底部边缘带：显式另起一行
    expect(moveControl(doc, 'a', { rowIndex: 1, index: 0, newRow: true }).layout).toEqual([['b', 'big'], ['a']]);
    // 反过来：整行型控件挪进能分栏的行，也不挤进去
    const other = build([['a'], ['b', 'c']], [control('a', 24, FormControlType.Textarea), control('b', 8), control('c', 8)]);
    expect(moveControl(other, 'a', { rowIndex: 1, index: 0 }).layout).toEqual([['b', 'c'], ['a']]);
    expect(moveControl(other, 'a', { rowIndex: 1, index: 0 }).controls.b!.options.span).toBe(8);
  });

  it('在已经排满的行里换位不算"放不下"', () => {
    const doc = build([['a', 'b']], [control('a', 8), control('b', 16)]);
    expect(moveControl(doc, 'a', { rowIndex: 0, index: 1 }).layout).toEqual([['b', 'a']]);
  });

  it('预览：落在已有行的某个位置', () => {
    const doc = build([['a'], ['b'], ['c']], [control('a', 8), control('b', 8), control('c', 8)]);
    // 拖到第三行末尾（index 超出也会被夹到行尾）
    expect(previewMove(doc, 'a', { rowIndex: 2, index: 5 })).toEqual({ rowIndex: 2, index: 1, newRow: false });
    expect(keysOf(moveControl(doc, 'a', { rowIndex: 2, index: 5 }))).toEqual(['b', 'c,a']);
  });

  it('预览：放不下的行给分栏提示，行的底部边缘给新行提示', () => {
    const doc = build([['a'], ['b', 'c']], [control('a', 8), control('b', 16), control('c', 8)]);
    // a 拖到排满的第二行 → 平均分栏（源行会消失，显示行号还是第二行）
    expect(previewMove(doc, 'a', { rowIndex: 1, index: 0 })).toEqual({ rowIndex: 1, index: 0, newRow: false, split: true });
    const moved = moveControl(doc, 'a', { rowIndex: 1, index: 0 });
    expect(moved.layout).toEqual([['a', 'b', 'c']]);
    expect(['a', 'b', 'c'].map((key) => moved.controls[key]!.options.span)).toEqual([8, 8, 8]);
    // 指到第二行的底部边缘带 → 在它下面新起一行
    expect(previewMove(doc, 'a', { rowIndex: 1, index: 0, newRow: true })).toEqual({ rowIndex: 1, index: 0, newRow: true });
    expect(moveControl(doc, 'a', { rowIndex: 1, index: 0, newRow: true }).layout).toEqual([['b', 'c'], ['a']]);
    // 指着画布底部的空白区 = 追加到最后一行后面
    expect(previewMove(doc, 'a', { rowIndex: 2, index: 0 })).toEqual({ rowIndex: 1, index: 0, newRow: true });
  });
});

describe('designerStore 的撤销重做', () => {
  beforeEach(() => {
    useDesigner.getState().load('s1', makeDoc([], [control('a', 24)]));
  });

  it('每次改动一步，撤销与还原来回一致', () => {
    const store = useDesigner.getState();
    const original = store.doc;
    store.updateOptions('a', { placeholder: '第一次' });
    store.updateOptions('a', { placeholder: '第二次' });
    expect(useDesigner.getState().past).toHaveLength(2);

    useDesigner.getState().undo();
    expect(useDesigner.getState().doc.controls.a!.options.placeholder).toBe('第一次');
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc).toEqual(original);
    useDesigner.getState().redo();
    expect(useDesigner.getState().doc.controls.a!.options.placeholder).toBe('第一次');
    // 没改动文档的操作不进历史
    expect(useDesigner.getState().past).toHaveLength(1);
  });

  it('同一个输入框里的连续改动合并成一步，结束后另起一步', () => {
    const store = useDesigner.getState();
    store.updateOptions('a', { name: '费' }, 'merge', 'opt:a.name');
    store.updateOptions('a', { name: '费用' }, 'merge', 'opt:a.name');
    store.updateOptions('a', { name: '费用报销' }, 'merge', 'opt:a.name');
    expect(useDesigner.getState().past).toHaveLength(1);
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc.controls.a!.options.name).toBe('a');

    store.updateOptions('a', { name: '新名字' }, 'merge', 'opt:a.name');
    useDesigner.getState().endMerge();
    store.updateOptions('a', { name: '再改' }, 'merge', 'opt:a.name');
    expect(useDesigner.getState().past).toHaveLength(2);
  });

  it('撤销后继续编辑会清空重做栈', () => {
    const store = useDesigner.getState();
    store.updateOptions('a', { tips: 'x' });
    useDesigner.getState().undo();
    store.updateOptions('a', { tips: 'y' });
    expect(useDesigner.getState().future).toHaveLength(0);
  });

  it('没改到文档的 update 不产生历史', () => {
    useDesigner.getState().updateOptions('不存在的key', { name: 'x' });
    expect(useDesigner.getState().past).toHaveLength(0);
    expect(useDesigner.getState().dirty).toBe(false);
  });

  it('通过 store 移动、删除、粘贴，撤销后都能完整还原', () => {
    useDesigner.getState().load('s1', makeDoc([['a'], ['b']], [control('a', 8), control('b', 8)]));
    const original = useDesigner.getState().doc;

    useDesigner.getState().moveControl('a', { rowIndex: 1, index: 1 });
    expect(useDesigner.getState().doc.layout).toEqual([['b', 'a']]);
    expect(useDesigner.getState().doc.controls.a).toBeDefined();
    expect(useDesigner.getState().selection).toEqual(['a']);
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc).toEqual(original);

    useDesigner.getState().selectKey('b');
    useDesigner.getState().copySelected();
    const pasted = useDesigner.getState().paste();
    // a、b 绑定的就是自己的 key，粘贴出来的是新数据项
    expect(pasted).toHaveLength(1);
    const copy = useDesigner.getState().doc.controls[pasted[0]!]!;
    expect(copy.options.dataItemName).toBe(pasted[0]);
    // 粘贴到末尾：最后一行还有位置，就接在后面
    expect(useDesigner.getState().doc.layout).toEqual([['a'], ['b', pasted[0]]]);
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc).toEqual(original);

    useDesigner.getState().selectKey('a');
    useDesigner.getState().removeSelected();
    expect(useDesigner.getState().doc.layout).toEqual([['b']]);
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc).toEqual(original);
  });
});
