// 规格数据的访问入口：把导出的 JSON 包装成带类型、可查询的结构。
import assetsJson from './form-assets.json';
import templatesJson from './form-control-templates.json';
import paletteJson from './form-palette.json';
import descriptorsJson from './form-property-descriptors.json';
import attrOptionsJson from './form-attr-options.json';
import dataItemTypesJson from './data-item-types.json';
import {
  FormControlType,
  DataItemType,
  type InputMethod,
  IsFullRowFormControlList,
  IsLayoutFormControlList,
  NoKeyAttributeFormControlList,
  NoLabelFormControlList,
  NotDataItemOfFormControlList,
} from './enums';
import type { FormFramework } from './enums';

export * from './enums';
export * from './types';

/** 某个控件的属性描述：标题、输入方式、校验、提示等 */
export interface PropertyConduct {
  label?: string;
  title?: string;
  value?: unknown;
  inputMethod?: InputMethod | string;
  inputComponent?: unknown;
  options?: Record<string, unknown>;
  tip?: unknown;
  attrType?: unknown;
  display?: boolean;
  disabled?: boolean;
  [key: string]: unknown;
}

export interface FormAsset {
  /** 资产键，即原版的 info.type（区分大小写） */
  key: string;
  group: string | null;
  formControllerType: FormControlType;
  dataItemType: DataItemType;
  info: {
    type: string;
    title: string;
    icon: string;
    dataItemType: DataItemType;
    formControllerType: FormControlType;
    group?: string;
    [key: string]: unknown;
  };
  /** 展平 $ref 之后的 schema，properties 即该控件的全部可配置项 */
  schema: {
    $id?: string;
    type?: string;
    properties: Record<string, { type?: string; title?: string; default?: unknown; [key: string]: unknown }>;
    required?: string[];
    [key: string]: unknown;
  };
  /** 属性面板描述：分组 + 每个属性的输入方式 */
  conduct?: {
    groups?: Record<string, { label?: string; keys?: string[]; canExpand?: boolean }>;
    properties?: Record<string, PropertyConduct>;
    [key: string]: unknown;
  };
  /** 设计态 / PC / 移动端组件所在的 chunk 与模块，仅作移植时的参考坐标 */
  loaders: {
    design: { chunks: number[]; module: number | null } | null;
    pc: { chunks: number[]; module: number | null } | null;
    mobile: { chunks: number[]; module: number | null } | null;
  };
}

const assets = assetsJson as unknown as FormAsset[];
const templates = templatesJson as unknown as Record<
  string,
  { name: string; control: { key: string; type: FormControlType; options: Record<string, unknown>; [k: string]: unknown } }
>;
const palette = paletteJson as unknown as Record<string, Record<string, FormAsset['info']>>;

export const formAssets: FormAsset[] = assets;

const byType = new Map<FormControlType, FormAsset>();
for (const asset of assets) byType.set(asset.formControllerType, asset);
const byKey = new Map<string, FormAsset>();
for (const asset of assets) byKey.set(asset.key.toUpperCase(), asset);

export function getAsset(type: FormControlType): FormAsset | undefined {
  return byType.get(type);
}

export function getAssetByKey(key: string): FormAsset | undefined {
  return byKey.get(key.toUpperCase());
}

/** 控件的中文名，优先注册表里的标题 */
export function getControlTitle(type: FormControlType): string {
  return getAsset(type)?.info.title ?? templates[String(type)]?.name ?? String(type);
}

export function getControlDataItemType(type: FormControlType): DataItemType {
  return getAsset(type)?.dataItemType ?? DataItemType.ShortText;
}

/**
 * 设计器控件面板只开放完整实现的基础控件。
 *
 * 原版导出的 form-palette.json 有 46 种控件，其中不少只有占位壳子（地图定位、图片、
 * 手写签名、选人、关联表单、OCR、电子签章、AI、系统字段、网页嵌入……），运行时不做
 * 实际的事情——面板不再提供。原始清单仍留在 form-palette.json（导出资产不手改）；
 * 旧表单里已有的这些控件按原逻辑照常渲染、编辑，不依赖面板清单。
 */
const BASIC_PALETTE_TYPES = new Set<FormControlType>([
  FormControlType.Text,
  FormControlType.Textarea,
  FormControlType.Date,
  FormControlType.Number,
  FormControlType.Radio,
  FormControlType.Checkbox,
  FormControlType.Dropdown,
  FormControlType.DropdownMulti,
  FormControlType.Logic,
  FormControlType.Attachment,
  FormControlType.Url,
  FormControlType.Phone,
  FormControlType.Time,
  FormControlType.Group,
  FormControlType.Sheet,
  FormControlType.Description,
  FormControlType.DivisionLine,
  FormControlType.FormContainer,
  FormControlType.Tabs,
]);

/** 左侧控件面板的分组（只保留 {@link BASIC_PALETTE_TYPES} 里的基础控件） */
export const paletteGroups = Object.entries(palette)
  .map(([group, items]) => ({
    group,
    items: Object.values(items)
      .filter((item) => BASIC_PALETTE_TYPES.has(item.formControllerType))
      .sort((a, b) => Number(a.formControllerType) - Number(b.formControllerType)),
  }))
  .filter((group) => group.items.length > 0);

/** 某类控件的默认选项（深拷贝，调用方可以随意改） */
export function getDefaultOptions(type: FormControlType): Record<string, unknown> | undefined {
  const template = templates[String(type)];
  if (!template) return undefined;
  return JSON.parse(JSON.stringify(template.control.options ?? {}));
}

/** 按模板新建一个控件对象，key 由调用方指定。扩展控件没有内置模板，默认值由插件清单给（见 plugins/registry） */
export function instantiateControl(type: import('./types').ControlTypeId, key: string, extra?: Partial<Record<string, unknown>>): import('./types').FormControl {
  const template = typeof type === 'number' ? templates[String(type)] : undefined;
  const control: import('./types').FormControl = {
    key,
    type,
    options: template ? JSON.parse(JSON.stringify(template.control.options ?? {})) : {},
  };
  // 容器类控件的子结构
  if (template) {
    if (Array.isArray(template.control.columns)) control.columns = [];
    if (Array.isArray(template.control.panels)) {
      control.panels = (template.control.panels as Array<{ key: string }>).map((p) => p.key);
    }
    if ('layout' in template.control) control.layout = [];
  }
  return Object.assign(control, extra);
}

export function isLayoutType(type: FormControlType): boolean {
  return (IsLayoutFormControlList as readonly number[]).includes(type);
}

export function isFullRowType(type: FormControlType): boolean {
  return (IsFullRowFormControlList as readonly number[]).includes(type);
}

export function hasDataItem(type: FormControlType): boolean {
  return !(NotDataItemOfFormControlList as readonly number[]).includes(type);
}

/** 这类控件是否自带 key（不绑定数据项），否则 key 等于数据项编码 */
export function hasOwnKey(type: FormControlType): boolean {
  return (NoKeyAttributeFormControlList as readonly number[]).includes(type);
}

export function hasLabel(type: FormControlType): boolean {
  return !(NoLabelFormControlList as readonly number[]).includes(type);
}

/** 新控件的默认宽度（24 栏制）。整行型控件恒为 24；表单容器和网页嵌入里是 24 栅格，也默认占满。 */
export function defaultSpan(type: FormControlType, framework: FormFramework): number {
  if (isFullRowType(type) || type === FormControlType.FormContainer || type === FormControlType.Iframe) return 24;
  if (framework === 5) return 24;
  return 24 / framework;
}

export const GRID_COLUMNS = 24;

export type { FormFramework };

export interface DataItemTypeMeta {
  name: string;
  value: DataItemType;
  label: string;
  color: string | null;
}

/** 数据项类型的展示信息（中文名、列表标签底色），按编码升序 */
export const dataItemTypes = (dataItemTypesJson as unknown as DataItemTypeMeta[]).sort((a, b) => a.value - b.value);

export function getDataItemTypeMeta(type: DataItemType): DataItemTypeMeta | undefined {
  return dataItemTypes.find((item) => item.value === type);
}

/** 模块 629729 导出的描述符全集 */
export interface PropertyDescriptorMap {
  /** 基础属性：字段名 -> 描述 */
  BaseMap: Record<string, PropertyConduct>;
  /** 按控件类型分的属性：控件类型编码 -> 字段名 -> 描述 */
  Map: Record<string, Record<string, PropertyConduct>>;
}

export const propertyDescriptors = (descriptorsJson as unknown as { '629729': { data: { ZP: PropertyDescriptorMap } } })['629729'].data.ZP;

/** 下拉的一个候选项。label 是 { __i18n } 时表示文案要从原版语言包里取 */
export interface AttrOption {
  value: string | number;
  label: string | { __i18n: string };
}

/** 不写在描述符上、按 attrType 给的下拉候选项（模块 772827）：0 数值格式、1 汇总格式、2 文件大小限制、3 可切换的控件类型 */
export const formAttrOptions = (attrOptionsJson as unknown as { byAttrType: Record<string, { name: string; list: AttrOption[] }> }).byAttrType;

// ---------- 流程设计器部分不随本设计器分发（procedo 流程设计器在 ../../ 外层） ----------

/** 表单本身的属性（表单编码、名称、数据标题、外链、评论、留痕……） */
export const formPropertyDescriptors = (descriptorsJson as unknown as { '629729': { data: { to: Record<string, PropertyConduct> } } })['629729'].data.to;
