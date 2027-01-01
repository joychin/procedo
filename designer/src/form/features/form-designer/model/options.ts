import { useTranslation } from 'react-i18next';
import type { FormControl } from '@/spec';
import { normalizeOptionsSet } from '@/ui/property/optionsSet';

/**
 * 多语言名称、选项集之类的工具函数。
 * 原版的 name_i18n / options 既有"字符串或对象"两种写法，这里统一在读取时归一化。
 */

/** 数据里使用的语言标识（与原版一致） */
export const DATA_LOCALES = ['zh', 'en', 'zh_TW'] as const;
export type DataLocale = (typeof DATA_LOCALES)[number];

/** 把界面语言映射成数据里的语言标识 */
export function toDataLocale(lang: string): DataLocale {
  if (lang.startsWith('en')) return 'en';
  if (/zh[-_]tw/i.test(lang)) return 'zh_TW';
  return 'zh';
}

type I18nMap = Record<string, string>;

function parseI18n(value: unknown): I18nMap | null {
  if (!value) return null;
  if (typeof value === 'string') {
    try {
      const parsed = JSON.parse(value) as unknown;
      return parsed && typeof parsed === 'object' ? parsed as I18nMap : null;
    } catch {
      return null;
    }
  }
  if (typeof value === 'object') return value as I18nMap;
  return null;
}

/** 取多语言名称：当前语言 -> 中文 -> 英文 -> name -> fallback */
export function localize(
  obj: { name?: unknown; name_i18n?: unknown } | null | undefined,
  locale: DataLocale,
  fallback = '',
): string {
  const i18n = parseI18n(obj?.name_i18n);
  const hit = i18n?.[locale] || i18n?.zh || i18n?.en;
  if (hit) return hit;
  return typeof obj?.name === 'string' && obj.name ? obj.name : fallback;
}

/** 当前界面语言对应的数据语言标识，语言切换时会重新渲染 */
export function useDataLocale(): DataLocale {
  const { i18n } = useTranslation();
  return toDataLocale(i18n.language || 'zh');
}

/** 控件在界面上显示的名称 */
export function getControlName(control: FormControl | undefined, locale: DataLocale): string {
  return localize(control?.options as { name?: unknown; name_i18n?: unknown } | undefined, locale);
}

export { normalizeOptionsSet, type OptionItem, type OptionsSet } from '@/ui/property/optionsSet';

/** 控件的可选项文案。数据字典和业务模型两种来源需要后端，这里返回空。 */
/** 预置按钮（子表的新增 / 删除 / 导入 / 导出等）。原版存的是 JSON 字符串。 */
export interface PresetButton {
  code: string;
  name: string;
  name_i18n?: Record<string, string>;
  visible?: boolean;
}

export function presetButtons(control: FormControl | undefined): PresetButton[] {
  const raw = control?.options.presetButtonManage;
  if (typeof raw !== 'string' || !raw) return [];
  try {
    const list = JSON.parse(raw) as unknown;
    return Array.isArray(list) ? list.filter((item): item is PresetButton => !!item && typeof item.code === 'string') : [];
  } catch {
    return [];
  }
}

export function resolveOptionLabels(control: FormControl | undefined, locale: DataLocale): string[] {
  if (!control) return [];
  const set = normalizeOptionsSet(control.options.optionsSet ?? control.options.options);
  if (set.optionsType !== 'custom') return [];
  return set.custom.map((item) => localize(item as { name?: unknown; name_i18n?: unknown }, locale, item.value ?? ''));
}
