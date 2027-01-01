import { DataItemType } from '@/spec/enums';
import type { DataItem } from '@/spec/types';

/**
 * 显示 / 必填 / 只读条件。与原版的条件字符串格式一致：
 *
 *   [数据项编码] 操作符 值
 *
 * 多个条件之间用 ` && `（全部满足）或 ` || `（任一满足）连接，例如：
 *
 *   [amount] 大于 1000 && [expense_type] 等于 [差旅费]
 *
 * - 操作符是中文文字（为空、不为空、等于、不等于、大于、小于、大于等于、小于等于、包含、不包含）
 * - 数值、逻辑值直接写（1000、true），文本类的值用方括号包起来
 * - 动态值是花括号里的 JSON：{"value":"today","valueType":"today"}
 */

export const OPERATORS = ['为空', '不为空', '等于', '不等于', '大于', '小于', '大于等于', '小于等于', '包含', '不包含'] as const;
export type Operator = (typeof OPERATORS)[number];

export interface Condition {
  /** 数据项编码；子表的子数据项是 `子表编码.子数据项编码` */
  code: string;
  operator: Operator;
  /** 值的原文（见文件头部的格式说明） */
  value: string;
}

export interface ConditionRule {
  /** and：全部满足；or：任一满足 */
  match: 'and' | 'or';
  conditions: Condition[];
}

const EMPTY: Operator[] = [];
const NULL_ONLY: Operator[] = ['为空', '不为空'];
const EQUAL_ONLY: Operator[] = ['等于'];
const COMPARABLE: Operator[] = ['为空', '不为空', '等于', '不等于', '大于', '小于', '大于等于', '小于等于'];
const TEXT_LIKE: Operator[] = ['为空', '不为空', '等于', '不等于', '包含', '不包含'];
const STAFF_LIKE: Operator[] = ['为空', '不为空', '包含', '不包含'];

/** 这类数据项能用的操作符（对应原版 getOperators） */
export function operatorsOf(propertyType: number | undefined): Operator[] {
  switch (propertyType) {
    case DataItemType.Number:
    case DataItemType.Date:
    case DataItemType.Time:
    case DataItemType.Formula:
      return COMPARABLE;
    case DataItemType.Logic:
      return EQUAL_ONLY;
    case DataItemType.StaffSingle:
    case DataItemType.StaffMulti:
    case DataItemType.DeptSingle:
    case DataItemType.DeptMulti:
    case DataItemType.StaffDeptMix:
      return STAFF_LIKE;
    case DataItemType.RelevanceForm:
    case DataItemType.RelevanceFormEx:
    case DataItemType.RelevanceData:
      return NULL_ONLY;
    case DataItemType.Sheet:
    case DataItemType.Attachment:
    case DataItemType.ApprovalOpinion:
    case DataItemType.Ocr:
    case DataItemType.ElectronicSign:
    case DataItemType.AI:
    case DataItemType.Button:
      return EMPTY;
    default:
      return TEXT_LIKE;
  }
}

/** 能作为条件依据的数据项：子表、附件、审批意见这类没法比较的不算 */
export function conditionable(item: Pick<DataItem, 'propertyType'>): boolean {
  return operatorsOf(item.propertyType).length > 0;
}

const SYMBOL_TO_LABEL: Record<string, Operator> = {
  '==': '等于',
  '===': '等于',
  '!=': '不等于',
  '!==': '不等于',
  '>': '大于',
  '<': '小于',
  '>=': '大于等于',
  '<=': '小于等于',
};

function normalizeOperator(text: string): Operator {
  return (SYMBOL_TO_LABEL[text] ?? text) as Operator;
}

export function emptyCondition(): Condition {
  return { code: '', operator: '等于', value: '' };
}

/** 把条件字符串拆开。认不出来的片段原样留着（code 为空、value 是原文），编辑器会提示用户删掉它。 */
export function parseConditions(expr: unknown): ConditionRule {
  const text = typeof expr === 'string' ? expr.trim() : '';
  if (!text || text === 'true' || text === 'false') return { match: 'and', conditions: [] };
  const match: ConditionRule['match'] = /\|\|/.test(text) ? 'or' : 'and';
  const parts = text
    .split(match === 'or' ? /\s*\|\|\s*/ : /\s*&&\s*/)
    .map((part) => part.trim())
    .filter(Boolean);
  const conditions = parts.map((part) => parseOne(part));
  return { match, conditions };
}

function parseOne(part: string): Condition {
  const matched = /^\[([^\]]+)\]\s*(\S+)(?:\s+([\s\S]*))?$/.exec(part);
  if (!matched) return { code: '', operator: '等于', value: part };
  let value = matched[3] ?? '';
  if (/^\[[\s\S]*\]$/.test(value)) value = value.slice(1, -1);
  const operator = normalizeOperator(matched[2]!);
  if (operator === '为空' || operator === '不为空') value = '';
  return { code: matched[1]!, operator, value };
}

/** 把条件拼回字符串。没选数据项的行会被丢掉。 */
export function formatConditions(rule: ConditionRule): string {
  return rule.conditions
    .filter((condition) => condition.code)
    .map((condition) => (condition.operator === '为空' || condition.operator === '不为空' ? `[${condition.code}] ${condition.operator}` : `[${condition.code}] ${condition.operator} ${formatValue(condition.value)}`))
    .join(rule.match === 'or' ? ' || ' : ' && ');
}

function formatValue(value: string): string {
  const text = value.trim();
  if (!text) return '';
  // 动态值、表达式、引用别的数据项：本身就是 JSON
  if (text.startsWith('{')) return text;
  // 数值、逻辑值直接写
  if (/^-?\d+(\.\d+)?$/.test(text) || text === 'true' || text === 'false') return text;
  return `[${text}]`;
}

/** 条件里引用到的数据项编码 */
export function conditionCodes(rule: ConditionRule): string[] {
  return rule.conditions.map((condition) => condition.code).filter(Boolean);
}

// ---------- 取值 ----------

export type ValueType = 'custom' | 'currentModel' | 'EXPRESSION' | 'today' | 'yesterday' | 'tomorrow' | 'dynamicRange' | 'dynamic';

export interface DynamicValue {
  value: string;
  valueType: ValueType;
}

/** 值是不是"动态值"（花括号里的 JSON） */
export function parseDynamic(value: string): DynamicValue | null {
  const text = value.trim();
  if (!text.startsWith('{')) return null;
  try {
    const parsed = JSON.parse(text) as Partial<DynamicValue>;
    return typeof parsed.value === 'string' && typeof parsed.valueType === 'string' ? { value: parsed.value, valueType: parsed.valueType as ValueType } : null;
  } catch {
    return null;
  }
}

export function formatDynamic(value: DynamicValue): string {
  return JSON.stringify({ value: value.value, valueType: value.valueType });
}

/** 日期的动态取值（原版 conditionGroup.dynamicDateRangeType） */
export const DATE_DYNAMIC_OPTIONS = ['today', 'yesterday', 'tomorrow', 'thisWeek', 'thisMonth', 'thisQuarter', 'thisYear', 'lastWeek', 'lastMonth', 'lastQuarter', 'lastYear'] as const;

const RANGE_OPTIONS = new Set<string>(['thisWeek', 'thisMonth', 'thisQuarter', 'thisYear', 'lastWeek', 'lastMonth', 'lastQuarter', 'lastYear']);

export function dateDynamicValue(kind: string): string {
  return formatDynamic({ value: kind, valueType: RANGE_OPTIONS.has(kind) ? 'dynamicRange' : (kind as ValueType) });
}

/** 一天的毫秒数 */
const DAY = 24 * 60 * 60 * 1000;

export interface DateRange {
  start: number;
  end: number;
}

/** 把日期值换算成时间范围：指定日期是当天 0 点到次日 0 点；动态值按今天推算 */
export function dateRangeOf(value: string, now: Date = new Date()): DateRange | null {
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const dynamic = parseDynamic(value);
  const today = startOfDay(now);
  if (dynamic) {
    const day = (offset: number) => ({ start: today + offset * DAY, end: today + (offset + 1) * DAY });
    const month = (offset: number) => {
      const first = new Date(now.getFullYear(), now.getMonth() + offset, 1);
      return { start: startOfDay(first), end: startOfDay(new Date(now.getFullYear(), now.getMonth() + offset + 1, 1)) };
    };
    const year = (offset: number) => ({ start: new Date(now.getFullYear() + offset, 0, 1).getTime(), end: new Date(now.getFullYear() + offset + 1, 0, 1).getTime() });
    const weekStart = new Date(today - ((now.getDay() + 6) % 7) * DAY);
    switch (dynamic.valueType) {
      case 'today':
        return day(0);
      case 'yesterday':
        return day(-1);
      case 'tomorrow':
        return day(1);
      default:
        break;
    }
    switch (dynamic.value) {
      case 'thisWeek':
        return { start: weekStart.getTime(), end: weekStart.getTime() + 7 * DAY };
      case 'lastWeek':
        return { start: weekStart.getTime() - 7 * DAY, end: weekStart.getTime() };
      case 'thisMonth':
        return month(0);
      case 'lastMonth':
        return month(-1);
      case 'thisQuarter': {
        const q = Math.floor(now.getMonth() / 3);
        return { start: new Date(now.getFullYear(), q * 3, 1).getTime(), end: new Date(now.getFullYear(), q * 3 + 3, 1).getTime() };
      }
      case 'lastQuarter': {
        const q = Math.floor(now.getMonth() / 3);
        return { start: new Date(now.getFullYear(), q * 3 - 3, 1).getTime(), end: new Date(now.getFullYear(), q * 3, 1).getTime() };
      }
      case 'thisYear':
        return year(0);
      case 'lastYear':
        return year(-1);
      default:
        return null;
    }
  }
  const time = Date.parse(value.replace(/\//g, '-'));
  if (Number.isNaN(time)) return null;
  return { start: startOfDay(new Date(time)), end: startOfDay(new Date(time)) + DAY };
}
