import { FormControlType } from '@/spec/enums';
import type { FormControl, SheetContent } from '@/spec/types';
import { isGridContainer, isSheet } from '../model/layoutOps';
import { getControlPlugin, isPluginType } from '../plugins/registry';
import { controlTypeCode } from './typeNames';
import { DSL_SCHEMA, DSL_VERSION, type DslForm, type DslNode, type DslPluginRef, type DslStyles, type DslTab, type DslTheme, type FormDsl } from './types';

/**
 * 内部文档 → DSL。
 *
 * 内部是"扁平 map + 三处引用"，这里按容器递归成树；布局数组里的行号与顺序会被翻译成
 * 节点上的 `row` 字段和 children 的先后顺序，所以"第几个控件在第几行、占多宽"能完整还原。
 *
 * 不认识的控件（没有注册的插件、或者比本版本新的内置类型）照样导出：DSL 是给人看、
 * 给别的系统读的，导出端不应该因为本端渲染不了就把数据吞掉。导入端才做取舍。
 */

export interface ToDslOptions {
  /** 生成时间，只有逐字节比较时才需要关掉（测试里用） */
  timestamp?: string | null;
  /** 表单编码等来自工作区的信息（文档里不一定有） */
  formCode?: string;
  formName?: string;
}

interface RowRef {
  row: number;
  /** 在这一行里的序号，用来排序 */
  column: number;
}

/** 每个控件在它容器里的行号与列序 */
function collectRows(rows: string[][] | undefined, out: Map<string, RowRef>): void {
  if (!rows) return;
  rows.forEach((row, rowIndex) => {
    let column = 0;
    for (const key of row) {
      if (key === '.') continue;
      out.set(key, { row: rowIndex, column: column++ });
    }
  });
}

/** 把一个控件翻译成 DSL 节点（递归） */
function toNode(doc: SheetContent, key: string, rowRefs: Map<string, RowRef>, usedPlugins: Map<string, DslPluginRef>, diagnostics: string[]): DslNode | null {
  const control = doc.controls[key];
  if (!control) {
    diagnostics.push(`布局里引用了不存在的控件：${key}`);
    return null;
  }
  const props = clone(control.options) as Record<string, unknown>;
  const ref = rowRefs.get(key);
  const node: DslNode = {
    key: control.key,
    type: controlTypeCode(control.type),
    props,
    ...(ref ? { row: ref.row } : {}),
  };

  if (isPluginType(control.type)) {
    const plugin = getControlPlugin(control.type);
    if (plugin) usedPlugins.set(plugin.id, { id: plugin.id, version: plugin.version, title: plugin.title });
    else diagnostics.push(`扩展控件没有注册：${control.type}（保留在 DSL 里，导入环境需要有同名插件）`);
  }

  // 标签页：页签与页的内容一一对应，用 tabs 表示
  if (control.type === FormControlType.Tabs) {
    node.tabs = toTabs(doc, control, usedPlugins, diagnostics);
    return node;
  }

  // 表单容器：里面是独立的一组行
  if (isGridContainer(control)) {
    const inner = new Map<string, RowRef>();
    collectRows(control.layout, inner);
    const flat = (control.layout ?? []).flat().filter((k) => k !== '.');
    node.children = flat.map((child) => toNode(doc, child, inner, usedPlugins, diagnostics)).filter((n): n is DslNode => n !== null);
    return node;
  }

  if (isSheet(control)) {
    node.columns = (control.columns ?? []).map((child) => toNode(doc, child, EMPTY_ROWS, usedPlugins, diagnostics)).filter((n): n is DslNode => n !== null);
    return node;
  }

  return node;
}

const EMPTY_ROWS = new Map<string, RowRef>();

function toTabs(doc: SheetContent, tabs: FormControl, usedPlugins: Map<string, DslPluginRef>, diagnostics: string[]): DslTab[] {
  const heads = Array.isArray(tabs.options.heads) ? (tabs.options.heads as Array<Record<string, unknown>>) : [];
  const panels = tabs.panels ?? [];
  return heads.map((head, index) => {
    const panelKey = typeof head.key === 'string' ? head.key : panels[index];
    const panel = panelKey ? doc.controls[panelKey] : undefined;
    const inner = new Map<string, RowRef>();
    collectRows(panel?.layout, inner);
    const flat = (panel?.layout ?? []).flat().filter((k) => k !== '.');
    const rest: Record<string, unknown> = { ...head };
    delete rest.key;
    // 页的 key 是内部表示（TabsPanel 控件的 key）。写进 DSL 里，导入时原样用回，
    // 这样往返不会因为重新生成 key 而不相等；外部系统也可以拿它当页的稳定标识。
    // 字段顺序 key → title → 其它 → children，和导入端的构造顺序一致。
    return {
      key: panelKey,
      title: typeof head.title === 'string' ? head.title : String(head.name ?? `Tab ${index + 1}`),
      ...rest,
      children: flat.map((child) => toNode(doc, child, inner, usedPlugins, diagnostics)).filter((n): n is DslNode => n !== null),
    };
  });
}

function toTheme(theme: SheetContent['attributes']['theme']): DslTheme | undefined {
  if (!theme || Object.keys(theme).length === 0) return undefined;
  return clone(theme) as DslTheme;
}

function toStyles(attributes: SheetContent['attributes']): DslStyles | undefined {
  const css = typeof attributes.customCss === 'string' && attributes.customCss.trim() ? attributes.customCss : undefined;
  const rawControls = attributes.customControlCss;
  const controls =
    rawControls && typeof rawControls === 'object'
      ? Object.fromEntries(Object.entries(rawControls as Record<string, unknown>).filter(([, v]) => typeof v === 'string' && v.trim()))
      : {};
  const hasControls = Object.keys(controls).length > 0;
  if (!css && !hasControls) return undefined;
  return { ...(css ? { css } : {}), ...(hasControls ? { controls: controls as Record<string, string> } : {}) };
}

/**
 * 表单属性 → DSL.form（去掉主题和样式，它们单独成段）。
 * 字段顺序是写死的：code、name、layoutType、borderMode、framework、theme 在前，
 * 其余属性按原顺序跟在后面。这样同一份文档任何时候导出的 JSON 都逐字节相同，diff 才看得懂。
 */
function toForm(doc: SheetContent, options: ToDslOptions): DslForm {
  const { theme, customCss, customControlCss, ...rest } = doc.attributes;
  void customCss;
  void customControlCss;
  const form: Record<string, unknown> = {};
  const code = options.formCode ?? (typeof rest.code === 'string' ? rest.code : undefined);
  if (code) form.code = code;
  form.name = options.formName ?? (typeof rest.name === 'string' ? rest.name : '');
  const { code: _code, name: _name, layoutType, borderMode, formFramework, ...others } = rest as Record<string, unknown>;
  void _code;
  void _name;
  if (layoutType !== undefined) form.layoutType = layoutType;
  if (borderMode !== undefined) form.borderMode = borderMode;
  if (typeof formFramework === 'number') form.framework = formFramework;
  Object.assign(form, others);
  const t = toTheme(theme);
  if (t) form.theme = t;
  return form as DslForm;
}

/** 导出：文档 → DSL */
export function toDsl(doc: SheetContent, options: ToDslOptions = {}): { dsl: FormDsl; diagnostics: string[] } {
  const diagnostics: string[] = [];
  const rowRefs = new Map<string, RowRef>();
  collectRows(doc.layout, rowRefs);
  const usedPlugins = new Map<string, DslPluginRef>();

  const children = doc.layout
    .flat()
    .filter((key) => key !== '.')
    .map((key) => toNode(doc, key, rowRefs, usedPlugins, diagnostics))
    .filter((node): node is DslNode => node !== null);

  const dsl: FormDsl = {
    $schema: DSL_SCHEMA,
    version: DSL_VERSION,
    ...(options.timestamp === null ? {} : { generatedAt: options.timestamp ?? new Date().toISOString() }),
    form: toForm(doc, options),
    children,
    ...(toStyles(doc.attributes) ? { styles: toStyles(doc.attributes) } : {}),
    ...(usedPlugins.size > 0 ? { plugins: [...usedPlugins.values()] } : {}),
  };
  return { dsl, diagnostics };
}

/** 序列化成文本（稳定字段顺序，减少 diff 噪音） */
export function toDslJson(dsl: FormDsl, indent = 2): string {
  return JSON.stringify(dsl, null, indent);
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}
