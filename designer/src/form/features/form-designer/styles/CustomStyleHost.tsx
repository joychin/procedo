import { useEffect, useMemo } from 'react';
import type { FormControl, FormTheme } from '@/spec/types';
import { themeRule } from '../model/theme';
import { reviewCss, scopeCss } from './scopeCss';

/**
 * 自定义 CSS 的注入。
 *
 * 分两段作用域：
 * - 表单级（attributes.customCss）改写到 `.cp-form-scope-<表单编码>` 下
 * - 控件级（attributes.customControlCss[key]）改写到 `[data-control-key="key"]` 下，
 *   所以同一个 `.ant-input` 在不同控件里可以长得不一样
 *
 * 三个实现细节，都是踩过才知道的：
 *
 * 1. **注入到 document.head 而不是渲染位置的 DOM 里。** 样式一旦落进 `.fd-canvas` 里面，
 *    滚动容器上的 `overflow: hidden` 之类会连带影响；更重要的是抽屉里再放一份预览时，
 *    两份 <style> 会互相覆盖。所以按"作用域"注册到 head，一个作用域只保留一份。
 * 2. **按作用域幂等。** StrictMode 下 effect 会执行两次，先挂后清再挂；用固定的
 *    `data-cp-style-for` 标识替换而不是追加，才不会积累重复标签。
 * 3. **不用 adoptedStyleSheets。** jsdom 里没有实现，会让预览和单测行为不一致。
 *
 * 生成的作用域类名对同一份文档必须稳定（否则每次渲染换名字，样式会闪），
 * 所以从表单编码派生，而不是随机数。
 */

/** 表单根节点上的作用域类名 */
export function formScopeClass(code: string): string {
  return `cp-form-scope-${sanitize(code)}`;
}

/** 控件级作用域选择器 */
export function controlScopeSelector(key: string): string {
  // 属性选择器里的引号要转义，key 通常就是数据项编码，不会含引号
  return `[data-control-key="${key.replace(/"/g, '\\"')}"]`;
}

function sanitize(value: string): string {
  return value.replace(/[^A-Za-z0-9_-]/g, '-') || 'form';
}

export interface CompiledStyles {
  /** 可以直接放进 <style> 的文本 */
  text: string;
  /** 给用户看的提示（@import 被忽略之类） */
  warnings: string[];
  /** 作用域标识，注入时用它去重 */
  scopeId: string;
}

/**
 * 编译一份文档的自定义样式。
 * 纯函数，可以单测；不依赖 DOM。
 */
export function compileStyles(
  attributes: { code?: string; customCss?: unknown; customControlCss?: unknown; theme?: FormTheme },
  controls: Record<string, FormControl> = {},
): CompiledStyles {
  const code = typeof attributes.code === 'string' && attributes.code ? attributes.code : 'form';
  const scope = `.${formScopeClass(code)}`;
  const parts: string[] = [];
  const warnings: string[] = [];

  // 主题变量先出（优先级靠前的规则），用户 CSS 排在后面，才能覆盖主题变量
  const theme = themeRule(attributes.theme, scope);
  if (theme) parts.push(`/* 主题变量 */\n${theme}`);

  if (typeof attributes.customCss === 'string' && attributes.customCss.trim()) {
    for (const problem of reviewCss(attributes.customCss)) if (!warnings.includes(problem)) warnings.push(problem);
    const scoped = scopeCss(attributes.customCss, scope);
    if (scoped.css) parts.push(`/* 表单样式 */\n${scoped.css}`);
    for (const warning of scoped.warnings) if (!warnings.includes(warning)) warnings.push(warning);
  }

  if (attributes.customControlCss && typeof attributes.customControlCss === 'object') {
    for (const [key, css] of Object.entries(attributes.customControlCss as Record<string, unknown>)) {
      if (typeof css !== 'string' || !css.trim()) continue;
      // 控件已经不在文档里了：样式留着没有意义，跳过（不删数据，免得撤销回来之后样式没了）
      if (!controls[key]) continue;
      for (const problem of reviewCss(css)) if (!warnings.includes(problem)) warnings.push(problem);
      const scoped = scopeCss(css, controlScopeSelector(key));
      if (scoped.css) parts.push(`/* 控件 ${key} */\n${scoped.css}`);
      for (const warning of scoped.warnings) if (!warnings.includes(warning)) warnings.push(warning);
    }
  }

  return { text: parts.join('\n'), warnings: [...new Set(warnings)], scopeId: code };
}

/**
 * 同一个作用域有几个使用者（设计态画布 + 预览，StrictMode 下还会翻倍）。
 * 一个使用者卸载时不能直接删标签——别人还在用。所以按作用域计数：
 * 挂载 +1、卸载 -1，减到 0 才真正移除。
 *
 * 早先直接在清理函数里 remove()，结果"窗口尺寸变化导致预览重挂"这类场景下，
 * 旧实例的清理会把新实例刚写进去的标签删掉，页面上就残留上一份样式
 * （表现为：草稿里的 customCss 已经清空，画布上的旧样式还在生效）。
 */
const scopeUsers = new Map<string, number>();

/**
 * 把编译好的 CSS 挂到 document.head，按作用域幂等。
 * 设计态画布和预览用一个作用域 id（同一个表单就是同一份样式），
 * 所以两处同时挂载也只会有一份 <style>。
 */
function useHeadStyle(compiled: CompiledStyles): void {
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const selector = `style[data-cp-style-for="${cssEscapeAttr(compiled.scopeId)}"]`;
    if (!compiled.text) {
      document.head.querySelector(selector)?.remove();
      return;
    }
    let node = document.head.querySelector<HTMLStyleElement>(selector);
    if (!node) {
      node = document.createElement('style');
      node.setAttribute('data-cp-style-for', compiled.scopeId);
      document.head.appendChild(node);
    }
    node.textContent = compiled.text;

    const key = compiled.scopeId;
    scopeUsers.set(key, (scopeUsers.get(key) ?? 0) + 1);
    return () => {
      const left = (scopeUsers.get(key) ?? 1) - 1;
      if (left > 0) {
        scopeUsers.set(key, left);
        // 还有人用：保留标签（内容由最后写入的那次负责）
        return;
      }
      scopeUsers.delete(key);
      const current = document.head.querySelector<HTMLStyleElement>(selector);
      // 只删自己这个作用域的；别人刷新过就把内容留着
      if (current && current.textContent === compiled.text) current.remove();
    };
  }, [compiled.text, compiled.scopeId]);
}

function cssEscapeAttr(value: string): string {
  return value.replace(/["\\]/g, '\\$&');
}

/**
 * 把文档里的自定义样式注入页面。设计器和预览共用这一个组件：
 * 设计器里改样式时实时生效，预览里自然也是同一套。
 */
export function CustomStyleHost({
  attributes,
  controls,
  onWarnings,
}: {
  attributes: { code?: string; customCss?: unknown; customControlCss?: unknown; theme?: FormTheme };
  controls?: Record<string, FormControl>;
  /** 样式里有被忽略的写法时通知外层（面板上给提示） */
  onWarnings?: (warnings: string[]) => void;
}) {
  const noControls = useMemo<Record<string, FormControl>>(() => ({}), []);
  const compiled = useMemo(() => compileStyles(attributes, controls ?? noControls), [attributes, controls, noControls]);
  useHeadStyle(compiled);

  const warningKey = compiled.warnings.join('|');
  useEffect(() => {
    onWarnings?.(warningKey ? warningKey.split('|') : []);
  }, [warningKey, onWarnings]);

  // 样式挂在 head 上，组件本身不渲染 DOM
  return null;
}
