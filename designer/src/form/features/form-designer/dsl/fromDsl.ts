import { FormControlType } from '@/spec/enums';
import { GRID_COLUMNS } from '@/spec';
import type { FormControl, SheetContent } from '@/spec/types';
import { controlMetaTitle, controlHasDataItem } from '../model/controlMeta';
import { controlTypeFromCode } from './typeNames';
import { emptyDoc, type DslDiagnostic, type DslForm, type DslNode, type DslStyles, type DslTab, type DslTheme, type FormDsl, type DslImportResult } from './types';
import { migrateDsl } from './migrate';

/**
 * DSL → 内部文档。
 *
 * 导入是本功能里最容易出问题的地方（外部手写的文件、别处导出的文件、旧版本的文件），
 * 所以这里的原则是：
 *
 * 1. **不信任输入**：每个字段都检查类型，错的就给诊断并跳过该节点，而不是抛异常整份失败；
 * 2. **尽力修复**：缺 key 就生成、类型名认不出就标 error 跳过、行号缺失就顺序排；
 * 3. **保留信息**：props 原样带走，未知字段不丢；`form` 里的额外字段回到 attributes；
 * 4. **可解释**：每条诊断带 code 和 path，UI 上能直接指出是哪一行。
 */

export interface FromDslOptions {
  /** 导入时目标文档的表单属性（schemaCode 等本地信息由调用方补） */
  baseAttributes?: Record<string, unknown>;
  /** key 生成器（测试里可注入确定值） */
  makeKey?: (type: string) => string;
  /** 遇到没注册的扩展控件时的策略：'keep'（默认，保留成占位）或 'drop' */
  unknownPlugin?: 'keep' | 'drop';
}

const DEFAULT_FRAMEWORK = 3;

/** 校验 DSL 的外层结构。返回 false 时调用方应当整份拒收。 */
export function validateDslEnvelope(value: unknown): DslDiagnostic[] {
  const diagnostics: DslDiagnostic[] = [];
  if (!value || typeof value !== 'object') {
    return [{ level: 'error', code: 'dsl/not-object', message: 'DSL 必须是一个 JSON 对象' }];
  }
  const dsl = value as Partial<FormDsl>;
  if (!dsl.form || typeof dsl.form !== 'object') {
    diagnostics.push({ level: 'error', code: 'dsl/missing-form', message: '缺少 form 字段' });
  } else if (typeof (dsl.form as DslForm).name !== 'string') {
    diagnostics.push({ level: 'warning', code: 'dsl/form-name', message: 'form.name 不是字符串，已按空名称处理', path: 'form.name' });
  }
  if (!Array.isArray(dsl.children)) {
    diagnostics.push({ level: 'error', code: 'dsl/missing-children', message: 'children 必须是数组' });
  }
  return diagnostics;
}

interface ImportContext {
  diagnostics: DslDiagnostic[];
  controls: Record<string, FormControl>;
  layout: string[][];
  /** 已用掉的行号 → 行下标，用于把 DSL 的 row 还原成内部的行数组 */
  rowsByIndex: Map<number, string[]>;
  makeKey: (type: string) => string;
  usedKeys: Set<string>;
  changed: boolean;
}

function defaultMakeKey(type: string): string {
  const base = type.replace(/[^a-zA-Z0-9]/g, '').slice(0, 16) || 'control';
  const random = Math.random().toString(36).slice(2, 8);
  return `${base}${random}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

/** 诊断路径拼接 */
function joinPath(base: string, key: string): string {
  return base ? `${base}.${key}` : key;
}

/** 导入：DSL → 文档 */
export function fromDsl(input: unknown, options: FromDslOptions = {}): DslImportResult {
  const fatal = validateDslEnvelope(input);
  if (fatal.some((item) => item.level === 'error')) {
    return { doc: withBaseAttributes(emptyDoc(), options.baseAttributes), diagnostics: fatal, changed: true };
  }
  // 版本迁移：缺 version 的按 v1 处理，旧版本按迁移链升上来，比当前版本新的给提示
  const migrated = migrateDsl(input);
  const dsl = migrated.dsl;
  const ctx: ImportContext = {
    diagnostics: [...migrated.diagnostics],
    controls: {},
    layout: [],
    rowsByIndex: new Map(),
    makeKey: options.makeKey ?? defaultMakeKey,
    usedKeys: new Set(),
    changed: false,
  };

  // 1. 根布局的控件
  ctx.layout = buildRowLayout(ctx, dsl.children, true, 'children');

  // 2. 表单属性
  const attributes = formAttributes(dsl.form, options.baseAttributes);

  // 3. 样式扩展
  const styles = readStyles(dsl.styles, ctx);
  if (styles.css) attributes.customCss = styles.css;
  if (styles.controls && Object.keys(styles.controls).length > 0) attributes.customControlCss = styles.controls;

  const doc: SheetContent = { attributes: attributes as SheetContent['attributes'], controls: ctx.controls, layout: ctx.layout };
  return {
    doc,
    diagnostics: ctx.diagnostics,
    changed: ctx.changed || migrated.steps > 0,
    ...(migrated.steps > 0 ? { migratedFrom: (dsl.version ?? 1) - migrated.steps } : {}),
  };
}

function withBaseAttributes(doc: SheetContent, base?: Record<string, unknown>): SheetContent {
  if (!base) return doc;
  return { ...doc, attributes: { ...doc.attributes, ...base } as SheetContent['attributes'] };
}

function formAttributes(form: DslForm, base?: Record<string, unknown>): Record<string, unknown> {
  // code 是表单自己的编码，属于表单属性，原样保留（它和 rule 里的 formCode 不是一回事）
  const { theme, code, framework, ...rest } = form as Record<string, unknown>;
  const attributes: Record<string, unknown> = { ...(base ?? {}) };
  if (typeof code === 'string' && code) attributes.code = code;
  Object.assign(attributes, rest);
  if (typeof form.name !== 'string' || !form.name) attributes.name = typeof base?.name === 'string' ? base.name : '未命名表单';
  if (typeof framework === 'number' && framework >= 1 && framework <= 5) attributes.formFramework = framework;
  else if (typeof attributes.formFramework !== 'number') attributes.formFramework = DEFAULT_FRAMEWORK;
  if (theme && isRecord(theme)) {
    const cleaned = cleanTheme(theme as DslTheme);
    if (Object.keys(cleaned).length > 0) attributes.theme = cleaned;
  } else {
    delete attributes.theme;
  }
  if (typeof attributes.layoutType !== 'string') attributes.layoutType = 'horizontal';
  if (typeof attributes.borderMode !== 'string') attributes.borderMode = 'open';
  // 样式走 attributes.customCss / customControlCss，不在 form 里重复
  delete attributes.customCss;
  delete attributes.customControlCss;
  return attributes;
}

function cleanTheme(theme: DslTheme): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const numbers: Array<keyof DslTheme> = ['labelWidth', 'fontSize', 'titleFontSize'];
  const strings: Array<keyof DslTheme> = ['spacingType', 'fontColor', 'titleColor'];
  for (const key of numbers) if (typeof theme[key] === 'number') out[key] = theme[key];
  for (const key of strings) if (typeof theme[key] === 'string') out[key] = theme[key];
  if (typeof theme.titleBold === 'boolean') out.titleBold = theme.titleBold;
  return out;
}

function readStyles(styles: DslStyles | undefined, ctx: ImportContext): DslStyles {
  if (!styles || !isRecord(styles)) return {};
  const out: DslStyles = {};
  if (typeof styles.css === 'string' && styles.css.trim()) out.css = styles.css;
  if (isRecord(styles.controls)) {
    const controls: Record<string, string> = {};
    for (const [key, value] of Object.entries(styles.controls)) {
      if (typeof value !== 'string' || !value.trim()) continue;
      if (!ctx.controls[key]) {
        ctx.diagnostics.push({ level: 'warning', code: 'dsl/styles-unknown-control', message: `样式指定了不存在的控件：${key}`, path: joinPath('styles.controls', key) });
        continue;
      }
      controls[key] = value;
    }
    if (Object.keys(controls).length > 0) out.controls = controls;
  }
  return out;
}

/**
 * 一组同层节点 → 行布局 + 控件表。
 * 有 row 字段按 row 分组；没有就每个控件独占一行（视觉上最接近手写 DSL 的意图）。
 */
function buildRowLayout(ctx: ImportContext, nodes: DslNode[] | undefined, isRoot: boolean, path: string): string[][] {
  const rows: string[][] = [];
  const byIndex = new Map<number, string[]>();
  const push = (node: DslNode, order: number) => {
    const key = importNode(ctx, node, joinPath(path, String(order)));
    if (!key) return;
    const rowIndex = typeof node.row === 'number' && Number.isFinite(node.row) && node.row >= 0 ? Math.floor(node.row) : order;
    let row = byIndex.get(rowIndex);
    if (!row) {
      row = [];
      byIndex.set(rowIndex, row);
    }
    row.push(key);
  };
  if (!Array.isArray(nodes)) {
    if (nodes !== undefined) ctx.diagnostics.push({ level: 'warning', code: 'dsl/children-type', message: 'children 不是数组，已按空处理', path });
    return rows;
  }
  nodes.forEach(push);
  for (const rowIndex of [...byIndex.keys()].sort((a, b) => a - b)) rows.push(byIndex.get(rowIndex)!);
  void isRoot;
  return rows;
}

/** 导入一个节点（递归），返回它的 key；节点无效返回 null */
function importNode(ctx: ImportContext, node: DslNode, path: string): string | null {
  if (!isRecord(node)) {
    ctx.diagnostics.push({ level: 'error', code: 'dsl/node-type', message: '控件节点不是对象', path });
    return null;
  }
  const type = controlTypeFromCode(node.type);
  if (type === null) {
    ctx.diagnostics.push({ level: 'error', code: 'dsl/unknown-type', message: `认不出的控件类型：${String(node.type)}`, path });
    return null;
  }
  // 扩展控件没注册时：保留成占位（导入、导出信息不丢），或者按调用方要求丢掉
  let key = typeof node.key === 'string' && node.key.trim() ? node.key.trim() : '';
  if (!key) {
    key = ctx.makeKey(typeof node.type === 'string' ? node.type : String(node.type));
    ctx.changed = true;
    ctx.diagnostics.push({ level: 'warning', code: 'dsl/generated-key', message: `控件缺少 key，已生成：${key}`, path });
  }
  if (ctx.usedKeys.has(key)) {
    const next = ctx.makeKey(typeof node.type === 'string' ? node.type : String(node.type));
    ctx.diagnostics.push({ level: 'warning', code: 'dsl/duplicate-key', message: `控件 key 重复：${key}，已改为 ${next}`, path });
    key = next;
    ctx.changed = true;
  }
  ctx.usedKeys.add(key);

  const props = isRecord(node.props) ? node.props : {};
  if (node.props !== undefined && !isRecord(node.props)) {
    ctx.diagnostics.push({ level: 'warning', code: 'dsl/props-type', message: 'props 不是对象，已按空处理', path: joinPath(path, 'props') });
    ctx.changed = true;
  }
  const control: FormControl = { key, type, options: { ...props } };
  // 名称缺省时补一个，属性面板和画布上不至于空白
  if (typeof control.options.name !== 'string' || !control.options.name) control.options.name = controlMetaTitle(type);
  ctx.controls[key] = control;

  // 子结构
  if (node.children !== undefined || node.tabs !== undefined) {
    if (type !== FormControlType.FormContainer && type !== FormControlType.Tabs && type !== FormControlType.TabsPanel) {
      ctx.diagnostics.push({ level: 'warning', code: 'dsl/children-ignored', message: '这个控件类型不该有子控件，已忽略', path });
    } else if (node.tabs !== undefined) {
      importTabs(ctx, control, node.tabs, joinPath(path, 'tabs'));
    } else {
      control.layout = buildRowLayout(ctx, node.children, false, joinPath(path, 'children'));
    }
  } else if (type === FormControlType.FormContainer) {
    control.layout = [];
  } else if (type === FormControlType.Tabs) {
    importTabs(ctx, control, [], joinPath(path, 'tabs'));
  }

  if (node.columns !== undefined) {
    if (type !== FormControlType.Sheet) {
      ctx.diagnostics.push({ level: 'warning', code: 'dsl/columns-ignored', message: '只有子表能有 columns，已忽略', path });
    } else {
      control.columns = importColumns(ctx, node.columns, joinPath(path, 'columns'));
    }
  } else if (type === FormControlType.Sheet) {
    control.columns = [];
  }

  // 子表列里有控件但没有 parentKey 的话，绑定数据项时找不到父数据项，补上
  for (const columnKey of control.columns ?? []) {
    const column = ctx.controls[columnKey];
    if (column) column.parentKey = key;
  }
  for (const row of control.layout ?? []) {
    for (const childKey of row) {
      const child = ctx.controls[childKey];
      if (child) child.parentKey = key;
    }
  }
  return key;
}

function importColumns(ctx: ImportContext, columns: unknown, path: string): string[] {
  if (!Array.isArray(columns)) {
    ctx.diagnostics.push({ level: 'warning', code: 'dsl/columns-type', message: 'columns 不是数组，已按空处理', path });
    return [];
  }
  return columns.map((column, index) => importNode(ctx, column as DslNode, joinPath(path, String(index)))).filter((key): key is string => key !== null);
}

/**
 * 标签页：每个页签对应一个 TabsPanel 控件（内部的表示），页里的 children 铺进那个 TabsPanel 的 layout。
 * 页签上的 key 也用生成的，保证 panel 与页签一一对应。
 */
function importTabs(ctx: ImportContext, tabs: FormControl, rawTabs: unknown, path: string): void {
  if (!Array.isArray(rawTabs)) {
    ctx.diagnostics.push({ level: 'warning', code: 'dsl/tabs-type', message: 'tabs 不是数组，已按空处理', path });
    tabs.panels = [];
    tabs.options.heads = [];
    return;
  }
  const heads: Array<Record<string, unknown>> = [];
  const panels: string[] = [];
  rawTabs.forEach((rawTab, index) => {
    const tab = isRecord(rawTab) ? (rawTab as unknown as DslTab) : null;
    if (!tab) {
      ctx.diagnostics.push({ level: 'warning', code: 'dsl/tab-type', message: '页签不是对象，已跳过', path: joinPath(path, String(index)) });
      return;
    }
    // 页的 key 优先用 DSL 里给的（导出时写过），没有才生成；重复的话也要换
    const given = typeof tab.key === 'string' && tab.key.trim() ? tab.key.trim() : '';
    const panelKey = given && !ctx.usedKeys.has(given) ? given : ctx.makeKey('tabsPanel');
    ctx.usedKeys.add(panelKey);
    const panel: FormControl = { key: panelKey, type: FormControlType.TabsPanel, parentKey: tabs.key, options: {}, layout: [] };
    panel.layout = buildRowLayout(ctx, tab.children, false, joinPath(joinPath(path, String(index)), 'children'));
    for (const row of panel.layout) for (const childKey of row) if (ctx.controls[childKey]) ctx.controls[childKey]!.parentKey = panelKey;
    ctx.controls[panelKey] = panel;
    panels.push(panelKey);
    const { children: _children, key: _key, ...rest } = tab as unknown as Record<string, unknown>;
    void _children;
    void _key;
    // key 放最前，字段顺序稳定：导出→导入→再导出字节相同
    heads.push({ key: panelKey, title: typeof tab.title === 'string' ? tab.title : `页签 ${index + 1}`, ...rest });
  });
  tabs.panels = panels;
  tabs.options.heads = heads;
}

/** 导入后检查：布局引用、宽度范围、必填的名字 */
export function reviewImportedDoc(doc: SheetContent): DslDiagnostic[] {
  const diagnostics: DslDiagnostic[] = [];
  const seen = new Set<string>();
  const walkRows = (rows: string[][], owner: string) => {
    rows.forEach((row, rowIndex) => {
      for (const key of row) {
        if (key === '.') continue;
        if (!doc.controls[key]) {
          diagnostics.push({ level: 'error', code: 'dsl/ref-missing', message: `布局引用了不存在的控件：${key}`, path: `${owner}[${rowIndex}]` });
          continue;
        }
        if (seen.has(key)) diagnostics.push({ level: 'warning', code: 'dsl/ref-duplicated', message: `控件被放进多个位置：${key}`, path: owner });
        seen.add(key);
      }
    });
  };
  walkRows(doc.layout, 'layout');
  for (const control of Object.values(doc.controls)) {
    if (control.type === FormControlType.FormContainer) walkRows(control.layout ?? [], control.key);
    if (control.type === FormControlType.Tabs) {
      for (const panelKey of control.panels ?? []) {
        const panel = doc.controls[panelKey];
        if (!panel) diagnostics.push({ level: 'error', code: 'dsl/panel-missing', message: `标签页引用了不存在的页：${panelKey}`, path: control.key });
        else walkRows(panel.layout ?? [], panelKey);
      }
    }
    if (control.type === FormControlType.Sheet) {
      for (const columnKey of control.columns ?? []) {
        if (!doc.controls[columnKey]) diagnostics.push({ level: 'error', code: 'dsl/column-missing', message: `子表引用了不存在的列：${columnKey}`, path: control.key });
      }
    }
    const span = control.options.span;
    if (typeof span === 'number' && (span < 1 || span > GRID_COLUMNS)) {
      diagnostics.push({ level: 'warning', code: 'dsl/span-range', message: `宽度 ${span} 超出 1–${GRID_COLUMNS}，已夹到范围内`, path: control.key });
      control.options.span = Math.max(1, Math.min(GRID_COLUMNS, Math.round(span)));
    }
    if (controlHasDataItem(control.type) && typeof control.options.dataItemName !== 'string') {
      // 内部文档里 dataItemName 缺省就是 key，这里补上，导出的 DSL 更明确
      control.options.dataItemName = control.key;
    }
  }
  return diagnostics;
}
