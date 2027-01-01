import { FormControlType } from '@/spec/enums';
import type { DataItem, FormControl } from '@/spec/types';
import { dateRangeOf, parseConditions, parseDynamic, type Condition, type DateRange } from './conditions';

/**
 * 规则求值：给可交互预览用，把设计器里配的显示 / 必填 / 只读条件和计算规则跑起来。
 * 这是简化版求值，不是完整的运行时公式引擎。
 */

/** 取值：按数据项编码（也就是控件的 key）存 */
export type RuntimeValues = Record<string, unknown>;

export interface ControlRules {
  visible: boolean;
  required: boolean;
  readonly: boolean;
}

export function isEmptyValue(value: unknown): boolean {
  if (value == null || value === '') return true;
  if (Array.isArray(value)) return value.length === 0;
  return false;
}

// ---------- 公式 ----------

/** 公式里允许出现的字符：数据项用花括号包起来，没有别的标识符，也就访问不到任何全局对象 */
const ALLOWED_FORMULA = /^[\w\s{}().,!&|=<>"'+\-*/%?:[\]]*$/;

/** 公式求值：{code} 换成取值，剩下的是四则运算和比较 */
export function evaluateFormula(text: string, values: RuntimeValues): { ok: boolean; value?: unknown } {
  const formula = text.trim();
  if (!formula) return { ok: true, value: '' };
  if (!ALLOWED_FORMULA.test(formula)) return { ok: false };
  const refs: string[] = [];
  const expr = formula.replace(/\{([\w.]+)\}/g, (_match, code: string) => {
    refs.push(code);
    return `__v${refs.length - 1}`;
  });
  if (/\b(?!__v\d+\b)(?!(?:true|false|null)\b)[A-Za-z_]/.test(expr)) return { ok: false };
  try {
    const names = refs.map((_code, index) => `__v${index}`);
    const fn = new Function(...names, `return (${expr});`) as (...args: unknown[]) => unknown;
    // 文本框里填的数字也是字符串，参与运算前换成数值
    const argOf = (code: string): unknown => {
      const value = values[code];
      if (typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value))) return Number(value);
      return value ?? null;
    };
    return { ok: true, value: fn(...refs.map(argOf)) };
  } catch {
    return { ok: false };
  }
}

/** 控件上配的计算规则（不同控件存在不同的字段里） */
export function formulaOf(control: FormControl): string {
  const raw = control.options.computeFormula ?? control.options.shortTextStitch ?? control.options.formulaConfig;
  if (typeof raw === 'string') return raw;
  if (raw && typeof raw === 'object' && typeof (raw as { formula?: unknown }).formula === 'string') return (raw as { formula: string }).formula;
  return '';
}

// ---------- 条件 ----------

interface Operand {
  empty: boolean;
  number: number;
  text: string;
  range: DateRange | null;
  list: unknown[];
}

function operandOf(value: unknown): Operand {
  const list = Array.isArray(value) ? value : [];
  const text = Array.isArray(value) ? list.map((item) => String(item)).join(',') : value == null ? '' : typeof value === 'object' ? '' : String(value).trim();
  return {
    empty: isEmptyValue(value),
    number: typeof value === 'number' ? value : text === '' ? Number.NaN : Number(text),
    text,
    range: typeof value === 'string' && /^\d{4}-\d{2}-\d{2}/.test(value) ? dateRangeOf(value.slice(0, 10)) : null,
    list,
  };
}

/** 比较日期：按时间范围的起止比（"大于本周" = 在本周结束之后） */
function compareRange(left: DateRange | null, right: DateRange, operator: string): boolean {
  if (!left) return false;
  switch (operator) {
    case '大于':
    case '大于等于':
      return left.start >= right.end;
    case '小于':
    case '小于等于':
      return left.end <= right.start;
    case '等于':
      return left.start >= right.start && left.end <= right.end;
    case '不等于':
      return !(left.start >= right.start && left.end <= right.end);
    default:
      return false;
  }
}

function equal(left: Operand, right: Operand): boolean {
  if (!Number.isNaN(left.number) && !Number.isNaN(right.number) && left.text !== '' && right.text !== '') return left.number === right.number;
  if (left.list.length > 0) return left.list.some((item) => String(item) === right.text);
  return left.text === right.text;
}

/** 条件右值的几种形态：写死的值、动态时间、引用别的数据项、表达式 */
function rightOf(condition: Condition, values: RuntimeValues): Operand {
  const dynamic = parseDynamic(condition.value);
  if (!dynamic) return operandOf(condition.value.replace(/^\[([\s\S]*)\]$/, '$1'));
  if (dynamic.valueType === 'currentModel') return operandOf(values[dynamic.value]);
  if (dynamic.valueType === 'EXPRESSION') {
    const result = evaluateFormula(dynamic.value, values);
    return operandOf(result.ok ? result.value : '');
  }
  const range = dateRangeOf(`{"value":"${dynamic.value}","valueType":"${dynamic.valueType}"}`);
  return { empty: range === null, number: Number.NaN, text: dynamic.value, range, list: [] };
}

/** 一个条件的真假。左边没值时：为空 → 真，不为空 → 假，其余比较 → 假 */
export function evaluateCondition(condition: Condition, values: RuntimeValues): boolean {
  const left = operandOf(values[condition.code]);
  switch (condition.operator) {
    case '为空':
      return left.empty;
    case '不为空':
      return !left.empty;
    default:
      break;
  }
  if (left.empty) return false;
  const right = rightOf(condition, values);
  // 两边都是日期（或动态时间）：按时间范围比
  if (left.range && right.range) return compareRange(left.range, right.range, condition.operator);
  switch (condition.operator) {
    case '等于':
      return equal(left, right);
    case '不等于':
      return !equal(left, right);
    case '包含':
      return left.text.includes(right.text) || (right.list.length > 0 && right.list.some((item) => left.list.some((mine) => String(mine) === String(item))));
    case '不包含':
      return !(left.text.includes(right.text) || (right.list.length > 0 && right.list.some((item) => left.list.some((mine) => String(mine) === String(item)))));
    default:
      break;
  }
  if (Number.isNaN(left.number) || Number.isNaN(right.number)) {
    const order = left.text.localeCompare(right.text);
    switch (condition.operator) {
      case '大于':
        return order > 0;
      case '小于':
        return order < 0;
      case '大于等于':
        return order >= 0;
      case '小于等于':
        return order <= 0;
      default:
        return false;
    }
  }
  switch (condition.operator) {
    case '大于':
      return left.number > right.number;
    case '小于':
      return left.number < right.number;
    case '大于等于':
      return left.number >= right.number;
    case '小于等于':
      return left.number <= right.number;
    default:
      return false;
  }
}

/**
 * 一条规则字符串的真假。空串表示"没配"：调用方自己决定默认是真是假
 * （显示条件没配 = 显示，必填没配 = 不必填）。
 */
export function evaluateRule(expr: unknown, values: RuntimeValues): boolean {
  const text = typeof expr === 'string' ? expr.trim() : '';
  if (!text) return false;
  if (text === 'true') return true;
  if (text === 'false') return false;
  const rule = parseConditions(text);
  if (rule.conditions.length === 0) return false;
  return rule.match === 'or' ? rule.conditions.some((condition) => evaluateCondition(condition, values)) : rule.conditions.every((condition) => evaluateCondition(condition, values));
}

/** 只读：原版有两种写法，一个开关（readonlyFormula）或一个条件（readonlyCondition） */
export function isReadonly(control: FormControl, values: RuntimeValues): boolean {
  const flag = control.options.readonlyFormula;
  if (flag === true || flag === 'true') return true;
  return evaluateRule(control.options.readonlyCondition, values);
}

// ---------- 默认值 ----------

const pad2 = (n: number) => String(n).padStart(2, '0');

/** 日期默认值的 current：日期控件给日期，时间控件给时间 */
function currentDate(control: FormControl): string {
  const now = new Date();
  if (control.type === FormControlType.Time) return `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
}

/** 控件的初始值：来自配置的 defaultValue（none = 空） */
export function initialValueOf(control: FormControl): unknown {
  const raw = control.options.defaultValue;
  if (raw == null || raw === '' || raw === 'none') return undefined;
  if (raw === 'current') return currentDate(control);
  if (typeof raw === 'boolean' || typeof raw === 'number' || Array.isArray(raw)) return raw;
  const text = String(raw);
  if (text === 'true' || text === 'false') return text === 'true';
  return text;
}

/** 给文档里每个控件取初始值 */
export function initialValues(controls: Record<string, FormControl>): RuntimeValues {
  const values: RuntimeValues = {};
  for (const control of Object.values(controls)) {
    const value = initialValueOf(control);
    if (value !== undefined) values[control.key] = value;
  }
  return values;
}

/** 带计算规则的控件的值。算两遍，让"引用了别的计算结果"的公式也能拿到值 */
export function computedValues(controls: Record<string, FormControl>, values: RuntimeValues): RuntimeValues {
  const computed: RuntimeValues = {};
  for (let pass = 0; pass < 2; pass++) {
    const merged = { ...values, ...computed };
    for (const control of Object.values(controls)) {
      const formula = formulaOf(control);
      if (!formula) continue;
      const result = evaluateFormula(formula, merged);
      computed[control.key] = result.ok ? (result.value ?? '') : '';
    }
  }
  return computed;
}

/** 没配规则（空串）和"不是一串规则"的旧数据都算没配 */
function hasRule(expr: unknown): expr is string {
  return typeof expr === 'string' && expr.trim() !== '';
}

/**
 * 模型字段级规则按控件 key 索引（模型驱动批）：控件绑了字段（dataItemName 优先，
 * 否则控件 key）就取字段上的 requiredFormula / verifyFormula 条件串——模型上配一次，
 * 所有用这个字段的表单在预览里同样生效。
 */
export function fieldRulesByControl(
  controls: Record<string, FormControl>,
  fields: readonly DataItem[] | undefined,
): { required: Record<string, string>; verify: Record<string, string> } {
  const required: Record<string, string> = {};
  const verify: Record<string, string> = {};
  if (!fields || fields.length === 0) return { required, verify };
  const byCode = new Map(fields.map((field) => [field.code, field]));
  for (const control of Object.values(controls)) {
    const bound =
      typeof control.options.dataItemName === 'string' && control.options.dataItemName
        ? control.options.dataItemName
        : control.key;
    const field = byCode.get(bound);
    if (!field) continue;
    if (typeof field.requiredFormula === 'string' && field.requiredFormula.trim()) {
      required[control.key] = field.requiredFormula;
    }
    if (typeof field.verifyFormula === 'string' && field.verifyFormula.trim()) {
      verify[control.key] = field.verifyFormula;
    }
  }
  return { required, verify };
}

/** 每个控件的显示 / 必填 / 只读。fieldRequired（可选）：字段级必填条件串，与控件级取或 */
export function rulesOf(
  controls: Record<string, FormControl>,
  values: RuntimeValues,
  fieldRequired?: Record<string, string>,
): Record<string, ControlRules> {
  const rules: Record<string, ControlRules> = {};
  for (const control of Object.values(controls)) {
    const display = control.options.displayFormula;
    const ownRequired = hasRule(control.options.requiredFormula) && evaluateRule(control.options.requiredFormula, values);
    const fieldFormula = fieldRequired?.[control.key];
    const fieldRequiredHit = hasRule(fieldFormula) && evaluateRule(fieldFormula, values);
    rules[control.key] = {
      visible: control.options.visible === false ? false : hasRule(display) ? evaluateRule(display, values) : true,
      required: ownRequired || fieldRequiredHit,
      readonly: isReadonly(control, values),
    };
  }
  return rules;
}
