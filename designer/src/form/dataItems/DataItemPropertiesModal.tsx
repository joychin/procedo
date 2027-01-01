import { Modal, Tag } from 'antd';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useWorkspace } from '@/data/workspaceStore';
import { getDataItemTypeMeta, type PropertyConduct } from '@/spec';
import { InputMethod, type DataItemType } from '@/spec/enums';
import type { DataItem } from '@/spec/types';
import { EditorProvider } from '@/features/form-designer/editors/context';
import { PropertyPanel, type PropertyGroup } from '@/ui/property/PropertyPanel';
import { PropertyModalHost } from '@/ui/property/ModalHost';

const I18N = 'shell.dataItemProps';

/** 规则字段：和控件属性里的是同一种字符串（[数据项] 操作符 值），编辑器也复用控件的那几个 */
const RULES: Array<{ key: RuleField; label: string; attrType: string }> = [
  { key: 'requiredFormula', label: 'required', attrType: 'requiredCondition' },
  { key: 'displayFormula', label: 'display', attrType: 'showRule' },
  { key: 'readonlyCondition', label: 'readonly', attrType: 'readonlyCondition' },
  { key: 'verifyFormula', label: 'verify', attrType: 'VerifyFormulaNumber' },
];

type RuleField = 'requiredFormula' | 'displayFormula' | 'readonlyCondition' | 'verifyFormula';
type RuleDraft = Pick<DataItem, 'name' | 'defaultValue' | RuleField>;

const isEmpty = (value: unknown) => value == null || value === '' || value === false;

/** 默认值的输入方式按数据项类型定 */
function defaultValueType(type: DataItemType): PropertyConduct['type'] {
  switch (type) {
    case 2: // 数值
      return 'number';
    case 4: // 逻辑
      return InputMethod.Boolean;
    case 3: // 日期
    case 28: // 时间
      return InputMethod.Date;
    default:
      return InputMethod.String;
  }
}

/**
 * 数据项属性（原版业务模型里数据项的"属性"弹窗，简化版）：
 * 名称、默认值，以及在表单上的默认规则（必填 / 显示 / 只读 / 校验）。
 * 这里配的规则，在这个数据项拖进表单时会带进新控件里；之后控件上还可以单独改。
 *
 * 绑定流程的变量（origin: 'flow'）只读——改它等于改流程定义，去流程设计器改。
 */
export function DataItemPropertiesModal({ item, onClose }: { item: DataItem; onClose: () => void }) {
  const { t } = useTranslation();
  const upsertDataItems = useWorkspace((s) => s.upsertDataItems);
  const schemaItems = useWorkspace((s) => s.workspace.dataItems);
  const fromFlow = item.origin === 'flow';
  const [draft, setDraft] = useState<RuleDraft>(() => ({
    name: item.name,
    defaultValue: item.defaultValue,
    requiredFormula: item.requiredFormula,
    displayFormula: item.displayFormula,
    readonlyCondition: item.readonlyCondition,
    verifyFormula: item.verifyFormula,
  }));

  const itemsOfSchema = useMemo(() => schemaItems.filter((entry) => entry.schemaCode === item.schemaCode), [schemaItems, item.schemaCode]);
  const meta = getDataItemTypeMeta(item.propertyType);

  const groups = useMemo<PropertyGroup[]>(
    () => [
      {
        title: t(`${I18N}.basic`),
        items: [
          { key: 'name', descriptor: { label: t('shell.dataItems.name'), type: InputMethod.String, options: { regexps: { required: t('shell.dataItems.name'), maxLength: { len: 50 } } } } },
        ],
      },
      {
        title: t(`${I18N}.rules`),
        items: [
          { key: 'defaultValue', descriptor: { label: t(`${I18N}.defaultValue`), type: defaultValueType(item.propertyType) } },
          ...RULES.map((rule) => ({ key: rule.key, descriptor: { label: t(`${I18N}.${rule.label}`), type: InputMethod.Modal, attrType: rule.attrType } as PropertyConduct })),
        ],
      },
    ],
    [t, item.propertyType],
  );

  const save = () => {
    const clean = {} as Record<string, unknown>;
    for (const rule of RULES) clean[rule.key] = isEmpty(draft[rule.key]) ? undefined : draft[rule.key];
    clean.defaultValue = isEmpty(draft.defaultValue) ? undefined : draft.defaultValue;
    void upsertDataItems(item.schemaCode, [{ code: item.code, name: draft.name.trim() || item.name, ...clean } as Omit<DataItem, 'schemaCode'>]);
    onClose();
  };

  return (
    <Modal
      open
      title={`${t(`${I18N}.title`)}：${item.name}`}
      okText={t('shell.common.confirm')}
      cancelText={t('shell.common.cancel')}
      onCancel={onClose}
      onOk={save}
      width={720}
      destroyOnHidden
      footer={fromFlow ? null : undefined}
    >
      {/* 规则弹窗要选数据项，和表单设计器共用同一套编辑器，所以这里也套一层上下文 */}
      <EditorProvider dataItems={itemsOfSchema} schemas={[]}>
        <PropertyModalHost>
          <div className="fd-dataitem-props">
            <div className="fd-dataitem-props__meta">
              <Tag color={meta?.color ?? undefined}>{meta?.label ?? item.propertyType}</Tag>
              <code>{item.code}</code>
              {item.isSystem ? <Tag color="blue">{t('shell.dataItems.system')}</Tag> : null}
              {fromFlow ? <Tag color="purple">流程变量</Tag> : null}
            </div>
            {fromFlow && (
              <div className="fd-dataitem-props__flowtip">
                此数据项来自绑定的流程变量，属性只读；要改类型或名称，去流程设计器改流程变量。
              </div>
            )}
            <fieldset disabled={fromFlow} style={{ border: 'none', margin: 0, padding: 0 }}>
              <PropertyPanel groups={groups} values={draft as unknown as Record<string, unknown>} onChange={(key, value) => setDraft((prev) => ({ ...prev, [key]: value } as RuleDraft))} onPatch={(patch) => setDraft((prev) => ({ ...prev, ...patch } as RuleDraft))} />
            </fieldset>
          </div>
        </PropertyModalHost>
      </EditorProvider>
    </Modal>
  );
}
