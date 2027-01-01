import i18next, { type i18n as I18n } from 'i18next';
import { initReactI18next } from 'react-i18next';
import extracted from '@/spec/i18n/zh-CN.json';
import shell from './locales/zh-CN.json';

/**
 * 文案来源：
 * - 原版语言包（spec/i18n，从 admin 产物导出）：设计器内部的文案，键形如 procedo.form.*、languages.Apps.*
 * - shell：外壳页面自己的文案，放在 shell 命名空间下
 *
 * 原版文案的插值是单花括号 `{name}`（vue-i18n 写法），而 i18next 默认是 `{{name}}`。
 * 为了不把公式示例里的 `{Originator}` 之类当成变量，这里保持 i18next 默认，
 * 需要给原版文案传参时用 tf()（见 i18nUtils）。
 */
export const i18n: I18n = i18next.createInstance();

void i18n.use(initReactI18next).init({
  resources: {
    'zh-CN': { translation: { ...(extracted as Record<string, unknown>), shell } },
  },
  lng: 'zh-CN',
  fallbackLng: 'zh-CN',
  keySeparator: '.',
  nsSeparator: false,
  returnNull: false,
  interpolation: { escapeValue: false },
});
