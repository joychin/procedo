import { registerModalEditor } from '@/ui/property/ModalHost';
import { ConditionEditor } from './ConditionEditor';
import { FormulaEditor } from './FormulaEditor';
import { FormMarkingEditor, ImageNumEditor, PresetButtonsEditor } from './SimpleEditors';
import { SequenceNoEditor } from './SequenceNoEditor';
import { TabsHeadsEditor } from './TabsHeadsEditor';
import { OptionsSetEditor } from './OptionsSetEditor';
import { RegexEditor } from './RegexEditor';

/** 把弹窗编辑器按原版的 attrType 登记到属性面板引擎里。 */
export function registerFormDesignerEditors(): void {
  registerModalEditor(['radioOption', 'bizRadioOption', 'checkboxOption', 'dropdownOption', 'dropdownMultiOption'], OptionsSetEditor);
  // 显示 / 必填 / 只读：一行一个"[数据项] [操作符] [值]"的条件构造器
  registerModalEditor(['showRule', 'requiredCondition', 'readonlyCondition'], ConditionEditor);
  // 提交校验：数据必须满足的条件，也是一行一个条件
  registerModalEditor(['VerifyFormulaDate', 'VerifyFormulaNumber'], ConditionEditor);
  // 计算规则、拼接规则、数据联动：写公式
  registerModalEditor(['calculateRule', 'ShortTextStitchRouls', 'dataLinkage'], FormulaEditor);
  registerModalEditor('regularModal', RegexEditor);
  registerModalEditor('TabsHeadsSetting', TabsHeadsEditor);
  registerModalEditor('sequenceNoModal', SequenceNoEditor);
  registerModalEditor('UpdateImgNum', ImageNumEditor);
  registerModalEditor('presetButtonManage', PresetButtonsEditor);
  registerModalEditor('formMarking', FormMarkingEditor);
}

export { EditorProvider, useEditorContext } from './context';
