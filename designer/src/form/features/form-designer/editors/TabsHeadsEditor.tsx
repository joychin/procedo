import { ArrowDownOutlined, ArrowUpOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Alert, Button, Checkbox, ColorPicker, Input, InputNumber, Radio, Space } from 'antd';
import { useTranslation } from 'react-i18next';
import { useState } from 'react';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { useTf } from '@/app/i18nUtils';

/** 页签（原版 heads 里的一项） */
interface HeadRow {
  key?: string;
  title?: string;
  active?: boolean;
  name_i18n?: unknown;
  [field: string]: unknown;
}

/** 页签样式（原版 styleInfo） */
interface TabsStyle {
  style?: string;
  fontSize?: number;
  textColor?: string;
  blod?: boolean;
  italic?: boolean;
}

const I18N = 'shell.designer.tabs';

function toRows(heads: unknown): HeadRow[] {
  if (!Array.isArray(heads)) return [{ title: 'tab1', active: true }];
  const rows = heads.map((head) => ({ ...(head as HeadRow) }));
  return rows.length > 0 ? rows : [{ title: 'tab1', active: true }];
}

/** 有问题时返回提示文字，没问题返回空串 */
function problemOf(heads: HeadRow[], t: (key: string) => string): string {
  if (heads.length === 0) return t(`${I18N}.needOne`);
  const titles = heads.map((head) => (head.title ?? '').trim());
  if (titles.some((title) => !title)) return t(`${I18N}.needTitle`);
  if (new Set(titles).size !== titles.length) return t(`${I18N}.dupTitle`);
  return '';
}

/**
 * 标签页的页签设置（原版的 TabsHeadsSetting 弹窗）：页签名称、顺序、默认打开哪一页，外加页签样式。
 * 写回 heads 和 styleInfo；每一页对应的 TabsPanel 控件由 store 在写回时同步增删。
 */
export const TabsHeadsEditor: ModalEditorComponent = ({ values, commit }) => {
  const { t } = useTranslation();
  const tf = useTf();
  const [heads, setHeads] = useState<HeadRow[]>(() => toRows(values.heads));
  const [style, setStyle] = useState<TabsStyle>(() => ({ style: 'line', fontSize: 14, textColor: '#111218', ...((values.styleInfo as TabsStyle | undefined) ?? {}) }));

  const problem = problemOf(heads, t);

  // 内容有问题（名称为空、重复）时先不写回，面板里保留上一次没问题的内容
  const write = (nextHeads: HeadRow[], nextStyle: TabsStyle = style) => {
    setHeads(nextHeads);
    setStyle(nextStyle);
    if (problemOf(nextHeads, t) === '') commit({ heads: nextHeads, styleInfo: nextStyle });
  };
  const update = (index: number, patch: Partial<HeadRow>) => write(heads.map((head, i) => (i === index ? { ...head, ...patch } : head)));
  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    if (target < 0 || target >= heads.length) return;
    const next = [...heads];
    [next[index], next[target]] = [next[target]!, next[index]!];
    write(next);
  };
  const remove = (index: number) => {
    const next = heads.filter((_, i) => i !== index);
    // 删掉的是默认打开的那一页时，改由第一页打开
    if (heads[index]?.active && next.length > 0) next[0] = { ...next[0]!, active: true };
    write(next);
  };
  const setStyleField = (patch: TabsStyle) => write(heads, { ...style, ...patch });

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <div className="fd-editor-label">{tf('languages.Apps.FormDesignPage.Control')}</div>
      {heads.map((head, index) => (
        <div key={head.key ?? `new-${index}`} className="fd-tabs-editor__row">
          <Radio checked={head.active === true} title={t(`${I18N}.defaultOpen`)} onChange={() => write(heads.map((item, i) => ({ ...item, active: i === index })))} />
          <Input size="small" value={head.title ?? ''} placeholder={t(`${I18N}.title`)} status={head.title?.trim() ? undefined : 'error'} onChange={(e) => update(index, { title: e.target.value })} />
          <Button size="small" type="text" icon={<ArrowUpOutlined />} disabled={index === 0} onClick={() => move(index, -1)} />
          <Button size="small" type="text" icon={<ArrowDownOutlined />} disabled={index === heads.length - 1} onClick={() => move(index, 1)} />
          <Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => remove(index)} />
        </div>
      ))}
      {problem && <Alert type="warning" showIcon message={problem} />}
      <Button size="small" type="dashed" icon={<PlusOutlined />} onClick={() => write([...heads, { title: `tab${heads.length + 1}` }])}>
        {t(`${I18N}.add`)}
      </Button>

      <div className="fd-editor-label">{t(`${I18N}.style`)}</div>
      <div className="fd-editor-row">
        <span className="fd-editor-row__label">{t(`${I18N}.styleType`)}</span>
        <Radio.Group
          size="small"
          value={style.style ?? 'line'}
          options={[
            { value: 'line', label: t(`${I18N}.styleLine`) },
            { value: 'card', label: t(`${I18N}.styleCard`) },
          ]}
          onChange={(e) => setStyleField({ style: e.target.value })}
        />
      </div>
      <div className="fd-editor-row">
        <span className="fd-editor-row__label">{t(`${I18N}.fontSize`)}</span>
        <InputNumber size="small" min={10} max={32} value={style.fontSize ?? 14} onChange={(value) => setStyleField({ fontSize: value ?? 14 })} />
        <span className="fd-editor-row__label">{t(`${I18N}.textColor`)}</span>
        <ColorPicker size="small" value={style.textColor || '#111218'} onChangeComplete={(color) => setStyleField({ textColor: color.toHexString() })} />
        <Checkbox checked={style.blod === true} onChange={(e) => setStyleField({ blod: e.target.checked })}>
          {t(`${I18N}.bold`)}
        </Checkbox>
        <Checkbox checked={style.italic === true} onChange={(e) => setStyleField({ italic: e.target.checked })}>
          {t(`${I18N}.italic`)}
        </Checkbox>
      </div>
      <Alert type="info" showIcon message={t(`${I18N}.removeTip`)} />
    </Space>
  );
};
