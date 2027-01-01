import {
  DataItemType,
  FormControlType,
  GRID_COLUMNS,
  getControlDataItemType as specDataItemType,
  getControlTitle as specTitle,
  hasDataItem as specHasDataItem,
  hasLabel as specHasLabel,
  isFullRowType as specIsFullRow,
  isLayoutType as specIsLayout,
  type FormFramework,
} from '@/spec';
import type { ControlTypeId, FormControl } from '@/spec/types';
import { getControlPlugin, isPluginType } from '../plugins/registry';

/**
 * 控件元信息的统一入口：内置控件问 spec（原版导出的注册表），扩展控件问插件注册表。
 *
 * 引入扩展控件之前，这些判断散在 spec/index.ts 和各处调用点里，直接拿数字编码比较；
 * 现在控件类型可以是 `plugin:<id>`，凡是"按类型问一个问题"的地方都应该走这里，
 * 这样新加一种控件只要注册插件，不用再改设计器主干。
 */

/** 这类控件的名字（面板、提示里用） */
export function controlMetaTitle(type: ControlTypeId): string {
  const plugin = getControlPlugin(type);
  return plugin ? plugin.title : specTitle(type as FormControlType);
}

/** 这类控件能不能放进子表的列 */
export function controlAllowsInSheet(type: ControlTypeId): boolean {
  const plugin = getControlPlugin(type);
  if (plugin) return plugin.allowInSheet;
  return defaultSheetRule(type as FormControlType);
}

/** 内置控件沿用原版规则（model/layoutOps 里那份清单的等价判断，见那里的说明） */
function defaultSheetRule(type: FormControlType): boolean {
  if (specIsLayout(type) || specIsFullRow(type)) return false;
  if (type === FormControlType.ApprovalOpinion || type === FormControlType.ElectronicSign || type === FormControlType.AIFill) return false;
  // 90–249：关联查询、系统字段、按钮等
  if (type >= 90 && type < 250) return false;
  return true;
}

/** 是不是整行控件（宽度恒为 24、不参与拼行） */
export function controlIsFullRow(type: ControlTypeId): boolean {
  const plugin = getControlPlugin(type);
  if (plugin) return plugin.fullRow;
  return specIsFullRow(type as FormControlType);
}

/** 是不是布局类控件（没有标签、没有数据项） */
export function controlIsLayout(type: ControlTypeId): boolean {
  if (isPluginType(type)) return false;
  return specIsLayout(type as FormControlType);
}

/** 有没有标签 */
export function controlHasLabel(type: ControlTypeId): boolean {
  if (isPluginType(type)) return true;
  return specHasLabel(type as FormControlType);
}

/** 是否绑定业务模型的数据项 */
export function controlHasDataItem(type: ControlTypeId): boolean {
  const plugin = getControlPlugin(type);
  if (plugin) return plugin.dataItem;
  // 标签页的每一页只是结构，原版的清单里漏了它，这里单独排除
  if (type === FormControlType.TabsPanel) return false;
  return specHasDataItem(type as FormControlType);
}

/** 绑定数据项时对应的数据项类型 */
export function controlDataItemType(type: ControlTypeId): DataItemType {
  const plugin = getControlPlugin(type);
  return plugin ? plugin.dataItemType : specDataItemType(type as FormControlType);
}

/** 新控件的默认宽度（24 栏制） */
export function controlDefaultSpan(type: ControlTypeId, framework: FormFramework): number {
  const plugin = getControlPlugin(type);
  if (plugin) {
    if (plugin.fullRow) return GRID_COLUMNS;
    if (typeof plugin.defaultSpan === 'number') return Math.max(1, Math.min(GRID_COLUMNS, Math.round(plugin.defaultSpan)));
    return framework === 5 ? GRID_COLUMNS : GRID_COLUMNS / framework;
  }
  return builtinDefaultSpan(type as FormControlType, framework);
}

/** 内置控件的默认宽度（与 spec 里的 defaultSpan 保持一致；表单容器和网页嵌入也占满） */
function builtinDefaultSpan(type: FormControlType, framework: FormFramework): number {
  if (specIsFullRow(type) || type === FormControlType.FormContainer || type === FormControlType.Iframe) return GRID_COLUMNS;
  if (framework === 5) return GRID_COLUMNS;
  return GRID_COLUMNS / framework;
}

/** 生成控件 key 时用的类型名 */
export function controlMetaKeyName(type: ControlTypeId): string {
  const plugin = getControlPlugin(type);
  if (plugin) return plugin.id.replace(/-([a-z0-9])/g, (_m, ch: string) => ch.toUpperCase());
  const entry = Object.entries(FormControlType).find(([, value]) => value === type);
  return entry ? entry[0] : 'control';
}

/** 控件上的选项合并插件默认值后给渲染组件用 */
export function resolvedOptions(control: FormControl): Record<string, unknown> {
  const plugin = getControlPlugin(control.type);
  return plugin ? { ...plugin.defaults, ...control.options } : control.options;
}
