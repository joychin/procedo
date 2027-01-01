import { describe, expect, it } from 'vitest';
import { reviewCss, scopeCss, scopeSelectorList, splitTopLevel } from './scopeCss';

const S = '.cp-scope';

describe('splitTopLevel', () => {
  it('按顶层逗号切分', () => {
    expect(splitTopLevel('.a, .b', ',')).toEqual(['.a', ' .b']);
  });

  it('忽略括号里的逗号', () => {
    expect(splitTopLevel(':is(.a, .b), .c', ',')).toEqual([':is(.a, .b)', ' .c']);
  });

  it('忽略字符串和注释里的逗号', () => {
    expect(splitTopLevel('[title="a,b"], /* x,y */ .c', ',')).toEqual(['[title="a,b"]', ' /* x,y */ .c']);
  });
});

describe('scopeSelectorList', () => {
  it('给每个选择器加前缀', () => {
    expect(scopeSelectorList('.ant-input, .ant-select', S)).toBe(`${S} .ant-input, ${S} .ant-select`);
  });

  it('把 :root / html / body 换成作用域本身', () => {
    expect(scopeSelectorList(':root', S)).toBe(S);
    expect(scopeSelectorList('body', S)).toBe(S);
    expect(scopeSelectorList('html', S)).toBe(S);
  });

  it('body 作为后代前缀时去掉它', () => {
    expect(scopeSelectorList('body .fd-field', S)).toBe(`${S} .fd-field`);
    expect(scopeSelectorList('body > div', S)).toBe(`${S} > div`);
  });

  it('body.x 保留类名', () => {
    expect(scopeSelectorList('body.dark .x', S)).toBe(`${S}.dark .x`);
  });

  it('保留伪元素和伪类', () => {
    expect(scopeSelectorList('.fd-field__label::before', S)).toBe(`${S} .fd-field__label::before`);
  });

  it('id 与属性选择器也能加前缀', () => {
    expect(scopeSelectorList('#main [data-x="1"]', S)).toBe(`${S} #main [data-x="1"]`);
  });

  it('丢掉空片段', () => {
    expect(scopeSelectorList('.a, , .b', S)).toBe(`${S} .a, ${S} .b`);
  });
});

describe('scopeCss', () => {
  it('改写普通规则', () => {
    const { css } = scopeCss('.ant-input { color: red; }', S);
    expect(css).toBe(`${S} .ant-input { color: red; }`);
  });

  it('归属到 body 的规则落在作用域上', () => {
    const { css } = scopeCss('body { background: #f5f5f5 }', S);
    expect(css).toBe(`${S} { background: #f5f5f5 }`);
  });

  it('递归改写 @media 里的规则', () => {
    const { css } = scopeCss('@media (max-width: 600px) { .a { color: red } }', S);
    expect(css).toBe(`@media (max-width: 600px) {\n  ${S} .a { color: red }\n}`);
  });

  it('@keyframes 内部不加前缀', () => {
    const { css } = scopeCss('@keyframes fade { from { opacity: 0 } to { opacity: 1 } }', S);
    expect(css).toContain('from { opacity: 0 }');
    expect(css).not.toContain(`${S} from`);
  });

  it('@font-face 原样保留', () => {
    const { css } = scopeCss('@font-face { font-family: X; src: url(x.woff2) }', S);
    expect(css).toBe('@font-face { font-family: X; src: url(x.woff2) }');
  });

  it('@import 被删除并告警', () => {
    const { css, warnings } = scopeCss('@import url("https://evil.test/a.css"); .a { color: red }', S);
    expect(css).not.toContain('@import');
    expect(css).toBe(`${S} .a { color: red }`);
    expect(warnings).toContain('@import');
  });

  it('字符串和注释里的花括号不算块', () => {
    const { css } = scopeCss('.a::after { content: "}"; /* { */ color: red }', S);
    expect(css).toBe(`${S} .a::after { content: "}"; /* { */ color: red }`);
  });

  it('url() 里的内容不动', () => {
    const { css } = scopeCss('.a { background: url(https://x.test/a.png?a=1,b=2) }', S);
    expect(css).toBe(`${S} .a { background: url(https://x.test/a.png?a=1,b=2) }`);
  });

  it('不完整的规则原样留下，让浏览器自己恢复', () => {
    const { css } = scopeCss('.a { color: red', S);
    expect(css).toBe(`${S} .a { color: red`);
  });

  it('多层嵌套分组', () => {
    const { css } = scopeCss('@supports (display: grid) { @media print { .a { color: red } } }', S);
    expect(css).toContain(`${S} .a { color: red }`);
  });

  it('空输入返回空', () => {
    expect(scopeCss('', S).css).toBe('');
    expect(scopeCss('   \n ', S).css).toBe('');
  });

  it('多个规则顺序保持', () => {
    const { css } = scopeCss('.a { x: 1 } .b { y: 2 }', S);
    expect(css.split('\n')).toEqual([`${S} .a { x: 1 }`, `${S} .b { y: 2 }`]);
  });
});

describe('scopeCss 嵌套展开', () => {
  it('& 换成父选择器', () => {
    const { css } = scopeCss('.card { color: red; & .title { color: blue } }', S);
    expect(css).toContain(`${S} .card .title { color: blue }`);
    expect(css).not.toContain('&');
  });

  it('& 作为后缀（BEM 写法）', () => {
    const { css } = scopeCss('.btn { &__icon { color: red } }', S);
    expect(css).toContain(`${S} .btn__icon { color: red }`);
  });

  it('不带 & 的裸嵌套选择器按后代展开（不能出现两个前缀）', () => {
    const { css } = scopeCss('.card { .title { color: red } }', S);
    expect(css).toContain(`${S} .card .title { color: red }`);
    expect(css).not.toContain(`${S} .card { .title`);
  });

  it('多层嵌套', () => {
    const { css } = scopeCss('.a { .b { .c { color: red } } }', S);
    expect(css).toContain(`${S} .a .b .c { color: red }`);
  });

  it('@media 里的嵌套照样展开', () => {
    const { css } = scopeCss('@media print { .a { & .b { color: red } } }', S);
    expect(css).toContain(`${S} .a .b { color: red }`);
  });
});

describe('scopeCss keyframes 重命名', () => {
  it('@keyframes 名字加上作用域后缀', () => {
    const { css } = scopeCss('@keyframes spin { from { opacity: 0 } to { opacity: 1 } }', S);
    expect(css).toContain('@keyframes spin__');
    expect(css).not.toContain('@keyframes spin {');
  });

  it('animation 简写里引用的名字跟着改', () => {
    const { css } = scopeCss('@keyframes spin { to { opacity: 1 } } .a { animation: spin 1s linear; }', S);
    expect(css).toMatch(/animation: spin__\S+ 1s linear/);
  });

  it('animation-name 也跟着改', () => {
    const { css } = scopeCss('@keyframes fade { to { opacity: 1 } } .a { animation-name: fade; }', S);
    expect(css).toMatch(/animation-name: fade__\S+/);
  });

  it('多个动画名（逗号分隔）都改', () => {
    const { css } = scopeCss('@keyframes a1 { to { opacity: 1 } } @keyframes a2 { to { opacity: 1 } } .x { animation: a1 1s, a2 2s; }', S);
    expect(css).toMatch(/a1__\S+ 1s, a2__\S+ 2s/);
  });

  it('不同作用域下同名动画不会撞（名字带作用域）', () => {
    const css = '@keyframes spin { to { opacity: 1 } }';
    const a = scopeCss(css, '.scope-a').css;
    const b = scopeCss(css, '.scope-b').css;
    expect(a).not.toBe(b);
  });
});

describe('reviewCss', () => {
  it('识别 @import', () => {
    expect(reviewCss('@import "x.css";')).toContain('import');
  });

  it('识别 expression 与 javascript 地址', () => {
    expect(reviewCss('.a { width: expression(1) }')).toContain('expression');
    expect(reviewCss('.a { background: javascript:alert(1) }')).toContain('javascript-url');
  });

  it('识别 </style>', () => {
    expect(reviewCss('.a { content: "</style><script>" }')).toContain('style-tag');
  });

  it('正常 CSS 没有问题', () => {
    expect(reviewCss('.a { color: red }')).toEqual([]);
  });
});
