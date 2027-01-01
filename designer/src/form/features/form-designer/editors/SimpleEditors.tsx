import { Checkbox, InputNumber, Space } from 'antd';
import { useTranslation } from 'react-i18next';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { DataItemType, formPropertyDescriptors } from '@/spec';
import { useEditorContext } from './context';
import type { PresetButton } from '../model/options';
import { presetButtons } from '../model/options';

/**
 * 几个只有一两项的小弹窗：图片上传数量、预设按钮管理、留痕数据项。
 * 原版 attrType：UpdateImgNum、presetButtonManage、formMarking。
 */

const I18N = 'shell.designer.editor';

export const ImageNumEditor: ModalEditorComponent = ({ values, commit }) => {
  const { t } = useTranslation();
  const raw = values.number;
  const batch = raw == null || raw === '' || raw === 'batch';
  const count = batch ? 3 : Number(raw) || 3;
  return (
    <Space direction="vertical">
      <Checkbox checked={batch} onChange={(e) => commit({ number: e.target.checked ? 'batch' : String(count) })}>
        {t(`${I18N}.imageBatch`)}
      </Checkbox>
      <div className="fd-editor-row">
        <span className="fd-editor-row__label">{t(`${I18N}.imageCount`)}</span>
        <InputNumber size="small" min={1} max={99} precision={0} disabled={batch} value={count} onChange={(value) => commit({ number: String(value ?? 1) })} />
        <span className="fd-editor-row__label">{t(`${I18N}.imageCountUnit`)}</span>
      </div>
    </Space>
  );
};

/** 预设按钮目录：表单属性那一份来自原版描述符；没有目录时用现有的列表 */
function catalogueOf(values: Record<string, unknown>): PresetButton[] {
  const fromDescriptor = (
    formPropertyDescriptors.presetButtonManage.options as { modalOptions?: { presetButtonList?: PresetButton[] } } | undefined
  )?.modalOptions?.presetButtonList;
  const current = presetButtons({ key: '', type: 0, options: values });
  const list = fromDescriptor && fromDescriptor.length > 0 ? fromDescriptor : current;
  // 现有列表里记着哪些是显示的；没记过的按显示算
  const visibility = new Map(current.map((button) => [button.code, button.visible !== false]));
  return list.map((button) => ({ ...button, visible: visibility.has(button.code) ? visibility.get(button.code) : true }));
}

/** 留痕数据项（原版 formMarking）：勾选要记录修改痕迹的数据项，存成分号分隔的编码串。
 * 子表本身不能选，选的是它里面的子数据项，编码记成"子表编码.子数据项编码" */
export const FormMarkingEditor: ModalEditorComponent = ({ values, commit }) => {
  const { t } = useTranslation();
  const { dataItems } = useEditorContext();
  const isSheet = (propertyType: number | undefined) => propertyType === DataItemType.Sheet;
  const plain = dataItems.filter((item) => !isSheet(item.propertyType) && !item.parentCode);
  const sheets = dataItems.filter((item) => isSheet(item.propertyType));
  const options = [
    ...plain.map((item) => ({ value: item.code, label: `${item.name}（${item.code}）` })),
    ...sheets.flatMap((sheet) => dataItems.filter((item) => item.parentCode === sheet.code).map((child) => ({ value: `${sheet.code}.${child.code}`, label: `${sheet.name} / ${child.name}` }))),
  ];
  // 控件删掉之后它的数据项也没了，留痕名单里不再保留
  const checked = String(values.trackDataCodes ?? '')
    .split(';')
    .filter((code) => options.some((option) => option.value === code));
  const all = options.length > 0 && checked.length === options.length;

  return (
    <Space direction="vertical">
      {options.length === 0 ? (
        <span className="fd-editor-row__label">{t(`${I18N}.markEmpty`)}</span>
      ) : (
        <>
          <Checkbox checked={all} indeterminate={checked.length > 0 && !all} onChange={(e) => commit({ trackDataCodes: e.target.checked ? options.map((option) => option.value).join(';') : '' })}>
            {t(`${I18N}.markAll`)}
          </Checkbox>
          <Checkbox.Group value={checked} options={options} onChange={(next) => commit({ trackDataCodes: (next as string[]).join(';') })} />
        </>
      )}
    </Space>
  );
};

export const PresetButtonsEditor: ModalEditorComponent = ({ values, commit }) => {
  const buttons = catalogueOf(values);
  const set = (code: string, visible: boolean) =>
    commit({ presetButtonManage: JSON.stringify(buttons.map((button) => (button.code === code ? { ...button, visible } : button))) });
  return (
    <Space direction="vertical">
      {buttons.map((button) => (
        <Checkbox key={button.code} checked={button.visible !== false} onChange={(e) => set(button.code, e.target.checked)}>
          {button.name}
          <span className="fd-editor-row__label">（{button.code}）</span>
        </Checkbox>
      ))}
    </Space>
  );
};
