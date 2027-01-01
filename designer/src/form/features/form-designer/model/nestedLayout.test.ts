import { beforeEach, describe, expect, it } from 'vitest';
import { FormControlType } from '@/spec';
import type { FormControl, SheetContent } from '@/spec/types';
import { boundDataItemName, pendingDataItems } from './dataItems';
import { useDesigner, type DragSource } from './designerStore';
import { cloneSubtree, createControl } from './factory';
import { accepts, applyFramework, collectSubtree, insertControl, locateControl, moveControl, removeControls } from './layoutOps';

function makeDoc(): SheetContent {
  return { attributes: { code: 's1', schemaCode: 'm1', name: '测试表单', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 }, controls: {}, layout: [] };
}

function control(key: string, span = 8, type: FormControlType = FormControlType.Text, parentKey?: string): FormControl {
  return { key, type, options: { name: key, span }, ...(parentKey ? { parentKey } : {}) };
}

function container(key: string): FormControl {
  return { key, type: FormControlType.FormContainer, options: { name: key, span: 24 }, layout: [] };
}

function sheet(key: string): FormControl {
  return { key, type: FormControlType.Sheet, options: { name: key, span: 24, dataItemName: key }, columns: [] };
}

/** 一个容器里有一行两个控件的文档（两个各占 8 栏，行里还剩 8 栏） */
function docWithBox(): SheetContent {
  let doc = makeDoc();
  doc = insertControl(doc, container('box'), null, 'web', [control('in1', 8, FormControlType.Text, 'box'), control('in2', 8, FormControlType.Text, 'box')]);
  return { ...doc, controls: { ...doc.controls, box: { ...doc.controls.box!, layout: [['in1', 'in2']] } } };
}

describe('容器嵌套', () => {
  it('新建标签页：每一页是一个 TabsPanel 子控件，key 记在页签上', () => {
    const { control: tabs, children } = createControl({ type: FormControlType.Tabs, framework: 3 });
    const heads = tabs.options.heads as Array<{ key: string }>;
    expect(heads).toHaveLength(3);
    expect(children.map((child) => child.key)).toEqual([`${tabs.key}p1`, `${tabs.key}p2`, `${tabs.key}p3`]);
    expect(heads.map((head) => head.key)).toEqual(children.map((child) => child.key));
    expect(children.every((child) => child.type === FormControlType.TabsPanel && child.parentKey === tabs.key && child.layout?.length === 0)).toBe(true);
    expect(tabs.panels).toEqual(children.map((child) => child.key));
    expect(tabs.options.span).toBe(24);
  });

  it('放进容器：进容器的行布局，不进根布局；子控件记下 parentKey', () => {
    let doc = makeDoc();
    doc = insertControl(doc, control('top'), null);
    doc = insertControl(doc, container('box'), null);
    doc = insertControl(doc, control('x', 12), { parentKey: 'box', rowIndex: 0, index: 0 });
    doc = insertControl(doc, control('y', 12), { parentKey: 'box', rowIndex: 0, index: 1 });
    expect(doc.layout).toEqual([['top'], ['box']]);
    expect(doc.controls.box!.layout).toEqual([['x', 'y']]);
    expect(doc.controls.x!.parentKey).toBe('box');
    expect(doc.controls.top!.parentKey).toBeUndefined();
    expect(locateControl(doc, 'y')).toEqual({ parentKey: 'box', rowIndex: 0, index: 1 });
    // 容器里一行放不下：和这一行平均分栏（x、y 各 12 → 三个各 8；落点在 y 前面）
    doc = insertControl(doc, control('z', 24), { parentKey: 'box', rowIndex: 0, index: 1 });
    expect(doc.controls.box!.layout).toEqual([['x', 'z', 'y']]);
    expect(doc.controls.z!.options.span).toBe(8);
    // 整行型控件不分栏，还是另起一行
    doc = insertControl(doc, control('w', 24, FormControlType.Textarea), { parentKey: 'box', rowIndex: 0, index: 1 });
    expect(doc.controls.box!.layout).toEqual([['x', 'z', 'y'], ['w']]);
  });

  it('跟着主控件一起进来的子控件（标签页的每一页）只登记，不占布局位置', () => {
    const { control: tabs, children } = createControl({ type: FormControlType.Tabs, framework: 3 });
    const doc = insertControl(makeDoc(), tabs, null, 'web', children);
    expect(doc.layout).toEqual([[tabs.key]]);
    expect(children.every((child) => doc.controls[child.key])).toBe(true);
    expect(doc.layout.flat().some((key) => children.some((child) => child.key === key))).toBe(false);
  });

  it('根布局和容器之间、不同容器之间都能移动；容器不能放进自己里面', () => {
    let doc = docWithBox();
    doc = insertControl(doc, container('box2'), null);
    doc = insertControl(doc, control('top'), null);
    // 根布局 → 容器
    doc = moveControl(doc, 'top', { parentKey: 'box', rowIndex: 0, index: 1 });
    expect(doc.layout).toEqual([['box'], ['box2']]);
    expect(doc.controls.box!.layout).toEqual([['in1', 'top', 'in2']]);
    // 容器 → 另一个容器
    doc = moveControl(doc, 'top', { parentKey: 'box2', rowIndex: 0, index: 0 });
    expect(doc.controls.box!.layout).toEqual([['in1', 'in2']]);
    expect(doc.controls.box2!.layout).toEqual([['top']]);
    expect(doc.controls.top!.parentKey).toBe('box2');
    // 容器 → 根布局（容器占满一行，所以另起一行）
    doc = moveControl(doc, 'in2', { rowIndex: 0, index: 0 });
    expect(doc.layout).toEqual([['box'], ['in2'], ['box2']]);
    expect(doc.controls.top!.layout).toBeUndefined();
    expect(doc.controls.in2!.parentKey).toBeUndefined();
    // 容器拖进自己里面的某一行：不动
    expect(moveControl(doc, 'box', { parentKey: 'box', rowIndex: 0, index: 0 })).toBe(doc);
    // 容器拖进自己的子孙容器：不动
    doc = moveControl(doc, 'box2', { parentKey: 'box', rowIndex: 0, index: 0 });
    expect(collectSubtree(doc, 'box')).toEqual(['box', 'in1', 'box2', 'top']);
    expect(moveControl(doc, 'box', { parentKey: 'box2', rowIndex: 0, index: 0 })).toBe(doc);
  });

  it('删除容器：连同里面的控件一起删', () => {
    const doc = docWithBox();
    const next = removeControls(doc, ['box']);
    expect(next.layout).toEqual([]);
    expect(next.controls).toEqual({});
  });

  it('表单容器默认占满一行；切换栅格时容器里的行跟着重排', () => {
    let doc = makeDoc();
    doc = insertControl(doc, container('box'), null, 'web', [control('a', 8, FormControlType.Text, 'box'), control('b', 8, FormControlType.Text, 'box'), control('c', 8, FormControlType.Text, 'box')]);
    doc = insertControl(doc, control('r1', 8), null);
    doc = insertControl(doc, control('r2', 8), null);
    doc = { ...doc, controls: { ...doc.controls, box: { ...doc.controls.box!, layout: [['a', 'b', 'c']] } } };
    const next = applyFramework(doc, 2);
    expect(doc.controls.box!.options.span).toBe(24);
    expect(next.layout).toEqual([['box'], ['r1', 'r2']]);
    expect(next.controls.box!.layout).toEqual([['a', 'b'], ['c']]);
    expect(next.controls.c!.options.span).toBe(12);
  });
});

describe('标签页', () => {
  function docWithTabs(): SheetContent {
    const { control: tabs, children } = createControl({ type: FormControlType.Tabs, framework: 3 });
    const first = children[0]!;
    return insertControl(makeDoc(), tabs, null, 'web', [control('inner', 24, FormControlType.Text, first.key), ...children.map((child) => (child.key === first.key ? { ...child, layout: [['inner']] } : child))]);
  }

  it('标签页里不能再放标签页，容器和根布局什么都收', () => {
    expect(accepts({ key: 'p', type: FormControlType.TabsPanel, options: {} }, FormControlType.Tabs)).toBe(false);
    expect(accepts({ key: 'p', type: FormControlType.TabsPanel, options: {} }, FormControlType.FormContainer)).toBe(true);
    expect(accepts(container('c'), FormControlType.Tabs)).toBe(true);
    expect(accepts(undefined, FormControlType.Tabs)).toBe(true);
  });

  it('标签页面板里的控件可以定位、移动、删除', () => {
    const source = docWithTabs();
    const tabsKey = source.layout[0]![0]!;
    const panelKey = (source.controls[tabsKey]!.options.heads as Array<{ key: string }>)[0]!.key;
    expect(source.controls[tabsKey]!.panels).toEqual([panelKey, `${tabsKey}p2`, `${tabsKey}p3`]);
    expect(source.controls[panelKey]!.type).toBe(FormControlType.TabsPanel);
    expect(locateControl(source, 'inner')).toEqual({ parentKey: panelKey, rowIndex: 0, index: 0 });
    const doc = moveControl(source, 'inner', null);
    expect(doc.layout).toEqual([[tabsKey], ['inner']]);
    expect(doc.controls[panelKey]!.layout).toEqual([]);
    expect(doc.controls.inner!.parentKey).toBeUndefined();
  });

  it('删除标签页：连同每一页和里面的控件', () => {
    const doc = docWithTabs();
    const next = removeControls(doc, [doc.layout[0]![0]!]);
    expect(next.controls).toEqual({});
  });

  it('复制标签页：每一页、里面的控件都换新 key，引用一并改好', () => {
    const doc = docWithTabs();
    const tabsKey = doc.layout[0]![0]!;
    const clones = cloneSubtree(doc, tabsKey, 3);
    const copy = clones[0]!;
    // 标签页 + 三页 + 里面的一个控件
    expect(clones).toHaveLength(5);
    const heads = copy.options.heads as Array<{ key: string }>;
    expect(heads.map((head) => head.key)).toEqual([`${copy.key}p1`, `${copy.key}p2`, `${copy.key}p3`]);
    expect(copy.panels).toEqual(heads.map((head) => head.key));
    const byKey = new Map(clones.map((child) => [child.key, child]));
    expect(heads.every((head) => byKey.get(head.key)?.type === FormControlType.TabsPanel && byKey.get(head.key)?.parentKey === copy.key)).toBe(true);
    const inner = clones.find((child) => child.type === FormControlType.Text)!;
    expect(inner.key).not.toBe('inner');
    expect(inner.parentKey).toBe(heads[0]!.key);
    expect(byKey.get(heads[0]!.key)!.layout).toEqual([[inner.key]]);
    // 原来的没被动过
    expect((doc.controls[tabsKey]!.options.heads as Array<{ key: string }>)[0]!.key).toBe(`${tabsKey}p1`);
    expect(doc.controls.inner).toBeDefined();
  });
});

describe('子表', () => {
  it('子表只收普通字段', () => {
    const ok = [FormControlType.Text, FormControlType.Number, FormControlType.Date, FormControlType.Dropdown, FormControlType.StaffSelector];
    const no = [FormControlType.Sheet, FormControlType.Tabs, FormControlType.FormContainer, FormControlType.Iframe, FormControlType.Group, FormControlType.Description, FormControlType.Textarea, FormControlType.ApprovalOpinion, FormControlType.SequenceNo];
    expect(ok.every((type) => accepts(sheet('s'), type))).toBe(true);
    expect(no.some((type) => accepts(sheet('s'), type))).toBe(false);
  });

  it('拖进子表就是加一列，按位置插；列的 parentKey 指向子表', () => {
    let doc = insertControl(makeDoc(), sheet('s'), null);
    doc = insertControl(doc, control('c1', 24), { parentKey: 's', rowIndex: 0, index: 0 });
    doc = insertControl(doc, control('c2', 24), { parentKey: 's', rowIndex: 0, index: 0 });
    doc = insertControl(doc, control('c3', 24), { parentKey: 's', rowIndex: 0, index: 99 });
    expect(doc.controls.s!.columns).toEqual(['c2', 'c1', 'c3']);
    expect(doc.controls.c1!.parentKey).toBe('s');
    expect(locateControl(doc, 'c1')).toEqual({ parentKey: 's', rowIndex: 0, index: 1 });
    // 列可以拖出子表，回到表单里
    doc = moveControl(doc, 'c2', null);
    expect(doc.controls.s!.columns).toEqual(['c1', 'c3']);
    expect(doc.layout.some((row) => row.includes('c2'))).toBe(true);
    expect(doc.controls.c2!.parentKey).toBeUndefined();
  });

  it('列的数据项挂在子表的数据项下面；标签页面板不算绑定数据项', () => {
    let doc = insertControl(makeDoc(), sheet('s'), null);
    doc = insertControl(doc, { key: 'c1', type: FormControlType.Number, options: { name: '数量', dataItemName: 'c1' } }, { parentKey: 's', rowIndex: 0, index: 0 });
    const pending = pendingDataItems(doc.controls, 'm1', []);
    expect(pending.find((item) => item.code === 'c1')).toMatchObject({ parentCode: 's', propertyType: 2 });
    expect(boundDataItemName({ key: 'p', type: FormControlType.TabsPanel, options: { dataItemName: 'x' } })).toBeNull();
  });

  it('删除子表：连同所有列', () => {
    let doc = insertControl(makeDoc(), sheet('s'), null);
    doc = insertControl(doc, control('c1', 24), { parentKey: 's', rowIndex: 0, index: 0 });
    expect(removeControls(doc, ['s']).controls).toEqual({});
  });
});

describe('拖放过程中的落点校验', () => {
  beforeEach(() => {
    useDesigner.getState().load('s1', makeDoc());
  });

  /** 往画布上放一个容器，里面一个控件 */
  function loadDoc(doc: SheetContent) {
    useDesigner.getState().load('s1', doc);
  }

  it('接不住的类型：没有落点也没有提示', () => {
    loadDoc(insertControl(makeDoc(), sheet('s'), null));
    const store = useDesigner.getState();
    store.setDrag({ kind: 'palette', type: FormControlType.Tabs });
    useDesigner.getState().setDropTarget({ parentKey: 's', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropTarget).toBeNull();
    expect(useDesigner.getState().dropHint).toBeNull();
    useDesigner.getState().setDropTarget(null);
    useDesigner.getState().setDrag({ kind: 'palette', type: FormControlType.Text });
    useDesigner.getState().setDropTarget({ parentKey: 's', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropTarget).toEqual({ parentKey: 's', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropHint).toMatchObject({ parentKey: 's', beforeKey: null, bar: false });
  });

  it('业务模型里的数据项要进子表，必须是这个子表名下的', () => {
    loadDoc(insertControl(makeDoc(), sheet('s'), null));
    const item = { code: 'd1', schemaCode: 'm1', name: '字段', propertyType: 0 as const, isSystem: false };
    const drag: DragSource = { kind: 'dataitem', dataItemCode: 'd1', dataItem: item };
    useDesigner.getState().setDrag(drag);
    useDesigner.getState().setDropTarget({ parentKey: 's', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropTarget).toBeNull();
    useDesigner.getState().setDrag({ kind: 'dataitem', dataItemCode: 'd1', dataItem: { ...item, parentCode: 's' } });
    useDesigner.getState().setDropTarget({ parentKey: 's', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropTarget).not.toBeNull();
  });

  it('容器不能拖进自己里面的行；提示按 (容器, 行号) 分发', () => {
    loadDoc(docWithBox());
    useDesigner.getState().setDrag({ kind: 'canvas', key: 'box' });
    useDesigner.getState().setDropTarget({ parentKey: 'box', rowIndex: 0, index: 0 });
    expect(useDesigner.getState().dropTarget).toBeNull();

    useDesigner.getState().setDrag({ kind: 'palette', type: FormControlType.Text });
    useDesigner.getState().setDropTarget({ parentKey: 'box', rowIndex: 0, index: 1 });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: 'box', rowIndex: 0, beforeKey: 'in2', bar: false, span: 8 });
    // 指到容器底部空白区：新起一行，横条画在容器最后一行下面
    useDesigner.getState().setDropTarget({ parentKey: 'box', rowIndex: 1, index: 0 });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: 'box', rowIndex: 0, beforeKey: null, bar: true });
    // 同一个落点不重复更新
    const before = useDesigner.getState().dropHint;
    useDesigner.getState().setDropTarget({ parentKey: 'box', rowIndex: 1, index: 0 });
    expect(useDesigner.getState().dropHint).toBe(before);
  });

  it('画布上的容器被拖动时，提示的行号是显示行号', () => {
    loadDoc(docWithBox());
    useDesigner.getState().setDrag({ kind: 'canvas', key: 'in1' });
    useDesigner.getState().setDropTarget({ parentKey: 'box', rowIndex: 0, index: 2 });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: 'box', rowIndex: 0, beforeKey: null, bar: false, span: 8 });
    useDesigner.getState().moveControl('in1', { parentKey: 'box', rowIndex: 0, index: 2 });
    expect(useDesigner.getState().doc.controls.box!.layout).toEqual([['in2', 'in1']]);
  });

  it('拖到别的行：放不下分栏；行底边缘带新起一行，横条画在指着的那行下面', () => {
    // 三行各占满：a 拖到 b 那一行 → 平均分栏；a 原来独占一行会消失，提示的行号是显示行号
    const base = makeDoc();
    let doc = insertControl(base, control('a', 24), null, 'web', [control('b', 24), control('c', 24)]);
    doc = { ...doc, layout: [['a'], ['b'], ['c']] };
    const store = useDesigner.getState();
    // getState() 的快照在 set 之后就是旧的了，读状态一律走 getState()
    store.load('s1', doc);

    store.setDrag({ kind: 'canvas', key: 'a' });
    store.setDropTarget({ rowIndex: 1, index: 0 });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: undefined, rowIndex: 1, beforeKey: 'b', bar: false, span: 12 });
    store.moveControl('a', { rowIndex: 1, index: 0 });
    expect(useDesigner.getState().doc.layout).toEqual([['a', 'b'], ['c']]);
    expect(useDesigner.getState().doc.controls.a!.options.span).toBe(12);

    // 重新装载，指到 c 那一行的底部边缘：在它后面新起一行（源行会消失，横条还是画在 c 下面）
    store.load('s1', doc);
    store.setDrag({ kind: 'canvas', key: 'a' });
    store.setDropTarget({ rowIndex: 2, index: 0, newRow: true });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: undefined, rowIndex: 2, beforeKey: null, bar: true });
    store.moveControl('a', { rowIndex: 2, index: 0, newRow: true });
    expect(useDesigner.getState().doc.layout).toEqual([['b'], ['c'], ['a']]);

    // 指到自己那一行的底部：原地不动
    store.load('s1', doc);
    store.setDrag({ kind: 'canvas', key: 'a' });
    store.setDropTarget({ rowIndex: 0, index: 0, newRow: true });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: undefined, rowIndex: 0, beforeKey: null, bar: true });
    store.moveControl('a', { rowIndex: 0, index: 0, newRow: true });
    expect(useDesigner.getState().doc.layout).toEqual([['a'], ['b'], ['c']]);

    // 指到底部空白区：追加到最后，横条画在最后一行下面
    store.setDrag({ kind: 'canvas', key: 'a' });
    store.setDropTarget({ rowIndex: 3, index: 0 });
    expect(useDesigner.getState().dropHint).toEqual({ parentKey: undefined, rowIndex: 2, beforeKey: null, bar: true });
  });
});

describe('复制 / 粘贴 / 再制', () => {
  beforeEach(() => {
    useDesigner.getState().load('s1', docWithBox());
  });

  it('再制容器：里面的控件也各来一份', () => {
    useDesigner.getState().selectKey('box');
    useDesigner.getState().duplicateSelected();
    const { doc, selection } = useDesigner.getState();
    const copyKey = selection[0]!;
    expect(copyKey).not.toBe('box');
    expect(doc.layout).toEqual([['box'], [copyKey]]);
    const copy = doc.controls[copyKey]!;
    expect(copy.layout).toEqual([['in1', 'in2']].map((row) => row.map(() => expect.any(String))));
    const inner = copy.layout![0]!.map((key) => doc.controls[key]!);
    expect(inner.map((item) => item.key)).not.toEqual(['in1', 'in2']);
    expect(inner.every((item) => item.parentKey === copyKey)).toBe(true);
    expect(Object.keys(doc.controls)).toHaveLength(6);
  });

  it('复制粘贴容器：贴回原来的位置类型（根布局末尾），引用都改好', () => {
    useDesigner.getState().selectKey('box');
    useDesigner.getState().copySelected();
    const pasted = useDesigner.getState().paste();
    expect(pasted).toEqual([]);
    const { doc, selection } = useDesigner.getState();
    const copyKey = selection[0]!;
    expect(doc.layout).toEqual([['box'], [copyKey]]);
    const copy = doc.controls[copyKey]!;
    expect(copy.layout![0]!.every((key) => doc.controls[key]?.parentKey === copyKey)).toBe(true);
    // 里面是绑定数据项的控件，粘贴后要给新 key 建数据项
    expect(copy.layout![0]).not.toEqual(['in1', 'in2']);
  });

  it('撤销再制：副本和里面的控件一起消失', () => {
    const before = useDesigner.getState().doc;
    useDesigner.getState().duplicateSelected(); // no selection: nothing
    expect(useDesigner.getState().doc).toBe(before);
    useDesigner.getState().selectKey('box');
    useDesigner.getState().duplicateSelected();
    useDesigner.getState().undo();
    expect(useDesigner.getState().doc).toEqual(before);
    expect(useDesigner.getState().selection).toEqual([]);
  });
});
