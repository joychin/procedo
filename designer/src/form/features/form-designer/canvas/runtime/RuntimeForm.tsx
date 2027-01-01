import { App as AntdApp, Button } from 'antd';
import { memo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useStore } from 'zustand';
import type { DataItem, SheetContent, SheetViewType } from '@/spec/types';
import { spanOf } from '../../model/layoutOps';
import { useDataLocale } from '../../model/options';
import { CustomStyleHost, formScopeClass } from '../../styles/CustomStyleHost';
import { AbstractControl } from '../AbstractControl';
import { containerFrame } from '../containerFrame';
import { FormDocContext } from '../FormDocContext';
import { RuntimeContext, RuntimeField, useRuntime } from './RuntimeField';
import type { RuntimeStore } from './runtimeStore';
import { createRuntime } from './runtimeStore';

/**
 * 可交互预览：和画布用同一套"标签 + 控件"排版，但控件可以真的输入，
 * 显示 / 必填 / 只读条件和计算规则会实时生效，最后能做一遍必填校验。
 *
 * 文档由调用方传进来（`doc`），不从设计器 store 里读：设计器预览传当前草稿，
 * 已发布版本预览传"DSL 编译出来的文档"。同一个渲染器吃两种来源，这正是解释器路线要的。
 */
export function RuntimeForm({
  doc,
  view,
  fields,
}: {
  doc: SheetContent;
  view: SheetViewType;
  /** 模型字段（字段级必填/校验规则）：传了就在预览里和控件级规则合并生效 */
  fields?: readonly DataItem[];
}) {
  const { t } = useTranslation();
  const { message } = AntdApp.useApp();
  const scope = formScopeClass(doc.attributes.code);
  // 预览期间文档不会变，取值状态每次进入预览新建一份
  const [runtime] = useState(() => createRuntime(doc, fields));

  const submit = () => {
    const passed = runtime.getState().validate();
    if (passed) message.success(t('shell.designer.preview.passed'));
    else {
      message.warning(t('shell.designer.preview.hasErrors'));
      document.querySelector('.fd-runtime__error')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
  };

  return (
    <FormDocContext.Provider value={doc}>
      <RuntimeContext.Provider value={runtime}>
        <div className={`fd-form fd-form--preview fd-form--${view} ${scope}`}>
          {/* 预览里的样式和设计器完全一致：同一份 CSS、同一套作用域前缀 */}
          <CustomStyleHost attributes={doc.attributes} controls={doc.controls} />
          <RuntimeGrid doc={doc} view={view} />
          <div className="fd-runtime__actions">
            <Button type="primary" onClick={submit}>
              {t('shell.designer.preview.submit')}
            </Button>
            <Button onClick={() => runtime.getState().reset()}>{t('shell.designer.preview.reset')}</Button>
            <span className="fd-runtime__note">{t('shell.designer.preview.note')}</span>
          </div>
        </div>
      </RuntimeContext.Provider>
    </FormDocContext.Provider>
  );
}

function RuntimeGrid({ doc, parentKey, view }: { doc: SheetContent; parentKey?: string; view: SheetViewType }) {
  const rows = (parentKey ? doc.controls[parentKey]?.layout : doc.layout) ?? NO_ROWS;
  const renderNested = (key: string) => <RuntimeGrid key={key} doc={doc} parentKey={key} view={view} />;
  return (
    <>
      {rows.map((row, rowIndex) => (
        <div key={rowIndex} className="fd-row fd-row--preview">
          {row.map((key) => (
            <RuntimeItem key={key} doc={doc} controlKey={key} view={view} renderNested={renderNested} />
          ))}
        </div>
      ))}
    </>
  );
}

const NO_ROWS: string[][] = [];

const RuntimeItem = memo(function RuntimeItem({
  doc,
  controlKey,
  view,
  renderNested,
}: {
  doc: SheetContent;
  controlKey: string;
  view: SheetViewType;
  renderNested: (parentKey: string) => ReactNode;
}) {
  const runtime = useRuntime();
  const control = doc.controls[controlKey];
  const span = spanOf(control, view);
  const layoutType = doc.attributes.layoutType;
  const locale = useDataLocale();
  // 配了显示条件的控件按条件显隐；必填星号按必填条件算
  const visible = useRuleFlag(runtime, controlKey, 'visible');
  const required = useRuleFlag(runtime, controlKey, 'required');
  if (!control || !visible) return null;
  const width = `${(span / 24) * 100}%`;
  return (
    <div className="fd-item" data-control-key={controlKey} style={{ flex: `0 0 ${width}`, maxWidth: width }}>
      <div className="fd-item__box fd-item__box--preview">
        <AbstractControl control={control} view={view} locale={locale} layoutType={layoutType} required={required}>
          {containerFrame(control, false, renderNested) ?? <RuntimeField control={control} view={view} />}
        </AbstractControl>
      </div>
    </div>
  );
});

/** 每个字段只订阅和自己有关的一个真假值；规则里没有的按"显示、不必填"算 */
function useRuleFlag(runtime: RuntimeStore, key: string, flag: 'visible' | 'required'): boolean {
  return useStore(runtime, (s) => (flag === 'visible' ? s.rules[key]?.visible !== false : s.rules[key]?.required === true));
}
