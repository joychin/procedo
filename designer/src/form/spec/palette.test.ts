import { describe, expect, it } from 'vitest';
import { FormControlType } from './enums';
import { paletteGroups } from './index';
import paletteJson from './form-palette.json';

/**
 * 控件面板守卫：只开放真正实现的基础控件。
 * 原版导出的 46 种控件里，地图定位/图片/手写签名/选人等只是占位壳子，不能放出来误导使用者。
 */
describe('表单设计器控件面板', () => {
  it('只保留基础控件与布局控件两组，类型固定为基础输入 + 布局', () => {
    const groups = paletteGroups.map((group) => ({
      group: group.group,
      types: group.items.map((item) => item.formControllerType),
    }));
    expect(groups).toEqual([
      {
        group: '基础控件',
        types: [
          FormControlType.Text,
          FormControlType.Textarea,
          FormControlType.Date,
          FormControlType.Number,
          FormControlType.Radio,
          FormControlType.Checkbox,
          FormControlType.Dropdown,
          FormControlType.Logic,
          FormControlType.Attachment,
          FormControlType.Url,
          FormControlType.DropdownMulti,
          FormControlType.Phone,
          FormControlType.Time,
        ],
      },
      {
        group: '布局控件',
        types: [
          FormControlType.Group,
          FormControlType.Sheet,
          FormControlType.Description,
          FormControlType.DivisionLine,
          FormControlType.FormContainer,
          FormControlType.Tabs,
        ],
      },
    ]);
  });

  it('没有运行时实现的假控件不进面板（地图定位/选人/关联表单/OCR/电子签章/AI/系统字段/网页嵌入等）', () => {
    const shown = new Set(paletteGroups.flatMap((group) => group.items.map((item) => item.formControllerType)));
    const removed: FormControlType[] = [
      FormControlType.Image,
      FormControlType.Location,
      FormControlType.Signature,
      FormControlType.StaffSelector,
      FormControlType.StaffMultiSelector,
      FormControlType.DepartmentSelector,
      FormControlType.DepartmentMultiSelector,
      FormControlType.StaffDeptMixed,
      FormControlType.RelevanceForm,
      FormControlType.RelevanceFormEx,
      FormControlType.RelevanceData,
      FormControlType.Formula,
      FormControlType.ReverseRelevance,
      FormControlType.SequenceNo,
      FormControlType.CreateBy,
      FormControlType.CreateByParentId,
      FormControlType.ModifyBy,
      FormControlType.CreatedTime,
      FormControlType.ModifiedTime,
      FormControlType.OwnerId,
      FormControlType.OwnerParentId,
      FormControlType.Button,
      FormControlType.Ocr,
      FormControlType.ElectronicSign,
      FormControlType.AI,
      FormControlType.AIFill,
      FormControlType.Iframe,
    ];
    for (const type of removed) expect(shown.has(type)).toBe(false);
  });

  it('原始导出资产保持原样（旧表单仍能按类型渲染/编辑这些控件）', () => {
    const all = Object.values(paletteJson).flatMap((items) => Object.values(items).map((item) => item.formControllerType));
    expect(all).toContain(FormControlType.Location);
    expect(all).toContain(FormControlType.Ocr);
    expect(all).toContain(FormControlType.Iframe);
  });
});