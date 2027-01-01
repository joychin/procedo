import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Alert, Button, Checkbox, DatePicker, Input, InputNumber, Radio, Select, Space } from 'antd';
import dayjs from 'dayjs';
import { useMemo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useTf } from '@/app/i18nUtils';
import { DataItemType } from '@/spec/enums';
import type { DataItem } from '@/spec/types';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { useEditorContext } from './context';
import {
  conditionable,
  DATE_DYNAMIC_OPTIONS,
  dateDynamicValue,
  emptyCondition,
  formatConditions,
  formatDynamic,
  operatorsOf,
  parseConditions,
  parseDynamic,
  type Condition,
  type ConditionRule,
  type Operator,
} from '../model/conditions';

type Kind = 'show' | 'required' | 'readonly';
type Mode = 'always' | 'never' | 'condition' | '';
type ValueKind = 'custom' | 'currentModel' | 'EXPRESSION' | 'dynamic';

const I18N = 'shell.designer.condition';
const DATE_TYPES: readonly number[] = [DataItemType.Date, DataItemType.Time];
const NUMBER_TYPES: readonly number[] = [DataItemType.Number, DataItemType.Formula];

/** 一行条件是否填完整了（为空 / 不为空不需要值） */
function isComplete(condition: Condition, item: DataItem | undefined): boolean {
  if (!condition.code || !item) return false;
  if (condition.operator === '为空' || condition.operator === '不为空') return true;
  return condition.value.trim() !== '';
}

/** 日期动态取值的文字（原版 conditionGroup.valueType / dynamicDateRangeType），找不到就显示取值本身 */
function useDateLabel() {
  const tf = useTf();
  const base = 'procedo.form.renderer.conditionGroup';
  const ranges = new Set<string>(['thisWeek', 'thisMonth', 'thisQuarter', 'thisYear', 'lastWeek', 'lastMonth', 'lastQuarter', 'lastYear']);
  return (option: string) => {
    const key = `${base}.${ranges.has(option) ? 'dynamicDateRangeType' : 'valueType'}.${option}`;
    const text = tf(key);
    return text === key ? option : text;
  };
}

/**
 * 显示 / 必填 / 只读条件（原版的 showRule / requiredCondition / readonlyCondition 弹窗）。
 * 一行一个"[数据项] [操作符] [值]"，多行之间是"全部满足"或"任一满足"。
 * 必填和只读还可以选"始终……"，写回的是 true / false。
 */
export const ConditionEditor: ModalEditorComponent = ({ values, commit, fieldKey }) => {
  const { t } = useTranslation();
  const { dataItems } = useEditorContext();
  const field = fieldKey ?? 'displayFormula';
  const kind: Kind = field === 'requiredFormula' ? 'required' : field === 'readonlyCondition' ? 'readonly' : 'show';

  const initialText = typeof values[field] === 'string' ? (values[field] as string) : '';
  const [mode, setMode] = useState<Mode>(() => (initialText === 'true' ? 'always' : initialText === 'false' ? 'never' : initialText ? 'condition' : ''));
  const [rule, setRule] = useState<ConditionRule>(() => parseConditions(initialText));
  const [hiddenEmpty, setHiddenEmpty] = useState<boolean>(values.displayFormulaHiddenEmpty === true || values.displayFormulaHiddenEmpty === 'true');

  const items = useMemo(() => dataItems.filter(conditionable), [dataItems]);
  const byCode = useMemo(() => new Map(dataItems.map((item) => [item.code, item])), [dataItems]);
  // 子表的子数据项在条件里写成 "子表.子数据项"
  const itemOf = (code: string) => byCode.get(code.slice(code.lastIndexOf('.') + 1));

  // 没填完整的行不算数（写回时丢掉），但留在界面上让用户接着填。
  // 显示条件没有"始终显示"的开关：有完整的条件就是"满足条件时显示"，一条都没有就是始终显示
  const textOf = (nextMode: Mode, nextRule: ConditionRule) =>
    nextMode === 'always'
      ? 'true'
      : nextMode === 'never'
        ? 'false'
        : nextMode === 'condition' || kind === 'show'
          ? formatConditions({ ...nextRule, conditions: nextRule.conditions.filter((condition) => isComplete(condition, itemOf(condition.code))) })
          : '';

  const write = (nextMode: Mode, nextRule: ConditionRule, nextHidden = hiddenEmpty) => {
    setMode(nextMode);
    setRule(nextRule);
    setHiddenEmpty(nextHidden);
    commit({ [field]: textOf(nextMode, nextRule), ...(kind === 'show' ? { displayFormulaHiddenEmpty: nextHidden } : {}) });
  };

  const update = (index: number, patch: Partial<Condition>) =>
    write(mode, { ...rule, conditions: rule.conditions.map((condition, i) => (i === index ? { ...condition, ...patch } : condition)) });
  const remove = (index: number) => write(mode, { ...rule, conditions: rule.conditions.filter((_, i) => i !== index) });

  const hasIncomplete = rule.conditions.some((condition) => !isComplete(condition, itemOf(condition.code)));
  const showList = kind === 'show' || mode === 'condition';

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      {kind !== 'show' && (
        <Radio.Group
          value={mode}
          options={
            kind === 'required'
              ? [
                  { value: 'always', label: t(`${I18N}.alwaysRequired`) },
                  { value: 'never', label: t(`${I18N}.neverRequired`) },
                  { value: 'condition', label: t(`${I18N}.requiredWhen`) },
                ]
              : [
                  { value: 'always', label: t(`${I18N}.alwaysReadonly`) },
                  { value: 'never', label: t(`${I18N}.alwaysEditable`) },
                  { value: 'condition', label: t(`${I18N}.readonlyWhen`) },
                ]
          }
          onChange={(e) => {
            // 切到"满足条件时"：还没有条件就先给一行空的
            const next = e.target.value as Mode;
            write(next, next === 'condition' && rule.conditions.length === 0 ? { match: 'and', conditions: [emptyCondition()] } : rule);
          }}
        />
      )}

      {showList && (
        <>
          <div className="fd-editor-label fd-condition__head">
            <span>{kind === 'show' ? t(`${I18N}.showWhen`) : t(`${I18N}.meet`)}</span>
            <Radio.Group
              size="small"
              value={rule.match}
              options={[
                { value: 'and', label: t(`${I18N}.matchAll`) },
                { value: 'or', label: t(`${I18N}.matchAny`) },
              ]}
              onChange={(e) => write(mode, { ...rule, match: e.target.value })}
            />
          </div>
          {rule.conditions.length === 0 && <div className="fd-condition__empty">{t(`${I18N}.noConditions`)}</div>}
          {rule.conditions.map((condition, index) => {
            const item = itemOf(condition.code);
            const operators = operatorsOf(item?.propertyType);
            const missing = !isComplete(condition, item);
            return (
              <div key={index} className="fd-condition__row">
                <Select
                  size="small"
                  showSearch
                  optionFilterProp="label"
                  className="fd-condition__item"
                  placeholder={t(`${I18N}.pickItem`)}
                  value={condition.code || null}
                  options={items.map((entry) => ({ value: entry.code, label: `${entry.name} (${entry.code})` }))}
                  status={missing && !condition.code ? 'error' : undefined}
                  onChange={(code: string | null) => {
                    // 换了数据项，操作符要跟着换成熟悉的一套；原来的操作符还可用就保留
                    const nextOperators = operatorsOf(itemOf(code ?? '')?.propertyType);
                    const operator = nextOperators.includes(condition.operator) ? condition.operator : nextOperators[0];
                    update(index, { code: code ?? '', operator: (operator ?? '等于') as Operator, value: operator === condition.operator ? condition.value : '' });
                  }}
                />
                <Select
                  size="small"
                  className="fd-condition__op"
                  disabled={!item}
                  value={condition.operator}
                  options={operators.map((op) => ({ value: op, label: op }))}
                  onChange={(operator: Operator) => update(index, { operator, value: operator === '为空' || operator === '不为空' ? '' : condition.value })}
                />
                <ValueInput condition={condition} item={item} items={items} invalid={missing} onChange={(value) => update(index, { value })} />
                <Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => remove(index)} />
              </div>
            );
          })}
          <Button size="small" type="dashed" icon={<PlusOutlined />} onClick={() => write(mode, { ...rule, conditions: [...rule.conditions, emptyCondition()] })}>
            {t(`${I18N}.add`)}
          </Button>
          {hasIncomplete && <Alert type="warning" showIcon message={t(`${I18N}.incomplete`)} />}
          {kind === 'show' && rule.conditions.length > 0 && (
            <Checkbox checked={hiddenEmpty} onChange={(e) => write(mode, rule, e.target.checked)}>
              {t(`${I18N}.hiddenEmpty`)}
            </Checkbox>
          )}
        </>
      )}
      {kind !== 'show' && mode !== 'condition' && <div className="fd-condition__empty">{t(`${I18N}.noConditionsNeeded`)}</div>}
      <Alert type="info" showIcon message={t(`${I18N}.formatTip`)} />
    </Space>
  );
};

/** 值的输入：按数据项类型给不同的输入方式，也可以引用别的数据项、写表达式 */
function ValueInput({ condition, item, items, invalid, onChange }: { condition: Condition; item: DataItem | undefined; items: DataItem[]; invalid: boolean; onChange: (value: string) => void }) {
  const { t } = useTranslation();
  const dateLabel = useDateLabel();
  if (condition.operator === '为空' || condition.operator === '不为空') return null;
  if (!item)
    return (
      <span className="fd-condition__value">
        <Input size="small" disabled placeholder={t(`${I18N}.value`)} />
      </span>
    );

  const type = item.propertyType;
  const dynamic = parseDynamic(condition.value);
  const kind: ValueKind = !dynamic ? 'custom' : dynamic.valueType === 'currentModel' ? 'currentModel' : dynamic.valueType === 'EXPRESSION' ? 'EXPRESSION' : 'dynamic';
  const custom = dynamic ? '' : condition.value.replace(/^\[([\s\S]*)\]$/, '$1');
  const isDate = DATE_TYPES.includes(type);
  const isNumber = NUMBER_TYPES.includes(type);
  const isLogic = type === DataItemType.Logic;
  const flex = { flex: 1, minWidth: 0 } as const;

  const setKind = (next: ValueKind) => {
    if (next === 'custom') onChange('');
    else if (next === 'currentModel') onChange(formatDynamic({ value: '', valueType: 'currentModel' }));
    else if (next === 'EXPRESSION') onChange(formatDynamic({ value: '', valueType: 'EXPRESSION' }));
    else onChange(dateDynamicValue('today'));
  };

  let control: ReactNode;
  if (isLogic) {
    control = (
      <Select
        size="small"
        style={flex}
        value={custom || null}
        options={[
          { value: 'true', label: t(`${I18N}.yes`) },
          { value: 'false', label: t(`${I18N}.no`) },
        ]}
        onChange={(value: string | null) => onChange(value ?? '')}
      />
    );
  } else if (kind === 'custom') {
    if (isNumber) {
      control = <InputNumber size="small" style={flex} value={custom === '' ? null : Number(custom)} onChange={(value) => onChange(value == null ? '' : String(value))} />;
    } else if (isDate) {
      control = <DatePicker size="small" style={flex} value={custom ? dayjs(custom) : null} placeholder={t(`${I18N}.pickDate`)} onChange={(_, text) => onChange(String(text))} />;
    } else {
      control = <Input size="small" style={flex} placeholder={t(`${I18N}.value`)} value={custom} onChange={(e) => onChange(e.target.value)} />;
    }
  } else if (kind === 'currentModel') {
    control = (
      <Select
        size="small"
        showSearch
        optionFilterProp="label"
        style={flex}
        placeholder={t(`${I18N}.pickItem`)}
        value={dynamic?.value || null}
        options={items.filter((entry) => entry.code !== item.code && entry.propertyType === type).map((entry) => ({ value: entry.code, label: `${entry.name} (${entry.code})` }))}
        onChange={(value: string | null) => onChange(formatDynamic({ value: value ?? '', valueType: 'currentModel' }))}
      />
    );
  } else if (kind === 'EXPRESSION') {
    control = (
      <Input
        size="small"
        style={{ ...flex, fontFamily: 'SFMono-Regular, Consolas, monospace' }}
        placeholder="{code} * 2"
        value={dynamic?.value ?? ''}
        onChange={(e) => onChange(formatDynamic({ value: e.target.value, valueType: 'EXPRESSION' }))}
      />
    );
  } else {
    control = (
      <Select
        size="small"
        style={flex}
        value={dynamic?.value || null}
        options={DATE_DYNAMIC_OPTIONS.map((option) => ({ value: option, label: dateLabel(option) }))}
        onChange={(value: string | null) => onChange(value ? dateDynamicValue(value) : '')}
      />
    );
  }

  const kinds: Array<{ value: ValueKind; label: string }> = isDate
    ? [
        { value: 'custom', label: t(`${I18N}.kind.date`) },
        { value: 'dynamic', label: t(`${I18N}.kind.dynamic`) },
        { value: 'currentModel', label: t(`${I18N}.kind.item`) },
        { value: 'EXPRESSION', label: t(`${I18N}.kind.expression`) },
      ]
    : [
        { value: 'custom', label: isNumber ? t(`${I18N}.kind.number`) : t(`${I18N}.kind.text`) },
        { value: 'currentModel', label: t(`${I18N}.kind.item`) },
        { value: 'EXPRESSION', label: t(`${I18N}.kind.expression`) },
      ];

  return (
    <>
      <Select size="small" className="fd-condition__kind" value={kind} options={kinds} onChange={setKind} />
      <span className={`fd-condition__value ${invalid ? 'fd-condition__value--missing' : ''}`}>{control}</span>
    </>
  );
}
