import type { ComponentType } from 'react';
import type { DataItemType } from '@/spec/enums';
import type { ControlTypeId } from '@/spec/types';

/**
 * 第三方控件插件：把一个 React 组件注册成设计器里能拖、能配、能导出、能预览的控件。
 *
 * 参考了 Formily 的 `x-component` + components map、LowCodeEngine 的物料资产（assets + setters）
 * 和 Craft.js 的 resolver，这里收缩成一个"清单 + 两个组件"的契约：
 *
 * - 清单（id / 标题 / 图标 / 默认值 / 是否绑数据项 / 属性面板描述）是数据，序列化进 DSL 的只有 id
 *   和用户改过的 options，插件升级后老表单仍然能打开；
 * - `design` 与 `runtime` 是两个独立组件：设计态通常是一个禁用的示意（不接收输入），
 *   运行态是可交互的受控组件。两者都是"值/回调"驱动，不持有表单状态。
 *
 * 插件只依赖本文件里的类型，不需要 import 设计器内部实现，因此可以单独打包。
 */

/** 属性面板的一个字段。与内置控件的描述符（PropertyConduct）同构，直接复用属性面板引擎。 */
export interface PluginPropertyDescriptor {
  label: string;
  /** InputMethod 的数值，或者 'number' / 'color' / 自定义输入方式的名字 */
  type: number | string;
  options?: Record<string, unknown>;
  tip?: string;
  display?: boolean;
  [key: string]: unknown;
}

/** 属性面板的一组字段 */
export interface PluginPropertyGroup {
  title?: string;
  fields: Record<string, PluginPropertyDescriptor>;
}

/** 渲染组件拿到的上下文 */
export interface PluginRenderContext {
  /** 当前设计视图（网页 / 移动端） */
  view: 'web' | 'mobile';
  /** 当前数据语言 */
  locale: string;
}

/** 设计态组件的入参 */
export interface PluginDesignProps extends PluginRenderContext {
  /** 控件上用户配置的全部选项（已合并插件默认值） */
  options: Record<string, unknown>;
  /** 控件名称（面板里显示的那个） */
  name: string;
}

/** 运行态组件的入参 */
export interface PluginRuntimeProps extends PluginRenderContext {
  options: Record<string, unknown>;
  name: string;
  value: unknown;
  /** 值变化。核心负责存值、跑规则、重算公式 */
  onChange: (next: unknown) => void;
  /** 只读 / 禁用（由核心按只读规则算好后传进来） */
  disabled: boolean;
  /** 校验状态：核心按必填规则和插件的 validate 结果给 */
  status?: 'error';
}

/** 插件清单 */
export interface ControlPlugin {
  /**
   * 插件内的控件标识，只能用小写字母、数字、连字符，例如 `rating-star`。
   * 注册后的控件类型是 `plugin:<id>`。
   */
  id: string;
  /** 面板里显示的名字 */
  title: string;
  /** 图标（iconfont 类名），不传用一个通用图标 */
  icon?: string;
  /** 左侧面板的分组，默认「扩展控件」 */
  group?: string;
  /** 插件版本，写进 DSL 的插件元信息里，便于以后迁移 */
  version: string;
  /** 一个数据集里只能放一个？不用。默认 false */
  /** 新控件的默认选项 */
  defaults?: Record<string, unknown>;
  /** 是否绑定业务模型数据项（默认 true；设成 false 就不生成数据项、不需要数据项编码） */
  dataItem?: boolean;
  /** 绑定数据项时，对应哪种数据项类型（决定条件、排序里怎么对待它），默认 ShortText */
  dataItemType?: DataItemType;
  /** 新控件的默认栅格宽度（1–24），默认按表单当前列数分配 */
  defaultSpan?: number;
  /** 是否禁止放进子表的列 */
  allowInSheet?: boolean;
  /** 是否整行控件（宽度固定 24、不参与拼行），默认 false */
  fullRow?: boolean;
  /** 属性面板。不传就只有「基础属性」（名称 / 可见 / 提示） */
  properties?: PluginPropertyGroup[];
  /** 设计态示意组件 */
  design?: ComponentType<PluginDesignProps>;
  /** 运行态组件 */
  runtime?: ComponentType<PluginRuntimeProps>;
  /** 值校验：返回错误文案表示不通过；返回 null / undefined 表示通过 */
  validate?: (value: unknown, options: Record<string, unknown>) => string | null | undefined;
}

/** 注册之后的完整清单：默认值补齐过 */
export interface ResolvedControlPlugin extends ControlPlugin {
  type: `plugin:${string}`;
  group: string;
  dataItem: boolean;
  dataItemType: DataItemType;
  allowInSheet: boolean;
  fullRow: boolean;
  defaults: Record<string, unknown>;
}

const PLUGIN_PREFIX = 'plugin:';
const ID_PATTERN = /^[a-z][a-z0-9-]*$/;

const plugins = new Map<string, ResolvedControlPlugin>();
const listeners = new Set<() => void>();
/** 每次注册 / 注销都换一个快照，供 useSyncExternalStore 判断是否需要重渲染 */
let snapshot: ResolvedControlPlugin[] = [];

function bump(): void {
  snapshot = [...plugins.values()].sort((a, b) => a.id.localeCompare(b.id));
  for (const listener of listeners) listener();
}

/** 把插件 id 拼成控件类型标识 */
export function pluginTypeOf(id: string): `plugin:${string}` {
  return `${PLUGIN_PREFIX}${id}`;
}

/** 是不是扩展控件 */
export function isPluginType(type: ControlTypeId | string | undefined): type is `plugin:${string}` {
  return typeof type === 'string' && type.startsWith(PLUGIN_PREFIX);
}

/** 从控件类型里取插件 id；不是扩展控件返回 null */
export function pluginIdOf(type: ControlTypeId | string | undefined): string | null {
  return isPluginType(type) ? type.slice(PLUGIN_PREFIX.length) : null;
}

/**
 * 注册一个控件插件。重复注册同 id 的会覆盖（开发时热更新方便）。
 * id 不合法时抛错，让插件在加载时就暴露问题，而不是等到导出 DSL 才发现。
 */
export function registerControlPlugin(plugin: ControlPlugin): ResolvedControlPlugin {
  const id = plugin.id.trim();
  if (!ID_PATTERN.test(id)) {
    throw new Error(`控件插件 id 不合法：「${plugin.id}」。只能用小写字母、数字、连字符，并以字母开头。`);
  }
  if (!plugin.title.trim()) throw new Error(`控件插件 ${id} 缺少标题`);
  if (!plugin.version.trim()) throw new Error(`控件插件 ${id} 缺少版本号`);
  const resolved: ResolvedControlPlugin = {
    ...plugin,
    id,
    type: pluginTypeOf(id),
    group: plugin.group?.trim() || '扩展控件',
    dataItem: plugin.dataItem !== false,
    dataItemType: plugin.dataItemType ?? 0,
    allowInSheet: plugin.allowInSheet !== false,
    fullRow: plugin.fullRow === true,
    defaults: { ...(plugin.defaults ?? {}) },
  };
  plugins.set(id, resolved);
  bump();
  return resolved;
}

/** 批量注册（插件包常见：一个包注册多个控件） */
export function registerControlPlugins(list: readonly ControlPlugin[]): ResolvedControlPlugin[] {
  return list.map(registerControlPlugin);
}

/** 注销一个插件（测试和插件卸载用） */
export function unregisterControlPlugin(id: string): boolean {
  const removed = plugins.delete(id);
  if (removed) bump();
  return removed;
}

/** 注销全部插件（测试用） */
export function unregisterAllControlPlugins(): void {
  if (plugins.size === 0) return;
  plugins.clear();
  bump();
}

/** 按控件类型找插件 */
export function getControlPlugin(type: ControlTypeId | string | undefined): ResolvedControlPlugin | undefined {
  const id = pluginIdOf(type);
  return id ? plugins.get(id) : undefined;
}

/** 当前已注册的插件（稳定快照，可直接给 useSyncExternalStore 用） */
export function listControlPlugins(): ResolvedControlPlugin[] {
  return snapshot;
}

/** 订阅插件注册表的变化 */
export function subscribeControlPlugins(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** 插件声明的属性面板分组（给属性面板用） */
export function pluginProperties(plugin: ResolvedControlPlugin): PluginPropertyGroup[] {
  return plugin.properties ?? [];
}

/** 插件声明的选项里，值类型的描述（供 DSL 校验判断字段是否已知） */
export function pluginKnownOptionKeys(plugin: ResolvedControlPlugin): Set<string> {
  const keys = new Set(Object.keys(plugin.defaults));
  for (const group of plugin.properties ?? []) for (const field of Object.keys(group.fields)) keys.add(field);
  return keys;
}
