import { FormControlType, formAssets } from '@/spec';
import type { ControlTypeId } from '@/spec/types';
import { isPluginType } from '../plugins/registry';

/**
 * DSL 里的控件类型名。
 *
 * 内部用原版的数字编码（0、1、2……），但数字写进 DSL 既不可读也不稳定：
 * 换个版本编码就可能变，手工编辑的人也不知道 24 是电话还是评分。
 *
 * 所以 DSL 里一律用字符串，优先取原版资产注册表里的 `info.type`
 * （`single-line`、`drop-down`、`form-container`……）：这是原版自己定义的类型标识，
 * 比从枚举名猜出来的名字更权威。没有资产的类型退回「枚举名转 kebab-case」。
 *
 * 导入时下面的写法都认：
 *
 *   single-line / single-line-text   （资产名 / 枚举名）
 *   Text / TabsPanel                  （枚举名原文）
 *   1                                 （数字编码，兼容早期手写文件）
 *   plugin:rating-star                （扩展控件）
 *
 * 反查表在模块加载时建一次；认不出的名字返回 null，由调用方给诊断。
 */

/** 枚举名 → kebab-case：TabsPanel → tabs-panel，AIFill → ai-fill，Group2 → group2 */
export function kebabCase(name: string): string {
  return name
    .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1-$2')
    .toLowerCase();
}

const codeByType = new Map<ControlTypeId, string>();
const typeByCode = new Map<string, ControlTypeId>();

/**
 * 资产里的类型名并不统一：多数是 kebab（single-line），少数是驼峰（AIFill、StaffDeptMixed）。
 * DSL 里统一成 kebab，两种写法都登记成别名。
 */
function normalizeCode(code: string): string {
  return code.includes('-') ? code.toLowerCase() : kebabCase(code);
}

/** 登记一个（类型, 名字）对；同一个名字先登记的赢 */
function register(type: ControlTypeId, code: string): void {
  if (!code) return;
  const normalized = normalizeCode(code);
  if (!typeByCode.has(normalized)) typeByCode.set(normalized, type);
  // 原文也登记一份，导入时两种写法都收
  const lowered = code.toLowerCase();
  if (!typeByCode.has(lowered)) typeByCode.set(lowered, type);
}

// 1. 先登记枚举名（每个类型都有，保证兜底一定有名字）
for (const [name, value] of Object.entries(FormControlType)) {
  register(value as ControlTypeId, kebabCase(name));
  codeByType.set(value as ControlTypeId, kebabCase(name));
}
// 2. 原版资产名覆盖成首选名（single-line 而不是 text），同时登记成别名
for (const asset of formAssets) {
  register(asset.formControllerType as ControlTypeId, asset.info.type);
  codeByType.set(asset.formControllerType as ControlTypeId, normalizeCode(asset.info.type));
}

/** 控件的 DSL 类型名 */
export function controlTypeCode(type: ControlTypeId): string {
  if (isPluginType(type)) return type;
  return codeByType.get(type) ?? `builtin-${String(type)}`;
}

/** 从 DSL 的类型名还原成内部类型。认不出来返回 null。 */
export function controlTypeFromCode(code: unknown): ControlTypeId | null {
  if (typeof code === 'number') return codeByType.has(code as ControlTypeId) ? (code as ControlTypeId) : null;
  if (typeof code !== 'string') return null;
  const text = code.trim();
  if (!text) return null;
  if (isPluginType(text)) return text;
  const hit = typeByCode.get(text.toLowerCase());
  if (hit !== undefined) return hit;
  if (/^-?\d+$/.test(text)) {
    const numeric = Number(text) as ControlTypeId;
    return codeByType.has(numeric) ? numeric : null;
  }
  // 也接受枚举名原文：Text / TabsPanel
  const byName = typeByCode.get(kebabCase(text));
  return byName ?? null;
}

/** 所有内置控件的 (类型名, 类型) 对，测试和文档用 */
export function builtinTypeCodes(): Array<{ code: string; type: ControlTypeId }> {
  return [...codeByType.entries()].map(([type, code]) => ({ code, type }));
}
