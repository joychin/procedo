import { create } from 'zustand';
import type { StoreApi, UseBoundStore } from 'zustand';
import type { DataItem, SheetContent } from '@/spec/types';
import {
  computedValues,
  fieldRulesByControl,
  initialValues,
  isEmptyValue,
  rulesOf,
  type ControlRules,
  type RuntimeValues,
} from '../../model/rules';
import { evaluateRule } from '../../model/rules';

/**
 * 可交互预览的状态：用户填的值 + 由值推出来的东西（计算规则的值、显示 / 必填 / 只读）。
 * 每次进入预览新建一个，退出预览就丢掉，不会写回设计器。
 * 每个控件只订阅自己的那一格，改一个值不会让整张表单重渲染。
 */
export interface RuntimeState {
  values: RuntimeValues;
  /** 计算规则算出来的值（按控件 key） */
  computed: RuntimeValues;
  rules: Record<string, ControlRules>;
  /** 提交时没通过的必填校验（控件 key → 标记） */
  errors: Record<string, string | undefined>;
  set: (key: string, value: unknown) => void;
  reset: () => void;
  /** 做一遍必填校验，返回是否全部通过 */
  validate: () => boolean;
}

export type RuntimeStore = UseBoundStore<StoreApi<RuntimeState>>;

/** 配了提交校验规则的控件：有值时要满足规则（控件级优先，没配时用模型字段级的校验规则） */
function verifyPasses(
  control: SheetContent['controls'][string] | undefined,
  values: RuntimeValues,
  fieldRule?: string,
): boolean {
  const raw = control?.options.verifyFormula;
  const rule = typeof raw === 'string' && raw.trim() !== '' ? raw : fieldRule;
  return typeof rule !== 'string' || rule.trim() === '' || evaluateRule(rule, values);
}

export function createRuntime(doc: SheetContent, schemaFields?: readonly DataItem[]): RuntimeStore {
  // 模型字段级规则：必填/校验按字段配置，在预览里与控件级规则合并生效
  const fieldRules = fieldRulesByControl(doc.controls, schemaFields);
  const derive = (values: RuntimeValues) => {
    const computed = computedValues(doc.controls, values);
    return { values, computed, rules: rulesOf(doc.controls, { ...values, ...computed }, fieldRules.required) };
  };
  const initial = initialValues(doc.controls);
  return create<RuntimeState>()((set, get) => ({
    ...derive(initial),
    errors: {},
    set: (key, value) =>
      set((state) => {
        const errors = { ...state.errors };
        delete errors[key];
        return { ...derive({ ...state.values, [key]: value }), errors };
      }),
    reset: () => set({ ...derive(initial), errors: {} }),
    validate: () => {
      const { rules, values, computed } = get();
      const errors: Record<string, string> = {};
      const all = { ...values, ...computed };
      for (const [key, rule] of Object.entries(rules)) {
        if (!rule.visible) continue;
        if (rule.required && isEmptyValue(all[key])) errors[key] = 'required'; // 文案由界面按语言给
        else if (!isEmptyValue(all[key]) && !verifyPasses(doc.controls[key], all, fieldRules.verify[key])) errors[key] = 'invalid';
      }
      set({ errors });
      return Object.keys(errors).length === 0;
    },
  }));
}
