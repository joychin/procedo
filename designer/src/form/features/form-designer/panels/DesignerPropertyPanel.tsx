import { memo, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Tabs } from 'antd';
import { useShallow } from 'zustand/react/shallow';
import { useTf } from '@/app/i18nUtils';
import { FormControlType, FormFramework, InputMethod } from '@/spec/enums';
import { formAttrOptions, formPropertyDescriptors, hasDataItem, propertyDescriptors } from '@/spec';
import type { PropertyConduct, FormControl, LayoutType } from '@/spec';
import type { BizSchema, FormTheme } from '@/spec/types';
import { PropertyPanel, type PropertyItem, type PropertyGroup } from '@/ui/property/PropertyPanel';
import { useWorkspace } from '@/data/workspaceStore';
import { useEditorContext } from '../editors/context';
import { boundDataItemNames } from '../model/dataItems';
import { DEFAULT_THEME } from '../model/theme';
import { getControlPlugin } from '../plugins/registry';
import { StylesPanel } from '../styles/StylesPanel';
import { useDesigner } from '../model/designerStore';

const PAGE = 'languages.Apps.FormDesignPage';
const THEME = `${PAGE}.formTheme`;

function compact(items: Array<PropertyItem | null>): PropertyItem[] {
  return items.filter((item): item is PropertyItem => item !== null);
}

/** 右侧属性面板：控件属性、表单属性两个页签。内容全部由描述符驱动，见 ui/property。 */
export const DesignerPropertyPanel = memo(function DesignerPropertyPanel() {
  const tf = useTf();
  const { t } = useTranslation();
  const selection = useDesigner(useShallow((s) => s.selection));
  const focusNameTick = useDesigner((s) => s.focusNameTick);
  const [tab, setTab] = useState<'control' | 'form' | 'style'>('control');

  // 选中控件后自动切到控件属性；取消选中时停在当前页签
  useEffect(() => {
    if (selection.length > 0) setTab('control');
  }, [selection]);

  // 新添加的控件把焦点交给"名称"输入框：拖进来就能直接改名，不用再点一下。
  // 放在这里而不是 ControlPropertyForm 里，是因为后者按控件 key 重挂载，分不清"新控件"和"刚选中"
  useEffect(() => {
    if (focusNameTick === 0) return;
    const input = document.querySelector<HTMLInputElement>('.fd-props .prop-field[data-field="name"] input');
    if (input) {
      input.focus();
      input.select();
    }
  }, [focusNameTick]);

  const singleKey = selection.length === 1 ? selection[0] : null;
  const multiKeys = selection.length > 1 ? selection : null;

  return (
    <div className="fd-props">
      <Tabs
        size="small"
        activeKey={tab}
        onChange={(key) => setTab(key as 'control' | 'form' | 'style')}
        items={[
          {
            key: 'control',
            label: tf(`${PAGE}.controlProperty`),
            // 只挂载当前页签的内容：隐藏的页签如果还挂着，会跟着每一次编辑白白重渲染
            children:
              tab !== 'control'
                ? null
                : singleKey
                  ? <ControlPropertyForm controlKey={singleKey} />
                  : multiKeys
                    ? <BatchPropertyForm keys={multiKeys} />
                    : <div className="fd-panel-empty">{tf(`${PAGE}.selectControl`)}</div>,
          },
          { key: 'form', label: tf(`${PAGE}.formProperty`), children: tab === 'form' ? <FormPropertyForm /> : null },
          // 样式页签：表单级 CSS + 当前选中控件的 CSS，改完实时生效
          { key: 'style', label: t('shell.designer.styles.title'), children: tab === 'style' ? <StylesPanel /> : null },
        ]}
      />
    </div>
  );
});

// ---------- 多选批量属性 ----------

/**
 * 多选时的属性面板：只列出所有选中控件共有的基础属性（可见、提示），
 * 改一处对全部生效。各控件专属的属性差异太大，不做批量。
 */
function BatchPropertyForm({ keys }: { keys: readonly string[] }) {
  const { t } = useTranslation();
  const endMerge = useDesigner((s) => s.endMerge);
  const updateOptionsMulti = useDesigner((s) => s.updateOptionsMulti);
  const { BaseMap } = propertyDescriptors;
  const groups: PropertyGroup[] = [
    {
      title: '基础属性',
      items: compact([
        BaseMap.visible ? { key: 'visible', descriptor: BaseMap.visible } : null,
        BaseMap.tips ? { key: 'tips', descriptor: BaseMap.tips } : null,
      ]),
    },
  ];
  return (
    <div className="fd-batch-props">
      <div className="fd-panel-empty">{t('shell.designer.batchPanelHint', { count: keys.length })}</div>
      <PropertyPanel
        // values 给空的：各控件的值可能不一致，批量面板只负责改、不负责回显
        groups={groups}
        values={{}}
        onChange={(field, value, typing) => updateOptionsMulti(keys, { [field]: value }, typing ? 'merge' : 'push', typing ? `batch:${field}` : undefined)}
        onPatch={(patch) => updateOptionsMulti(keys, patch, 'push')}
        onCommit={endMerge}
      />
    </div>
  );
}

// ---------- 控件属性 ----------

function ControlPropertyForm({ controlKey }: { controlKey: string }) {
  const { t } = useTranslation();
  const tf = useTf();
  const control = useDesigner((s) => s.doc.controls[controlKey]);
  const updateOptions = useDesigner((s) => s.updateOptions);
  const endMerge = useDesigner((s) => s.endMerge);
  const { schemas } = useEditorContext();
  // 关联表单选了哪个业务模型，它的数据项就是"显示字段"的候选项
  const relatedSchema = typeof control?.options.schemaCode === 'string' ? (control.options.schemaCode as string) : '';
  const relatedItems = useWorkspace(
    useShallow((s) => (relatedSchema ? s.workspace.dataItems.filter((item) => item.schemaCode === relatedSchema && !item.parentCode).map((item) => ({ code: item.code, name: item.name })) : [])),
  );
  const groups = useMemo(() => (control ? buildControlGroups(control, t, tf, schemas, relatedItems) : []), [control, t, tf, schemas, relatedItems]);

  if (!control) return null;

  const onChange = (field: string, value: unknown, typing: boolean) =>
    updateOptions(control.key, patchFor(field, value, control.options), typing ? 'merge' : 'push', typing ? `opt:${control.key}:${field}` : undefined);

  return (
    <PropertyPanel
      // 切换控件时重置输入框里的校验状态
      key={control.key}
      groups={groups}
      values={control.options}
      onChange={onChange}
      onPatch={(patch) => updateOptions(control.key, patch, 'push')}
      onCommit={endMerge}
    />
  );
}

/** 一个属性的改动。带路径的属性（styleInfo.borderWidth）只改自己那一格，不动 styleInfo 里的其它字段。 */
function patchFor(field: string, value: unknown, options: Record<string, unknown>): Record<string, unknown> {
  if (!field.includes('.')) return { [field]: value };
  const [root, leaf] = field.split('.');
  const parent = options[root];
  return { [root]: { ...(parent && typeof parent === 'object' ? (parent as Record<string, unknown>) : {}), [leaf]: value } };
}

function readOnly(descriptor: PropertyConduct): PropertyConduct {
  return { ...descriptor, options: { ...(descriptor.options ?? {}), disabled: true } };
}

/** 原版的属性描述符里没有的几类控件（网页嵌入、表单容器）：属性照着原版设计器里的配置项自己列 */
function containerGroups(control: FormControl, t: (key: string) => string): PropertyGroup[] {
  const group = (title: string, items: Array<[string, string, unknown, Record<string, unknown>?]>): PropertyGroup => ({
    title,
    items: items.map(([key, label, type, options]) => ({ key, descriptor: { label, type, ...(options ? { options } : {}) } })),
  });
  switch (control.type) {
    case FormControlType.Iframe:
      return [
        group(t('shell.designer.iframe'), [
          [
            'iframeLinkType',
            t('shell.designer.iframe.linkType'),
            InputMethod.RadioGroup,
            {
              list: [
                { value: 'outer', label: t('shell.designer.iframe.outer') },
                { value: 'inner', label: t('shell.designer.iframe.inner') },
              ],
            },
          ],
          ['iframeLinkUrl', t('shell.designer.iframe.url'), InputMethod.String, { placeholder: 'https://' }],
          ['maxRows', t('shell.designer.iframe.height'), 'number', { min: 1, max: 10 }],
        ]),
      ];
    case FormControlType.FormContainer:
      return [
        group(t('shell.designer.container'), [
          ['styleInfo.borderWidth', t('shell.designer.container.borderWidth'), 'number', { min: 0, max: 12 }],
          ['styleInfo.lineColor', t('shell.designer.container.lineColor'), 'color'],
          ['styleInfo.borderRadius', t('shell.designer.container.radius'), 'number', { min: 0, max: 24 }],
        ]),
      ];
    default:
      return [];
  }
}

/** 基础属性（原版的 BaseMap）+ 这一类控件自己的属性（原版的 Map[type]） */
/** 这些属性填的是"某个业务模型里的数据项" */
const DATA_ITEM_FIELDS = ['displayField', 'fieldCode', 'relativePropertyMatchCode', 'relativeMainPropertyMatchCode', 'relevanceField', 'referenceField'];

/**
 * 原版的描述符里，"选择业务模型"是棵树、"显示字段"是下拉，候选项都要后端给。
 * 本地版用工作区里的业务模型和它的数据项填上。
 */
function withLocalOptions(
  field: string,
  descriptor: PropertyConduct,
  tf: (key: string) => string,
  schemas: BizSchema[],
  relatedItems: Array<{ code: string; name: string }>,
): PropertyConduct | null {
  if (descriptor.type === InputMethod.Dropdown) {
    // 数值格式、文件大小限制这类固定列表不在描述符上，是按 attrType 另外给的（见 spec/form-attr-options.json）
    const preset = typeof descriptor.attrType === 'number' ? formAttrOptions[descriptor.attrType]?.list : undefined;
    if (preset && !Array.isArray(descriptor.options?.list)) {
      return {
        ...descriptor,
        options: { ...descriptor.options, list: preset.map((item) => ({ value: item.value, label: typeof item.label === 'string' ? item.label : tf(item.label.__i18n) })) },
      };
    }
  }
  // "弹出框字段"跟着"查询列表"走；查询列表是后端里的列表配置，本地没有，只能直接填编码
  if (field === 'showField') return null;
  if (field === 'queryCode' || field === 'listCode') return { ...descriptor, type: InputMethod.String };
  if (field === 'schemaCode' && descriptor.type !== InputMethod.String) {
    return { ...descriptor, type: InputMethod.Tree, options: { ...(descriptor.options ?? {}), data: schemas.map((schema) => ({ key: schema.code, value: schema.code, title: `${schema.name} (${schema.code})` })) } };
  }
  if (DATA_ITEM_FIELDS.includes(field)) {
    return { ...descriptor, options: { ...(descriptor.options ?? {}), list: relatedItems.map((item) => ({ value: item.code, label: `${item.name} (${item.code})` })) } };
  }
  return descriptor;
}

function buildControlGroups(control: FormControl, t: (key: string) => string, tf: (key: string) => string, schemas: BizSchema[] = [], relatedItems: Array<{ code: string; name: string }> = []): PropertyGroup[] {
  const { BaseMap, Map } = propertyDescriptors;
  const plugin = getControlPlugin(control.type);
  // 数据项编码就是控件的 key，改它等于改 key，所以只展示（标签页的每一页只是结构，不绑数据项；
  // 插件可以声明不绑数据项）
  const bindsDataItem = plugin ? plugin.dataItem : hasDataItem(control.type as FormControlType) && control.type !== FormControlType.TabsPanel;
  const dataItemField = bindsDataItem && BaseMap.dataItemName ? { key: 'dataItemName', descriptor: readOnly(BaseMap.dataItemName) } : null;
  const base = { title: '基础属性', items: compact([{ key: 'name', descriptor: BaseMap.name! }, dataItemField, { key: 'visible', descriptor: BaseMap.visible! }, { key: 'tips', descriptor: BaseMap.tips! }]) };

  if (plugin) {
    // 扩展控件：属性完全由插件清单里的描述决定，跟内置控件的描述符走同一套面板引擎
    const groups: PropertyGroup[] = (plugin.properties ?? []).map((group) => ({
      title: group.title ?? plugin.title,
      items: Object.entries(group.fields)
        .filter(([, descriptor]) => descriptor.display !== false)
        .map(([key, descriptor]) => ({ key, descriptor: descriptor as PropertyConduct })),
    }));
    return [base, ...groups];
  }

  const own = Object.entries(Map[String(control.type)] ?? {})
    // widgetType 是"把控件换成别的类型"的开关，不在属性面板里做
    .filter(([field, descriptor]) => field !== 'widgetType' && descriptor && (descriptor.label || field === 'format'))
    .map(([field, descriptor]) => ({ key: field, descriptor: withLocalOptions(field, descriptor.label ? descriptor : { ...descriptor, label: '格式' }, tf, schemas, relatedItems) }))
    .filter((item): item is PropertyItem => item.descriptor !== null);

  return [
    base,
    ...containerGroups(control, t),
    { title: '控件属性', items: own.filter((item) => item.key !== 'name') },
  ];
}

// ---------- 表单属性 ----------

const FORM_FIELDS = ['code', 'name', 'summary', 'externalLinkAble', 'qrCodeAble', 'formComment', 'formTrack'];
/** 需要专门弹窗的设置 */
const FORM_MODAL_FIELDS = ['print', 'trackDataCodes', 'presetButtonManage', 'customButton', 'frontEndEvents'];
const FRAMEWORK_LABEL_KEYS: Record<1 | 2 | 3 | 4, string> = { 1: 'oneRow', 2: 'twoRows', 3: 'threeRows', 4: 'fourRows' };

function FormPropertyForm() {
  const tf = useTf();
  const { t } = useTranslation();
  const attributes = useDesigner((s) => s.doc.attributes);
  const updateAttributes = useDesigner((s) => s.updateAttributes);
  const setFramework = useDesigner((s) => s.setFramework);
  const endMerge = useDesigner((s) => s.endMerge);
  const { dataItems } = useEditorContext();

  // 表单里已经绑定的数据项，给"数据标题"当候选项（稳定数组，见 model/dataItems）
  const boundNames = useDesigner(useShallow((s) => boundDataItemNames(s.doc.controls)));
  const boundCodes = useMemo(() => new Set(boundNames), [boundNames]);

  const groups = useMemo<PropertyGroup[]>(() => {
    const to = formPropertyDescriptors;
    // 留痕数据项只在开了"表单留痕"时才有意义（原版的 hideField）
    const pick = (field: string): PropertyItem | null => {
      const descriptor = to[field];
      if (field === 'trackDataCodes' && !attributes.formTrack) return null;
      return descriptor && descriptor.label ? { key: field, descriptor } : null;
    };

    const titleOptions = dataItems.filter((item) => boundCodes.has(item.code)).map((item) => ({ value: item.code, label: item.name }));
    const summary: PropertyItem | null = to.summary
      ? { key: 'summary', descriptor: { ...to.summary, options: { ...(to.summary.options ?? {}), list: titleOptions } } }
      : null;

    const vertical = attributes.layoutType === 'vertical';
    const layoutItems: PropertyItem[] = [
      {
        key: 'formFramework',
        descriptor: {
          label: tf(`${THEME}.controlLayout`),
          type: InputMethod.Dropdown,
          options: {
            list: [
              ...([1, 2, 3, 4] as const).map((n) => ({ value: n, label: tf(`${THEME}.sortType.${FRAMEWORK_LABEL_KEYS[n]}`) })),
              { value: FormFramework.Unstable, label: t('shell.designer.freeLayout') },
            ],
          },
        },
      },
      {
        key: 'layoutType',
        descriptor: {
          label: tf(`${THEME}.layoutType`),
          type: InputMethod.RadioGroup,
          options: {
            list: [
              { value: 'horizontal', label: tf(`${THEME}.layoutTypeOption.horizontal`) },
              { value: 'vertical', label: tf(`${THEME}.layoutTypeOption.vertical`) },
            ],
          },
        },
      },
      {
        key: 'borderMode',
        descriptor: {
          label: tf(`${THEME}.border`),
          type: InputMethod.RadioGroup,
          // 上下布局没有边框可谈，与原版一致
          options: { disabled: vertical, list: [{ value: 'open', label: tf(`${THEME}.borderMode.open`) }, { value: 'close', label: tf(`${THEME}.borderMode.close`) }] },
        },
      },
    ];

    // 表单主题（简化版）：标题宽度、间距、字号颜色。写在 attributes.theme 下
    const number = (key: string, label: string, min: number, max: number): PropertyItem => ({ key: `theme.${key}`, descriptor: { label, type: 'number', options: { min, max } } });
    const color = (key: string, label: string): PropertyItem => ({ key: `theme.${key}`, descriptor: { label, type: 'color' } });
    const themeItems: PropertyItem[] = [
      number('labelWidth', t('shell.designer.theme.labelWidth'), 60, 260),
      {
        key: 'theme.spacingType',
        descriptor: {
          label: t('shell.designer.theme.spacing'),
          type: InputMethod.RadioGroup,
          options: {
            list: [
              { value: 'small', label: tf(`${THEME}.spacingType.small`) },
              { value: 'middle', label: tf(`${THEME}.spacingType.middle`) },
              { value: 'large', label: tf(`${THEME}.spacingType.large`) },
            ],
          },
        },
      },
      number('fontSize', t('shell.designer.theme.fontSize'), 12, 22),
      color('fontColor', t('shell.designer.theme.fontColor')),
      number('titleFontSize', t('shell.designer.theme.titleFontSize'), 12, 32),
      color('titleColor', t('shell.designer.theme.titleColor')),
    ];

    return [
      { title: tf(`${PAGE}.form`), items: compact(FORM_FIELDS.map((field) => (field === 'summary' ? summary : pick(field)))) },
      { title: t('shell.designer.layout'), items: layoutItems },
      { title: tf(`${THEME}.themeDesign`), items: themeItems },
      { title: t('shell.designer.moreSettings'), items: compact(FORM_MODAL_FIELDS.map(pick)) },
    ];
  }, [attributes.formTrack, attributes.layoutType, dataItems, boundCodes, tf, t]);

  const onChange = (field: string, value: unknown, typing: boolean) => {
    if (field.startsWith('theme.')) {
      // 主题的每一项：改的是 theme 里的一个字段，其它字段不动
      const name = field.slice('theme.'.length);
      const next = { ...(attributes.theme ?? {}) };
      if (value == null || value === '') delete next[name as keyof FormTheme];
      else Object.assign(next, { [name]: value });
      updateAttributes({ theme: Object.keys(next).length > 0 ? next : undefined }, typing ? 'merge' : 'push', typing ? `attr:${field}` : undefined);
      return;
    }
    if (field === 'formFramework') {
      setFramework(Number(value) as FormFramework);
      return;
    }
    // 切到上下布局时边框随之关掉，和原版一致
    if (field === 'layoutType' && value === 'vertical') {
      updateAttributes({ layoutType: value as LayoutType, borderMode: 'close' });
      return;
    }
    updateAttributes({ [field]: value }, typing ? 'merge' : 'push', typing ? `attr:${field}` : undefined);
  };

  // 主题没写过的项在面板里显示默认值
  const values = useMemo(() => ({ ...attributes, theme: { ...DEFAULT_THEME, ...(attributes.theme ?? {}) } }), [attributes]);

  return <PropertyPanel groups={groups} values={values} onChange={onChange} onPatch={(patch) => updateAttributes(patch, 'push')} onCommit={endMerge} />;
}
