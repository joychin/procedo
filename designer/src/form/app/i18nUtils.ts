import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { i18n } from './i18n';

/**
 * 取原版文案并做 vue-i18n 风格的单花括号插值：tf('key', { name: 'x' }) -> key 里的 {name} 换成 x。
 * 找不到的键返回键本身，方便一眼看出缺文案。
 */
export function tf(key: string, params?: Record<string, unknown>): string {
  const raw = i18n.t(key);
  if (typeof raw !== 'string') return String(raw ?? key);
  if (!params) return raw;
  return raw.replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? String(params[name]) : match));
}

/** 组件里用的版本：语言切换时会重新渲染。 */
export function useTf() {
  useTranslation();
  return useCallback((key: string, params?: Record<string, unknown>) => tf(key, params), []);
}
