import { describe, expect, it, beforeEach } from 'vitest';
import { render } from '@testing-library/react';
import { createElement } from 'react';
import { FormControlType } from '@/spec/enums';
import type { FormControl } from '@/spec/types';
import { compileStyles, controlScopeSelector, CustomStyleHost, formScopeClass } from './CustomStyleHost';

const control = (key: string): FormControl => ({ key, type: FormControlType.Text, options: {} });

describe('formScopeClass', () => {
  it('由表单编码派生，且稳定', () => {
    expect(formScopeClass('sheet_abc')).toBe('cp-form-scope-sheet_abc');
    expect(formScopeClass('sheet_abc')).toBe(formScopeClass('sheet_abc'));
  });

  it('非法字符被换成连字符', () => {
    expect(formScopeClass('a b/c')).toBe('cp-form-scope-a-b-c');
  });

  it('空编码有兜底', () => {
    expect(formScopeClass('')).toBe('cp-form-scope-form');
  });
});

describe('controlScopeSelector', () => {
  it('用属性选择器定位控件', () => {
    expect(controlScopeSelector('amount')).toBe('[data-control-key="amount"]');
  });

  it('转义引号', () => {
    expect(controlScopeSelector('a"b')).toBe('[data-control-key="a\\"b"]');
  });
});

describe('compileStyles', () => {
  it('表单级 CSS 挂到表单作用域下', () => {
    const result = compileStyles({ code: 's1', customCss: '.ant-input { color: red }' }, {});
    expect(result.text).toContain('.cp-form-scope-s1 .ant-input { color: red }');
  });

  it('控件级 CSS 挂到控件作用域下', () => {
    const result = compileStyles({ code: 's1', customControlCss: { amount: '.x { color: red }' } }, { amount: control('amount') });
    expect(result.text).toContain('[data-control-key="amount"] .x { color: red }');
  });

  it('两段样式同时存在时都在', () => {
    const result = compileStyles(
      { code: 's1', customCss: '.a { x: 1 }', customControlCss: { k: '.b { y: 2 }' } },
      { k: control('k') },
    );
    expect(result.text).toContain('.cp-form-scope-s1 .a { x: 1 }');
    expect(result.text).toContain('[data-control-key="k"] .b { y: 2 }');
  });

  it('已不存在的控件的样式被跳过', () => {
    const result = compileStyles({ code: 's1', customControlCss: { gone: '.x{color:red}' } }, {});
    expect(result.text).not.toContain('[data-control-key="gone"]');
  });

  it('没有自定义样式时仍然产出主题变量（主题是基线，用户 CSS 才能覆盖它）', () => {
    const result = compileStyles({ code: 's1' }, {});
    expect(result.text).toContain('--fd-label-width: 112px');
    expect(result.text).toContain('.cp-form-scope-s1 {');
  });

  it('主题变量排在用户 CSS 之前，用户才能覆盖', () => {
    const result = compileStyles({ code: 's1', theme: { labelWidth: 140 }, customCss: '.cp-form-scope-s1 { --fd-label-width: 180px }' }, {});
    const themeAt = result.text.indexOf('--fd-label-width: 140px');
    const userAt = result.text.indexOf('--fd-label-width: 180px');
    expect(themeAt).toBeGreaterThanOrEqual(0);
    expect(userAt).toBeGreaterThan(themeAt);
  });

  it('@import 被拦下并给出提示', () => {
    const result = compileStyles({ code: 's1', customCss: '@import url("https://x.test/a.css"); .a { x: 1 }' }, {});
    expect(result.text).not.toContain('@import');
    expect(result.warnings).toContain('import');
  });

  it('提示去重', () => {
    const result = compileStyles(
      { code: 's1', customCss: '@import "a"; @import "b";', customControlCss: { k: '@import "c";' } },
      { k: control('k') },
    );
    expect(result.warnings.filter((w) => w === 'import')).toHaveLength(1);
  });

  it('样式文本里带上注释，方便在 devtools 里看出来源', () => {
    const result = compileStyles({ code: 's1', customCss: '.a{x:1}', customControlCss: { k: '.b{y:2}' } }, { k: control('k') });
    expect(result.text).toContain('表单样式');
    expect(result.text).toContain('控件 k');
  });
});


describe('CustomStyleHost 注入', () => {
  beforeEach(() => {
    document.head.querySelectorAll('style[data-cp-style-for]').forEach((node) => node.remove());
  });

  const host = (props: Parameters<typeof CustomStyleHost>[0]) => createElement(CustomStyleHost, props);
  const styleFor = (scope: string) => document.head.querySelector<HTMLStyleElement>(`style[data-cp-style-for="${scope}"]`);

  it('把样式挂到 head 上，并按作用域标识', () => {
    const { unmount } = render(host({ attributes: { code: 's1', customCss: '.a { color: red }' } }));
    expect(styleFor('s1')?.textContent).toContain('.cp-form-scope-s1 .a { color: red }');
    unmount();
  });

  it('重复挂载同一个作用域只有一份 style 标签（StrictMode 会这么干）', () => {
    const a = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    const b = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    expect(document.head.querySelectorAll('style[data-cp-style-for="s1"]')).toHaveLength(1);
    a.unmount();
    b.unmount();
  });

  it('卸载时清掉自己挂的那一份', () => {
    const { unmount } = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    expect(styleFor('s1')).not.toBeNull();
    unmount();
    expect(styleFor('s1')).toBeNull();
  });

  it('样式清空后只剩主题变量，用户规则被移除', () => {
    const r = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    expect(styleFor('s1')?.textContent).toContain('.cp-form-scope-s1 .a { x: 1 }');
    r.rerender(host({ attributes: { code: 's1', customCss: '' } }));
    expect(styleFor('s1')?.textContent).not.toContain('.a { x: 1 }');
    expect(styleFor('s1')?.textContent).toContain('--fd-label-width');
    r.unmount();
  });

  it('不同作用域互不干扰', () => {
    const a = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    const b = render(host({ attributes: { code: 's2', customCss: '.b { y: 2 }' } }));
    expect(styleFor('s1')?.textContent).toContain('.cp-form-scope-s1');
    expect(styleFor('s2')?.textContent).toContain('.cp-form-scope-s2');
    a.unmount();
    b.unmount();
  });

  it('两个使用者共用作用域时，一个卸载不会删掉另一个的样式', () => {
    const a = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    const b = render(host({ attributes: { code: 's1', customCss: '.a { x: 1 }' } }));
    a.unmount();
    // b 还在用，标签必须留着
    expect(styleFor('s1')).not.toBeNull();
    b.unmount();
    expect(styleFor('s1')).toBeNull();
  });

  it('旧实例的清理不会删掉新实例刚写入的样式（重挂载竞态）', () => {
    const old = render(host({ attributes: { code: 's1', customCss: '.old { x: 1 }' } }));
    const fresh = render(host({ attributes: { code: 's1', customCss: '.fresh { x: 2 }' } }));
    old.unmount();
    // 内容已由新实例写过，旧实例的清理不该把它删掉
    expect(styleFor('s1')?.textContent).toContain('.fresh { x: 2 }');
    fresh.unmount();
    expect(styleFor('s1')).toBeNull();
  });

  it('把告警回传给外层', () => {
    const seen: string[][] = [];
    const r = render(host({ attributes: { code: 's1', customCss: '@import "x";' }, onWarnings: (w) => seen.push(w) }));
    expect(seen.at(-1)).toContain('import');
    r.unmount();
  });
});
