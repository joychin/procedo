import { DeleteOutlined, UndoOutlined } from '@ant-design/icons';
import { Alert, Button, Empty, Popconfirm, Tabs, Tag, Tooltip } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useShallow } from 'zustand/react/shallow';
import { useDesigner } from '../model/designerStore';
import { compileStyles } from './CustomStyleHost';

/**
 * 样式面板：表单级 CSS + 每个控件自己的 CSS。
 *
 * 输入框是"草稿 + 应用"模式，而不是每敲一个字符就写进文档：
 * 半截的 CSS（`.a { color:`）会让画布闪一下，撤销历史也会被拆成几十步。
 * 失焦或点「应用」时提交一次，撤销栈里就是一步。
 *
 * 面板底部实时显示编译结果里的告警（@import 被忽略之类），
 * 和真正注入页面的逻辑用的是同一个 compileStyles，看到的就是实际生效的。
 */

export function StylesPanel() {
  const { t } = useTranslation();
  const selection = useDesigner(useShallow((s) => s.selection));
  const attributes = useDesigner((s) => s.doc.attributes);
  const controls = useDesigner((s) => s.doc.controls);
  const updateAttributes = useDesigner((s) => s.updateAttributes);
  const [tab, setTab] = useState<'form' | 'control'>('form');

  const singleKey = selection.length === 1 ? selection[0]! : null;
  const control = singleKey ? controls[singleKey] : undefined;
  const controlName = control ? String(control.options.name ?? control.key) : '';

  // 选中控件时自动切到控件样式页（和属性面板的行为一致）
  useEffect(() => {
    if (selection.length === 1) setTab('control');
  }, [selection]);

  const customControlCss = useMemo(
    () => ((attributes.customControlCss ?? {}) as Record<string, string>),
    [attributes.customControlCss],
  );

  const formCss = typeof attributes.customCss === 'string' ? attributes.customCss : '';
  const controlCss = singleKey ? customControlCss[singleKey] ?? '' : '';

  const commitForm = useCallback(
    (value: string) => {
      const next = value.trim() ? value : undefined;
      if ((formCss || undefined) === next) return;
      updateAttributes({ customCss: next });
    },
    [formCss, updateAttributes],
  );

  const commitControl = useCallback(
    (value: string) => {
      if (!singleKey) return;
      const next = { ...customControlCss };
      if (value.trim()) next[singleKey] = value;
      else delete next[singleKey];
      const normalized = Object.keys(next).length > 0 ? next : undefined;
      if (JSON.stringify(customControlCss) === JSON.stringify(normalized ?? {})) return;
      updateAttributes({ customControlCss: normalized });
    },
    [customControlCss, singleKey, updateAttributes],
  );

  const warnings = useMemo(() => compileStyles(attributes, controls).warnings, [attributes, controls]);

  return (
    <div className="fd-styles">
      <p className="fd-styles__intro">{t('shell.designer.styles.intro')}</p>
      <Tabs
        size="small"
        activeKey={tab}
        onChange={(key) => setTab(key as 'form' | 'control')}
        items={[
          {
            key: 'form',
            label: t('shell.designer.styles.formTab'),
            children: (
              <CssEditor
                value={formCss}
                placeholder={t('shell.designer.styles.formPlaceholder')}
                onCommit={commitForm}
                emptyLabel={t('shell.designer.styles.formTab')}
              />
            ),
          },
          {
            key: 'control',
            label: t('shell.designer.styles.controlTab'),
            children: singleKey ? (
              <div className="fd-styles__control">
                <div className="fd-styles__control-title">
                  <Tag color="blue">{t('shell.designer.styles.current', { name: controlName })}</Tag>
                  <span className="fd-styles__hint">{t('shell.designer.styles.inherited')}</span>
                </div>
                <CssEditor
                  // 切控件时重置草稿
                  key={singleKey}
                  value={controlCss}
                  placeholder={t('shell.designer.styles.controlPlaceholder')}
                  onCommit={commitControl}
                  emptyLabel={t('shell.designer.styles.controlTab')}
                />
              </div>
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t('shell.designer.styles.pickControl')} />
            ),
          },
        ]}
      />
      {warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          className="fd-styles__warnings"
          message={t('shell.designer.styles.warningTitle', { text: warnings.map(warningMessage).join('、') })}
        />
      )}
    </div>
  );
}

function warningMessage(code: string): string {
  switch (code) {
    case 'import':
      return '@import';
    case 'expression':
      return 'expression()';
    case 'javascript-url':
      return 'javascript:';
    case 'style-tag':
      return '</style>';
    default:
      return code;
  }
}

/**
 * 一个 CSS 输入框：受控草稿 + 提交。
 * - 输入时不写文档（避免半截 CSS 和撤销历史碎裂）
 * - 失焦 / Ctrl+Enter / 点「应用」时提交
 * - 「清空」把这一段删掉，「撤销」回到文档里的当前值
 */
function CssEditor({
  value,
  placeholder,
  onCommit,
  emptyLabel,
}: {
  value: string;
  placeholder: string;
  onCommit: (next: string) => void;
  emptyLabel: string;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(value);
  // 文档里的值在外面变了（撤销、导入、切换文档）就同步回来
  useEffect(() => setDraft(value), [value]);

  const dirty = draft !== value;
  const apply = useCallback(() => {
    if (dirty) onCommit(draft);
  }, [dirty, draft, onCommit]);

  return (
    <div className="fd-styles__editor">
      <textarea
        className="fd-styles__textarea"
        spellCheck={false}
        value={draft}
        placeholder={placeholder}
        aria-label={emptyLabel}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={apply}
        onKeyDown={(event) => {
          if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
            event.preventDefault();
            apply();
          }
        }}
      />
      <div className="fd-styles__actions">
        <Button size="small" type="primary" disabled={!dirty} onClick={apply}>
          {t('shell.designer.styles.apply')}
        </Button>
        <Tooltip title={t('shell.designer.styles.reset')}>
          <Popconfirm title={t('shell.designer.styles.reset')} onConfirm={() => onCommit('')} okText={t('shell.common.confirm')} cancelText={t('shell.common.cancel')}>
            <Button size="small" icon={<DeleteOutlined />} disabled={!draft && !value} />
          </Popconfirm>
        </Tooltip>
        <Tooltip title={t('shell.designer.styles.apply')}>
          <Button size="small" icon={<UndoOutlined />} disabled={!dirty} onClick={() => setDraft(value)} />
        </Tooltip>
        <span className="fd-styles__status">{dirty ? t('shell.designer.unsaved') : ''}</span>
      </div>
    </div>
  );
}
