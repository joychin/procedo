import { CloseOutlined, CopyOutlined, DownloadOutlined, ImportOutlined } from '@ant-design/icons';
import { App as AntdApp, Alert, Button, Drawer, Segmented, Space, Tag, Tooltip, Typography } from 'antd';
import { useCallback, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useShallow } from 'zustand/react/shallow';
import { useDesigner } from '../model/designerStore';
import { useWorkspace } from '@/data/workspaceStore';
import { fromDsl, reviewImportedDoc } from '../dsl/fromDsl';
import { migrateDsl } from '../dsl/migrate';
import { toDsl, toDslJson } from '../dsl/toDsl';
import type { DslDiagnostic } from '../dsl/types';
import { compileForm } from '../runtime/compileForm';

/**
 * 表单 DSL 面板：把画布实时翻译成 DSL，可以复制 / 下载，也可以把一份 DSL 导入回画布。
 *
 * 两个方向都复用 dsl/ 里的纯函数；这个组件只负责"显示、收集输入、确认后写回 store"。
 * 导入是一次性替换整张画布，所以做成"先校验、列出诊断、确认后才落地"，失败不动现有内容。
 */
export function DslDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const { message, modal } = AntdApp.useApp();
  const [tab, setTab] = useState<'view' | 'import' | 'runtime'>('view');
  const [importText, setImportText] = useState('');
  const fileRef = useRef<HTMLInputElement | null>(null);

  const attributes = useDesigner(useShallow((s) => s.doc.attributes));
  const controls = useDesigner((s) => s.doc.controls);
  const layout = useDesigner((s) => s.doc.layout);

  // 实时导出：画布一变这里就跟着变
  const exported = useMemo(() => {
    const { dsl, diagnostics } = toDsl({ attributes, controls, layout }, {});
    return { dsl, text: toDslJson(dsl), diagnostics };
  }, [attributes, controls, layout]);

  const nodeCount = useMemo(() => Object.keys(controls).length, [controls]);
  const pluginAlert = exported.dsl.plugins?.length ?? 0;

  // 运行时表单产物（与保存时写进表单记录 compiled 的是同一个纯函数）。
  // 带上 schema 的字段（模型字段 / 旧口径表单数据项）：字段级必填、默认值同样生效
  const schemaItems = useWorkspace(
    useShallow((s) => s.workspace.dataItems.filter((item) => item.schemaCode === attributes.schemaCode)),
  );
  const compiled = useMemo(
    () => compileForm({ attributes, controls, layout }, schemaItems),
    [attributes, controls, layout, schemaItems],
  );
  const runtimeText = useMemo(() => JSON.stringify(compiled, null, 2), [compiled]);

  const copy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(exported.text);
      message.success(t('shell.designer.dsl.copied'));
    } catch {
      // 剪贴板不可用（非 https / 权限被拒）时把文本选中，让用户自己复制
      message.info(t('shell.designer.dsl.copied'));
    }
  }, [exported.text, message, t]);

  const download = useCallback(() => {
    const blob = new Blob([exported.text], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${attributes.code || 'form'}.dsl.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }, [exported.text, attributes.code]);

  const onPickFile = useCallback(async (file: File | undefined) => {
    if (!file) return;
    setImportText(await file.text());
  }, []);

  const applyImport = useCallback(() => {
    const text = importText.trim();
    if (!text) {
      message.warning(t('shell.designer.dsl.importNothing'));
      return;
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch {
      message.error(t('shell.designer.dsl.importInvalidJson'));
      return;
    }
    // 先走一遍迁移和转换：错误多到根本没有控件时直接拦下，不动现有内容
    const migrated = migrateDsl(parsed);
    const result = fromDsl(migrated.dsl);
    const review = reviewImportedDoc(result.doc);
    const diagnostics = [...result.diagnostics, ...review];
    const errors = diagnostics.filter((item) => item.level === 'error');
    const warnings = diagnostics.filter((item) => item.level === 'warning');
    const controlCount = Object.keys(result.doc.controls).length;

    if (controlCount === 0 && errors.length > 0) {
      showDiagnostics(modal, t, diagnostics);
      return;
    }

    modal.confirm({
      title: t('shell.designer.dsl.importTitle'),
      width: 560,
      content: <ImportSummary controlCount={controlCount} errors={errors} warnings={warnings} diagnostics={diagnostics} />,
      okText: t('shell.designer.dsl.importApply'),
      cancelText: t('shell.designer.dsl.importCancel'),
      okButtonProps: { danger: true },
      onOk: () => {
        // 导入是一次性替换：用撤销栈记一步，导错了还能 Ctrl+Z 找回
        useDesigner.getState().update((doc) => {
          doc.attributes = { ...doc.attributes, ...result.doc.attributes };
          doc.controls = result.doc.controls;
          doc.layout = result.doc.layout;
        });
        useDesigner.getState().clearSelection();
        message.success(t('shell.designer.dsl.importDone'));
        onClose();
      },
    });
  }, [importText, message, modal, onClose, t]);

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={720}
      title={
        <Space size={8}>
          <span>{t('shell.designer.dsl.title')}</span>
          <Tag color="blue">{`v${exported.dsl.version}`}</Tag>
          <span className="fd-dsl__count">{t('shell.designer.dsl.nodeCount', { n: nodeCount })}</span>
        </Space>
      }
      extra={
        <Space>
          <Segmented
            size="small"
            value={tab}
            onChange={(next) => setTab(next as 'view' | 'import' | 'runtime')}
            options={[
              { value: 'view', label: t('shell.designer.dsl.title') },
              { value: 'import', label: t('shell.designer.dsl.import') },
              { value: 'runtime', label: '运行时产物' },
            ]}
          />
          {tab === 'view' && (
            <>
              <Tooltip title={t('shell.designer.dsl.copy')}>
                <Button icon={<CopyOutlined />} onClick={() => void copy()} />
              </Tooltip>
              <Tooltip title={t('shell.designer.dsl.download')}>
                <Button icon={<DownloadOutlined />} onClick={download} />
              </Tooltip>
            </>
          )}
          {tab === 'runtime' && (
            <Tooltip title="复制运行时产物 JSON">
              <Button
                icon={<CopyOutlined />}
                onClick={() => {
                  void navigator.clipboard.writeText(runtimeText).catch(() => undefined);
                  message.success('已复制');
                }}
              />
            </Tooltip>
          )}
          {tab === 'import' && (
            <Button type="primary" icon={<ImportOutlined />} onClick={applyImport} disabled={!importText.trim()}>
              {t('shell.designer.dsl.importApply')}
            </Button>
          )}
        </Space>
      }
    >
      {tab === 'runtime' ? (
        <div className="fd-dsl">
          <Alert
            type="info"
            showIcon
            message="运行时表单产物（input + form_layout v1）：保存表单时随记录落盘，宿主经 /api/forms/{code}/runtime 取给 PUIForm 渲染。"
          />
          {compiled.diagnostics.length > 0 && (
            <ul className="fd-dsl__diagnostics">
              {compiled.diagnostics.map((item, index) => (
                <li key={`${item.code}-${index}`} className={`fd-dsl__diagnostic fd-dsl__diagnostic--${item.level}`}>
                  <Tag color={item.level === 'error' ? 'red' : 'orange'}>{item.level === 'error' ? '错误' : '提示'}</Tag>
                  {item.message}
                </li>
              ))}
            </ul>
          )}
          <pre className="fd-dsl__code" data-testid="runtime-output">
            {runtimeText}
          </pre>
        </div>
      ) : tab === 'view' ? (
        <div className="fd-dsl">
          <Alert
            type="info"
            showIcon
            message={t('shell.designer.dsl.readonlyHint')}
            action={pluginAlert ? <Tag color="geekblue">{t('shell.designer.dsl.pluginDeps', { n: pluginAlert })}</Tag> : null}
          />
          <pre className="fd-dsl__code" data-testid="dsl-output">
            {exported.text}
          </pre>
        </div>
      ) : (
        <div className="fd-dsl">
          <Typography.Paragraph type="secondary">{t('shell.designer.dsl.importHint')}</Typography.Paragraph>
          <Space className="fd-dsl__actions">
            <input
              ref={fileRef}
              type="file"
              accept="application/json,.json"
              hidden
              onChange={(e) => void onPickFile(e.target.files?.[0])}
            />
            <Button onClick={() => fileRef.current?.click()}>{t('shell.designer.dsl.importFromFile')}</Button>
            {importText && (
              <Button
                icon={<CloseOutlined />}
                onClick={() => {
                  setImportText('');
                  if (fileRef.current) fileRef.current.value = '';
                }}
              >
                {t('shell.designer.dsl.importCancel')}
              </Button>
            )}
          </Space>
          <textarea
            className="fd-dsl__input"
            value={importText}
            spellCheck={false}
            placeholder='{ "$schema": "...", "version": 1, "form": { "name": "..." }, "children": [] }'
            onChange={(e) => setImportText(e.target.value)}
          />
        </div>
      )}
    </Drawer>
  );
}

function ImportSummary({
  controlCount,
  errors,
  warnings,
  diagnostics,
}: {
  controlCount: number;
  errors: DslDiagnostic[];
  warnings: DslDiagnostic[];
  diagnostics: DslDiagnostic[];
}) {
  const { t } = useTranslation();
  return (
    <div className="fd-dsl__summary">
      <div>{t('shell.designer.dsl.nodeCount', { n: controlCount })}</div>
      {errors.length > 0 && <Alert type="error" showIcon message={t('shell.designer.dsl.importErrors', { n: errors.length })} />}
      {warnings.length > 0 && <Alert type="warning" showIcon message={t('shell.designer.dsl.importWarnings', { n: warnings.length })} />}
      {diagnostics.length > 0 && (
        <ul className="fd-dsl__diagnostics">
          {diagnostics.slice(0, 30).map((item, index) => (
            <li key={`${item.code}-${index}`} className={`fd-dsl__diagnostic fd-dsl__diagnostic--${item.level}`}>
              <Tag color={item.level === 'error' ? 'red' : item.level === 'warning' ? 'orange' : 'blue'}>{t(`shell.designer.dsl.level.${item.level}`)}</Tag>
              {item.message}
              {item.path && <code className="fd-dsl__path">{item.path}</code>}
            </li>
          ))}
          {diagnostics.length > 30 && <li>……</li>}
        </ul>
      )}
    </div>
  );
}

function showDiagnostics(modal: ReturnType<typeof AntdApp.useApp>['modal'], t: (key: string, options?: Record<string, unknown>) => string, diagnostics: DslDiagnostic[]): void {
  modal.error({
    title: t('shell.designer.dsl.importFailed'),
    width: 560,
    content: (
      <ul className="fd-dsl__diagnostics">
        {diagnostics.slice(0, 30).map((item, index) => (
          <li key={`${item.code}-${index}`} className={`fd-dsl__diagnostic fd-dsl__diagnostic--${item.level}`}>
            {item.message}
            {item.path && <code className="fd-dsl__path">{item.path}</code>}
          </li>
        ))}
      </ul>
    ),
  });
}
