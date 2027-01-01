/**
 * 用户自定义 CSS 的作用域改写。
 *
 * 用户写的是"像改自己页面一样"的 CSS，可能包含 `body`、`*`、`.ant-input` 这类宽泛选择器；
 * 直接把 `<style>` 塞进页面会把整个设计器（包括属性面板、左侧控件面板）一起改掉。
 * 所以注入前把每个选择器都改写到当前表单的根节点下，例如：
 *
 *   .ant-input { color: red }   →   .cp-scope-1 .ant-input { color: red }
 *   body .x { color: red }      →   .cp-scope-1 .x { color: red }
 *   :root { --x: 1 }            →   .cp-scope-1 { --x: 1 }
 *   .a, .b:hover { ... }        →   .cp-scope-1 .a, .cp-scope-1 .b:hover { ... }
 *
 * 改写是在字符层面做的，不用完整 CSS parser：CSS 的错误恢复规则本身就允许这样近似——
 * 遇到规则块就进块内改写选择器，`url(...)`、字符串、注释里的内容不动。
 * 这样既没有依赖，也不会因为用户写错一个字符就把整段样式吞掉（浏览器同样会尽量恢复）。
 *
 * 改写不了的（无可挽回的语法错误）保留原文；`@import` 一律删除，避免从别的站点拉样式。
 */

/** 改写结果：CSS 文本 + 需要暴露给用户的告警 */
export interface ScopeResult {
  css: string;
  warnings: string[];
}

/** 不进入块内改写的 at 规则：它们里面是 keyframe 选择器 / 描述符，不能加作用域前缀 */
const RAW_AT_RULE = /^@(-[a-z]+-)?(keyframes|font-face|page|charset|namespace|font-feature-values|counter-style|property)\b/i;

/** 选择器里"作用域根"的几种写法：换成前缀本身 */
const ROOT_SELECTORS = new Set([':root', 'html', 'body', ':host']);

/**
 * 跳到当前字符串里"下一层"的第一个边界：`{`、`}`、`;`。
 * 跳过注释、字符串、圆括号和方括号里的内容（`:not(.a)` 里的括号不参与判断）。
 */
function scanUntil(text: string, start: number): { at: number; char: string } {
  let depth = 0;
  let i = start;
  while (i < text.length) {
    const ch = text[i]!;
    if (ch === '"' || ch === "'") {
      i = skipString(text, i);
      continue;
    }
    if (ch === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2);
      i = end < 0 ? text.length : end + 2;
      continue;
    }
    if (ch === '(' || ch === '[') {
      depth++;
      i++;
      continue;
    }
    if (ch === ')' || ch === ']') {
      depth = Math.max(0, depth - 1);
      i++;
      continue;
    }
    if (depth === 0 && (ch === '{' || ch === '}' || ch === ';')) return { at: i, char: ch };
    i++;
  }
  return { at: text.length, char: '' };
}

/** 从引号处跳到闭合引号之后（处理转义） */
function skipString(text: string, start: number): number {
  const quote = text[start]!;
  let i = start + 1;
  while (i < text.length) {
    if (text[i] === '\\') {
      i += 2;
      continue;
    }
    if (text[i] === quote) return i + 1;
    i++;
  }
  return text.length;
}

/** 把一段选择器列表改写到 scope 下。comma 分隔、逐个改写 */
export function scopeSelectorList(selectorText: string, scope: string, parent: string | null = null): string {
  const parts = splitTopLevel(selectorText, ',');
  const out: string[] = [];
  for (const raw of parts) {
    const selector = raw.trim();
    if (!selector) continue;
    out.push(parent ? scopeNested(selector, parent) : scopeOne(selector, scope));
  }
  return out.join(', ');
}

/**
 * 嵌套规则里的选择器：`&` 换成父选择器，裸选择器按后代处理。
 * 父选择器此刻已经是加了前缀的，所以这里不再碰 scope。
 */
function scopeNested(selector: string, parent: string): string {
  const compact = selector.replace(/\s+/g, ' ').trim();
  if (!compact) return parent;
  if (compact.includes('&')) return compact.split('&').join(parent);
  // 以组合符开头的（> .x）直接接父选择器，其余是后代
  return /^[>+~]/.test(compact) ? `${parent} ${compact}` : `${parent} ${compact}`;
}

/** 按顶层分隔符切分（忽略括号、字符串、注释里的分隔符） */
export function splitTopLevel(text: string, separator: string): string[] {
  const parts: string[] = [];
  let start = 0;
  let depth = 0;
  let i = 0;
  while (i < text.length) {
    const ch = text[i]!;
    if (ch === '"' || ch === "'") {
      i = skipString(text, i);
      continue;
    }
    if (ch === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2);
      i = end < 0 ? text.length : end + 2;
      continue;
    }
    if (ch === '(' || ch === '[') depth++;
    else if (ch === ')' || ch === ']') depth = Math.max(0, depth - 1);
    else if (depth === 0 && ch === separator) {
      parts.push(text.slice(start, i));
      start = i + 1;
    }
    i++;
  }
  parts.push(text.slice(start));
  return parts;
}

function scopeOne(selector: string, scope: string): string {
  const compact = selector.replace(/\s+/g, ' ').trim();
  if (!compact) return scope;
  if (ROOT_SELECTORS.has(compact.toLowerCase())) return scope;
  // body / html / :root 开头的：把这一节换成作用域本身，其余部分保留。
  // 要紧的是原文里 body 和后面的东西之间有没有空白：没有空白是"同一个元素"（body.dark），
  // 有空白是"后代"（body .x）。先看紧凑版的判断会丢掉这个信息，所以按位置从原串里取。
  const rootAt = /^(?::root|html|body)/i.exec(compact);
  if (rootAt) {
    const afterRoot = compact.slice(rootAt[0].length);
    const attached = afterRoot !== '' && !/^\s/.test(afterRoot);
    const rest = afterRoot.trim();
    if (!rest) return scope;
    if (attached) return `${scope}${rest}`;
    // 后代关系：`>` / `+` / `~` 原样接在后面，其余按后代选择器
    return /^[>+~]/.test(rest) ? `${scope} ${rest}` : scopeOne(rest, scope);
  }
  // 其余选择器一律作为作用域的后代
  return `${scope} ${compact}`;
}

/**
 * 改写整段 CSS。
 *
 * `parent` 是当前所在的嵌套选择器（原生 CSS nesting）：外层规则的选择器在这里传下去，
 * 里层遇到 `&` 或裸选择器时展开成"父选择器 + 里层选择器"。展开是必须的——
 * 把 `&` 原样留在改写后的 `.scope .card { & .title {...} }` 里，浏览器虽然仍能匹配，
 * 但里层已经拿不到前缀语义；更麻烦的是 `.card { .title {...} }` 这种不带 `&` 的写法
 * 会被改成 `.scope .card { .scope .title {...} }`，`.scope` 被要求同时是祖先和后代，
 * 规则直接死掉。所以宁可在这里展平成传统写法。
 *
 * `@keyframes` 的名字按作用域重命名：CSS 里 keyframes 是全局的，两个控件都定义 `spin`
 * 会互相覆盖；重命名之后再同步改写 `animation` / `animation-name` 里引用的名字。
 *
 * @param css 用户写的 CSS
 * @param scope 作用域类选择器，如 `.cp-scope-x1`
 */
export function scopeCss(css: string, scope: string): ScopeResult {
  const warnings: string[] = [];
  const out: string[] = [];
  const keyframeRenames = new Map<string, string>();
  const suffix = scope.replace(/[^A-Za-z0-9_-]/g, '-');

  const walk = (text: string, depth: number, parent: string | null): void => {
    let at = 0;
    while (at < text.length) {
      at = skipTrivia(text, at);
      if (at >= text.length) return;
      const boundary = scanUntil(text, at);
      const head = text.slice(at, boundary.at).trim();
      if (boundary.char === '') {
        // 结尾的零散文本（比如被截断的规则）：原样保留，让浏览器自己恢复
        if (head) out.push(`${indent(depth)}${head}`);
        return;
      }
      if (boundary.char === '}') {
        // 多出来的右括号：跳过
        at = boundary.at + 1;
        continue;
      }
      if (boundary.char === ';') {
        at = boundary.at + 1;
        // `@import url(...)`：不从外部站点拉资源
        if (/^@import\b/i.test(head)) {
          warnings.push('@import');
          continue;
        }
        // @charset 之类没有块的 at 规则
        if (head.startsWith('@')) out.push(`${indent(depth)}${head};`);
        else if (head) warnings.push(head);
        continue;
      }
      // `{`：找出配对的 `}`
      const bodyStart = boundary.at + 1;
      const bodyEnd = findBlockEnd(text, bodyStart);
      const closed = bodyEnd < text.length;
      const body = text.slice(bodyStart, bodyEnd);
      at = closed ? bodyEnd + 1 : text.length;

      if (head.startsWith('@')) {
        // @keyframes：名字加作用域后缀，里面是 keyframe 选择器，不动
        const keyframes = /^@(-[a-z]+-)?keyframes\s+([^\s{]+)/i.exec(head);
        if (keyframes) {
          const original = keyframes[2]!;
          const renamed = `${original}__${suffix}`;
          keyframeRenames.set(original, renamed);
          out.push(`${indent(depth)}@keyframes ${renamed} {${body}${closed ? '}' : ''}`);
          continue;
        }
        if (RAW_AT_RULE.test(head)) {
          out.push(`${indent(depth)}${head} {${body}${closed ? '}' : ''}`);
          continue;
        }
        // @media / @supports / @layer 和未知 at 规则都按分组处理：
        // 宁可继续往里改写，也不要把用户的样式整段丢掉
        out.push(`${indent(depth)}${head} {`);
        walk(body, depth + 1, parent);
        if (closed) out.push(`${indent(depth)}}`);
        continue;
      }

      const scoped = scopeSelectorList(head, scope, parent);
      if (!closed) {
        // 没闭合的规则（用户正写到一半）：只补前缀，括号留给浏览器自己恢复
        out.push(`${indent(depth)}${scoped} {${body}`);
        continue;
      }
      // 这一块里如果还有嵌套规则，就递归展平；否则就是一条普通声明块
      if (hasNestedBlock(body)) {
        out.push(`${indent(depth)}${scoped} {`);
        walk(body, depth + 1, scoped);
        out.push(`${indent(depth)}}`);
      } else {
        out.push(`${indent(depth)}${scoped} {${body}}`);
      }
    }
  };
  walk(css, 0, null);
  const text = out.filter((chunk) => chunk !== '').join('\n');
  return { css: rewriteAnimationNames(text, keyframeRenames), warnings: dedupe(warnings) };
}

/**
 * 块里有没有嵌套规则。
 * 不能只看第一个边界：`.card { color: red; & .title { ... } }` 先遇到的 `;` 是声明，
 * 后面的 `{` 才是嵌套块。跳过声明（到 `;` 为止）继续往后找，遇到 `{` 才算有嵌套。
 */
function hasNestedBlock(body: string): boolean {
  let at = 0;
  while (at < body.length) {
    at = skipTrivia(body, at);
    if (at >= body.length) return false;
    const found = scanUntil(body, at);
    if (found.char === '{') return true;
    // 遇到 `}` 说明块结束了；`;` 是声明，跳过继续看
    if (found.char === '' || found.char === '}') return false;
    at = found.at + 1;
  }
  return false;
}

/** 把 animation / animation-name 里引用的 keyframes 名字换成重命名后的 */
function rewriteAnimationNames(css: string, renames: Map<string, string>): string {
  if (renames.size === 0) return css;
  return css.replace(/(animation(?:-name)?\s*:\s*)([^;}]+)/gi, (_match, prefix: string, value: string) => {
    const next = value
      .split(',')
      .map((part) => {
        const trimmed = part.trim();
        // 简写里名字是那个不是时间/曲线的词；逐个 token 换，只换命中的名字
        return trimmed
          .split(/\s+/)
          .map((token) => renames.get(token) ?? token)
          .join(' ');
      })
      .join(', ');
    return `${prefix}${next}`;
  });
}

function indent(depth: number): string {
  return '  '.repeat(depth);
}

function dedupe(list: string[]): string[] {
  return [...new Set(list)];
}

/** 跳过空白与注释，返回跳过后的位置 */
function skipTrivia(text: string, start: number): number {
  let at = start;
  for (;;) {
    const ch = text[at];
    if (ch === ' ' || ch === '\t' || ch === '\n' || ch === '\r') {
      at++;
      continue;
    }
    if (ch === '/' && text[at + 1] === '*') {
      const end = text.indexOf('*/', at + 2);
      at = end < 0 ? text.length : end + 2;
      continue;
    }
    return at;
  }
}

/** 从 `{` 之后找到配对的 `}`（跳过字符串、注释、嵌套块） */
function findBlockEnd(text: string, start: number): number {
  let depth = 1;
  let i = start;
  while (i < text.length) {
    const ch = text[i]!;
    if (ch === '"' || ch === "'") {
      i = skipString(text, i);
      continue;
    }
    if (ch === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2);
      i = end < 0 ? text.length : end + 2;
      continue;
    }
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return i;
    }
    i++;
  }
  return text.length;
}

/**
 * 静态检查用户 CSS 里明显危险的东西。不做净化（CSS 本身跑不了 JS），
 * 只拦"从外部加载资源"和旧 IE 的 expression，给用户一个清楚的提示。
 */
export function reviewCss(css: string): string[] {
  const problems: string[] = [];
  if (/@import\b/i.test(css)) problems.push('import');
  if (/expression\s*\(/i.test(css)) problems.push('expression');
  if (/javascript\s*:/i.test(css)) problems.push('javascript-url');
  if (/<\/style/i.test(css)) problems.push('style-tag');
  return problems;
}

export const REVIEW_MESSAGES: Record<string, string> = {
  import: '@import 会被忽略：表单样式不能从外部站点加载资源',
  expression: 'expression() 会被忽略：它只能在旧版 IE 里生效',
  'javascript-url': 'javascript: 地址会被忽略',
  'style-tag': '文本里的 </style> 会被转义，避免破坏页面',
};
