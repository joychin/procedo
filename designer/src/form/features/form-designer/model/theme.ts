import type { CSSProperties } from 'react';
import type { FormTheme } from '@/spec/types';

/** 表单主题的默认值；缺哪一项就用哪一项 */
export const DEFAULT_THEME: Required<FormTheme> = {
  labelWidth: 112,
  spacingType: 'middle',
  fontSize: 14,
  fontColor: 'rgba(0, 0, 0, 0.72)',
  titleFontSize: 16,
  titleColor: '#111218',
  titleBold: true,
};

const ROW_PADDING: Record<FormTheme['spacingType'] & string, number> = { small: 0, middle: 2, large: 10 };

/** 把主题换算成 .fd-form 上的 CSS 变量（用法见 form-designer.css） */
export function themeVars(theme: FormTheme | undefined): CSSProperties {
  const merged = { ...DEFAULT_THEME, ...(theme ?? {}) };
  return {
    '--fd-label-width': `${merged.labelWidth}px`,
    '--fd-row-pad': `${ROW_PADDING[merged.spacingType] ?? 2}px`,
    '--fd-font-size': `${merged.fontSize}px`,
    '--fd-font-color': merged.fontColor,
    '--fd-title-size': `${merged.titleFontSize}px`,
    '--fd-title-color': merged.titleColor,
    '--fd-title-weight': merged.titleBold ? 600 : 500,
  } as CSSProperties;
}

/**
 * 主题变量写成 CSS 规则文本。
 *
 * 为什么不直接用内联 style：内联样式的优先级永远高于样式表，用户在「样式」页签里
 * 写 `:root { --fd-label-width: 180px }` 就永远打不过内联的那一份，变量定制等于没用。
 * 改成同样走样式表，并且排在用户 CSS **之前**（见 styles/CustomStyleHost 的编译顺序），
 * 用户的覆盖才能按正常的层叠规则生效。
 */
export function themeRule(theme: FormTheme | undefined, scopeSelector: string): string {
  const vars = themeVars(theme) as Record<string, string>;
  const body = Object.entries(vars)
    .map(([name, value]) => `  ${name}: ${value};`)
    .join('\n');
  return `${scopeSelector} {\n${body}\n}`;
}
