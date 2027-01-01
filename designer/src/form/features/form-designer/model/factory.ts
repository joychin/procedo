import { DataItemType, FormControlType, getControlDataItemType, hasDataItem, hasOwnKey, instantiateControl } from '@/spec';
import type { ControlTypeId, DataItem, FormControl, SheetContent } from '@/spec/types';
import type { FormFramework } from '@/spec/enums';
import { genControlKey } from '@/data/ids';
import { collectSubtree } from './layoutOps';
import { controlDefaultSpan, controlMetaKeyName, controlMetaTitle } from './controlMeta';
import { getControlPlugin, isPluginType } from '../plugins/registry';

/** 新建控件时顺带要建的数据项（schemaCode 由调用方按业务模型补上） */
export type NewDataItem = Omit<DataItem, 'schemaCode'>;

/** 新建控件的入参 */
export interface CreateControlInput {
  type: ControlTypeId;
  framework: FormFramework;
  /** 不传则用控件类型的名称；绑定了数据项则用数据项名称 */
  name?: string;
  /** 绑定的数据项。没有自有 key 的控件，key 就是数据项编码 */
  dataItem?: DataItem;
}

export interface CreateControlResult {
  control: FormControl;
  newDataItem?: NewDataItem;
  /** 跟着主控件一起进来的子控件（标签页的每一页）。调用方要把它们一起放进 controls，但它们不占布局位置 */
  children: FormControl[];
}

/** 标签页的一页在 heads 里的描述；每一页本身也是一个控件（TabsPanel），key 存在 head.key */
export interface TabHead {
  key: string;
  title: string;
  active?: boolean;
  name_i18n?: unknown;
  [key: string]: unknown;
}

/**
 * 控件类型的名字，用作 key 的前缀，例如 text17k2x9abc。
 * 扩展控件用插件 id 的驼峰形式：plugin:rating-star → ratingStar17k2x9。
 */
export function controlTypeName(type: ControlTypeId): string {
  return controlMetaKeyName(type);
}

/**
 * 这类控件的 key 是不是数据项编码。
 * 标签页的每一页（TabsPanel）只是结构，原版的清单里漏了它，这里单独排除。
 */
export function bindsDataItem(type: ControlTypeId): boolean {
  if (isPluginType(type)) return getControlPlugin(type)?.dataItem !== false;
  return type !== FormControlType.TabsPanel && !hasOwnKey(type) && hasDataItem(type);
}

/** 数据项类型对应的默认控件类型。用户在业务模型里手工建的数据项没有 controlType，拖进画布时按类型给它配一个。 */
export function defaultControlType(propertyType: DataItemType): FormControlType {
  const map: Partial<Record<DataItemType, FormControlType>> = {
    [DataItemType.ShortText]: FormControlType.Text,
    [DataItemType.LongText]: FormControlType.Textarea,
    [DataItemType.Number]: FormControlType.Number,
    [DataItemType.Date]: FormControlType.Date,
    [DataItemType.Time]: FormControlType.Time,
    [DataItemType.Logic]: FormControlType.Logic,
    [DataItemType.Radio]: FormControlType.Radio,
    [DataItemType.Checkbox]: FormControlType.Checkbox,
    [DataItemType.Dropdown]: FormControlType.Dropdown,
    [DataItemType.DropdownMulti]: FormControlType.DropdownMulti,
    [DataItemType.StaffSingle]: FormControlType.StaffSelector,
    [DataItemType.StaffMulti]: FormControlType.StaffMultiSelector,
    [DataItemType.DeptSingle]: FormControlType.DepartmentSelector,
    [DataItemType.DeptMulti]: FormControlType.DepartmentMultiSelector,
    [DataItemType.StaffDeptMix]: FormControlType.StaffDeptMixed,
    [DataItemType.Attachment]: FormControlType.Attachment,
    [DataItemType.Address]: FormControlType.Location,
    [DataItemType.RelevanceForm]: FormControlType.RelevanceForm,
    [DataItemType.RelevanceFormEx]: FormControlType.RelevanceFormEx,
    [DataItemType.RelevanceData]: FormControlType.RelevanceData,
    [DataItemType.Url]: FormControlType.Url,
    [DataItemType.Formula]: FormControlType.Formula,
  };
  return map[propertyType] ?? FormControlType.Text;
}

function randomUid(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

function newKey(type: ControlTypeId): string {
  const typeName = controlTypeName(type);
  return genControlKey(typeName[0].toLowerCase() + typeName.slice(1));
}

/**
 * 新建一个控件：默认选项来自原版工厂导出的模板，宽度按栅格规则给默认值。
 * 需要数据项但没传的控件（从左侧控件面板拖入），会生成一个待保存的数据项。
 */
export function createControl(input: CreateControlInput): CreateControlResult {
  const { type, framework, dataItem } = input;
  // 需要数据项的控件，key 就是数据项编码；其余控件（布局类、关联查询等）自己生成 key
  const bound = bindsDataItem(type);
  const key = bound && dataItem ? dataItem.code : newKey(type);
  const name = input.name ?? dataItem?.name ?? controlMetaTitle(type);

  const control = instantiateControl(type, key);
  control.options.name = name;
  control.options.span = controlDefaultSpan(type, framework);
  // 需要数据项的控件，编码就是自己的 key（绑定了现成数据项时 key 也是那个编码）
  if (bound) control.options.dataItemName = key;
  // 业务模型里给数据项配的默认值和默认规则，带进新控件（控件自己填了值的不覆盖）
  if (dataItem) {
    for (const field of ['defaultValue', 'requiredFormula', 'displayFormula', 'readonlyCondition', 'verifyFormula'] as const) {
      const inherited = dataItem[field];
      if (inherited != null && inherited !== '' && inherited !== false && (control.options[field] == null || control.options[field] === '')) {
        control.options[field] = inherited;
      }
    }
  }
  if (type === FormControlType.Tabs) control.panels = [];
  // 单据号默认是一段随机 UID：模板里那一份是死的，每个控件要自己生成
  if (type === FormControlType.SequenceNo) control.options.seqNoSetting = JSON.stringify([{ type: 'UID', value: randomUid() }]);
  // 表单容器里是一行一行的；网页嵌入的链接配置默认外链
  if (type === FormControlType.FormContainer) control.layout = [];
  if (type === FormControlType.Iframe) control.options = { iframeLinkType: 'outer', iframeLinkUrl: '', iframeParams: [], maxRows: 2, ...control.options };

  const children = type === FormControlType.Tabs ? syncTabPanels(control) : [];

  let newDataItem: NewDataItem | undefined;
  if (bound && !dataItem) {
    // 控件需要数据项：编码沿用控件的 key，类型取控件对应的数据项类型
    // （插件控件用插件声明的 dataItemType，默认短文本）
    const propertyType = isPluginType(type) ? (getControlPlugin(type)?.dataItemType ?? DataItemType.ShortText) : getControlDataItemType(type);
    newDataItem = { code: key, name, propertyType, controlType: type, isSystem: false };
  }
  return { control, newDataItem, children };
}

/**
 * 给标签页配出每一页：默认三个页签，页签的 key 以标签页控件的 key 为前缀。
 * 每一页是一个 TabsPanel 控件，key 同时记在页签（head.key）和 panels 上，两处必须一致。
 */
export function syncTabPanels(tabs: FormControl): FormControl[] {
  const heads = Array.isArray(tabs.options.heads) ? (tabs.options.heads as TabHead[]) : [];
  const panels = heads.map((head, index) => {
    const key = `${tabs.key}p${index + 1}`;
    head.key = key;
    return { key, type: FormControlType.TabsPanel, parentKey: tabs.key, options: {}, layout: [] } satisfies FormControl;
  });
  tabs.panels = panels.map((panel) => panel.key);
  return panels;
}

function cloneOne(source: FormControl, framework: FormFramework): FormControl {
  const type = source.type;
  const bound = bindsDataItem(type);
  const copy: FormControl = JSON.parse(JSON.stringify(source));
  copy.key = newKey(type);
  if (bound) copy.options.dataItemName = copy.key;
  copy.options.span = copy.options.span || controlDefaultSpan(type, framework);
  return copy;
}

/** 只复制一个控件本身（不带里面的东西），给它换新 key。给不需要嵌套语义的地方用。 */
export function cloneControlWithNewKey(source: FormControl, framework: FormFramework): FormControl {
  const copy = cloneOne(source, framework);
  delete copy.layout;
  delete copy.panels;
  delete copy.columns;
  delete copy.parentKey;
  return copy;
}

/**
 * 复制一棵控件树：每个控件换新 key，父子关系和布局里的引用一并改好。
 * 返回的第一个是主控件，后面是它的子控件（容器里的、标签页的每一页和里面的、子表列）。
 */
export function cloneSubtree(doc: SheetContent, key: string, framework: FormFramework): FormControl[] {
  const keyMap = new Map<string, string>();
  const clones: FormControl[] = [];
  for (const k of collectSubtree(doc, key)) {
    const source = doc.controls[k];
    if (!source) continue;
    // 父控件（比如标签页）已经替它定好 key 的，就按那个来
    const copy = keyMap.has(k) ? { ...cloneOne(source, framework), key: keyMap.get(k)! } : cloneOne(source, framework);
    keyMap.set(k, copy.key);
    clones.push(copy);
    if (copy.type === FormControlType.Tabs) {
      // 每一页的 key 按惯例跟着标签页走：${标签页的 key}p1、p2……
      const panels = [...(copy.panels ?? []), ...tabHeadKeys(copy)];
      panels.forEach((oldKey, index) => {
        if (!keyMap.has(oldKey)) keyMap.set(oldKey, `${copy.key}p${index + 1}`);
      });
    }
  }
  const remap = (k: string) => keyMap.get(k) ?? k;
  for (const copy of clones) {
    if (copy.parentKey !== undefined) copy.parentKey = remap(copy.parentKey);
    if (copy.layout) copy.layout = copy.layout.map((row) => row.map(remap)).filter((row) => row.length > 0);
    if (copy.panels) copy.panels = copy.panels.map(remap);
    if (copy.columns) copy.columns = copy.columns.map(remap);
    // 页签上记着每一页的 key，也要换成新的
    const heads = copy.options.heads;
    if (Array.isArray(heads)) copy.options.heads = (heads as TabHead[]).map((head) => ({ ...head, key: head.key ? remap(head.key) : head.key }));
  }
  return clones;
}

/** 标签页的每一页的 key（以页签上记的为准） */
function tabHeadKeys(tabs: FormControl): string[] {
  const heads = Array.isArray(tabs.options.heads) ? (tabs.options.heads as TabHead[]) : [];
  return heads.map((head) => head.key).filter((k): k is string => !!k);
}

/**
 * 复制出来的控件起什么名字：原名后面加「（拷贝）」，画布上一眼分清原件和副本；
 * 重名就往后编号（（拷贝2）、（拷贝3）……）。名字上已经带过「（拷贝）」的先剥掉再算。
 */
export function copyControlName(doc: SheetContent, sourceKey: string): string {
  const base = doc.controls[sourceKey]?.options.name;
  const stripped = (typeof base === 'string' && base ? base : '').replace(/（拷贝\d*）$/, '');
  const used = new Set(
    Object.values(doc.controls)
      .map((control) => control.options.name)
      .filter((name): name is string => typeof name === 'string'),
  );
  if (!used.has(`${stripped}（拷贝）`)) return `${stripped}（拷贝）`;
  for (let n = 2; ; n++) {
    const candidate = `${stripped}（拷贝${n}）`;
    if (!used.has(candidate)) return candidate;
  }
}
