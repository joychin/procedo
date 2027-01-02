import { ArrowLeftOutlined, CodeOutlined, EyeOutlined, HistoryOutlined, QuestionCircleOutlined, RedoOutlined, UndoOutlined } from '@ant-design/icons';
import { App as AntdApp, Alert, Button, Input, Modal, Result, Segmented, Spin, Tooltip } from 'antd';
import { Fragment, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useTf } from '@/app/i18nUtils';
import { useWorkspace } from '@/data/workspaceStore';
import type { DataItem, ControlTypeId, SheetViewType } from '@/spec/types';
import { PropertyModalHost } from '@/ui/property/ModalHost';
import { DesignerDnd } from './canvas/Designer';
import { RuntimeForm } from './canvas/runtime/RuntimeForm';
import { IconFont } from './canvas/IconFont';
import { DslDrawer } from './dsl/DslDrawer';
import { roundTripDoc } from './dsl/published';
import { registerFormDesignerEditors } from './editors';
import { demoPlugins } from './plugins/demo';
import { registerControlPlugins } from './plugins/registry';
import { pendingDataItems, useSchemaDataItems } from './model/dataItems';
import { createControl, defaultControlType } from './model/factory';
import type { DropTarget } from './model/layoutOps';
import { useDesigner } from './model/designerStore';
import { DesignerBody } from './DesignerBody';
import { SchemaEditorProvider } from './SchemaEditorProvider';
import { VersionsDrawer } from './VersionsDrawer';
import { useDesignerShortcuts } from './useDesignerShortcuts';
import { useShell } from '../../../shellStore';
import './form-designer.css';

const PAGE = 'languages.Apps.FormDesignPage';
/** 停止操作这么久之后自动把草稿写进本地存储 */
const AUTOSAVE_DELAY_MS = 800;

registerFormDesignerEditors();

// 示例扩展控件。真实项目里这里是 `import('./plugins/xxx')` 或从远端加载插件包；
// 注册是幂等的，热更新时重复执行也没关系（同 id 覆盖）。
registerControlPlugins(demoPlugins);

/**
 * 把设计器里的文档写进工作区（连同还没落盘的数据项）。返回 false 表示没写成功。
 * 没有改动时什么都不做。
 */
async function persistDesigner(schemaCode: string): Promise<boolean> {
  const designer = useDesigner.getState();
  if (!designer.sheetCode || !designer.dirty) return true;
  const doc = designer.doc;
  const workspace = useWorkspace.getState();
  const pending = pendingDataItems(doc.controls, schemaCode, workspace.workspace.dataItems).map((item) => {
    const saved: DataItem = { ...item };
    delete saved.pending;
    return saved;
  });
  try {
    if (pending.length > 0) await workspace.upsertDataItems(schemaCode, pending);
    // 存一份拷贝：工作区那边会把写进去的数据冻结，不希望反过来冻住正在编辑的文档
    await workspace.saveSheetDraft(designer.sheetCode, structuredClone(doc));
    // 写入期间又有新改动时不把脏标记清掉，下一次自动保存会接着写
    if (useDesigner.getState().doc === doc) useDesigner.getState().markSaved();
    return true;
  } catch {
    return false;
  }
}

export function FormDesignerPage({ sheetCode, onExit }: { sheetCode: string; onExit: () => void }) {
  const tf = useTf();
  const { t } = useTranslation();
  const { message, modal } = AntdApp.useApp();

  const workspaceStatus = useWorkspace((s) => s.status);
  // schemaCode = 所属模型 code（模型驱动：字段面板列模型字段）；旧口径才是流程 code / 表单 code
  const schemaCode = useWorkspace(
    (s) => s.workspace.sheets.find((item) => item.code === sheetCode)?.schemaCode ?? '',
  );
  // 所属模型（模型驱动：表单字段来自模型）——头部 chip 可跳模型设计
  const modelCode = useWorkspace((s) => s.records.find((r) => r.code === sheetCode)?.model_code ?? '');
  const modelName = useWorkspace((s) => s.models.find((m) => m.code === modelCode)?.name ?? modelCode);
  const openModel = useShell((s) => s.openModel);
  const versionCount = useWorkspace((s) => s.records.find((r) => r.code === sheetCode)?.sheet.history.length ?? 0);
  // 下面这些选择器都不会在每次编辑文档时变化，所以输入属性不会让整个页面重渲染
  const loadedCode = useDesigner((s) => s.sheetCode);
  const title = useDesigner((s) => s.doc.attributes.name);
  const dirty = useDesigner((s) => s.dirty);
  const view = useDesigner((s) => s.view);
  const canUndo = useDesigner((s) => s.past.length > 0);
  const canRedo = useDesigner((s) => s.future.length > 0);

  const [missing, setMissing] = useState(false);
  const [preview, setPreview] = useState<SheetViewType | null>(null);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [dslOpen, setDslOpen] = useState(false);
  const [versionsOpen, setVersionsOpen] = useState(false);

  const ready = loadedCode === sheetCode;
  // 外壳双模式都保持挂载:只在表单模式接管键盘,否则 Delete/Ctrl+Z 会漏到流程画布
  const shellMode = useShell((s) => s.mode);
  useDesignerShortcuts(ready && preview === null && shellMode === 'form');

  // 工作区就绪后按路由装载表单。之后这份表单在工作区里再变（自动保存写回）也不重新装载，否则会冲掉撤销历史。
  useEffect(() => {
    if (workspaceStatus !== 'ready') return;
    const record = useWorkspace.getState().workspace.sheets.find((item) => item.code === sheetCode);
    if (record) useDesigner.getState().load(record.code, record.draft);
    else setMissing(true);
  }, [workspaceStatus, sheetCode]);

  useEffect(() => {
    setPreview(null);
  }, [sheetCode]);

  // 自动保存：直接订阅 store，不经过组件状态
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const unsubscribe = useDesigner.subscribe((state, prev) => {
      if (state.sheetCode !== sheetCode || state.lastEditAt === prev.lastEditAt) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        void persistDesigner(schemaCode);
      }, AUTOSAVE_DELAY_MS);
    });
    // 离开页面时如果还有没写完的改动，尽力补写一次
    return () => {
      unsubscribe();
      clearTimeout(timer);
      const designer = useDesigner.getState();
      if (designer.sheetCode === sheetCode && designer.dirty) void persistDesigner(schemaCode);
    };
  }, [sheetCode, schemaCode]);

  // 刷新或关闭标签页：改动还没写到本地时的标准提示
  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      const designer = useDesigner.getState();
      if (designer.sheetCode !== sheetCode || !designer.dirty) return;
      void persistDesigner(schemaCode);
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [sheetCode, schemaCode]);

  const addControl = useCallback(
    (type: ControlTypeId, dataItem: DataItem | undefined, target: DropTarget | null) => {
      const store = useDesigner.getState();
      const { control, children } = createControl({ type, framework: store.doc.attributes.formFramework, dataItem });
      if (store.doc.controls[control.key]) {
        // 系统数据项（创建人、单据号……）在表单里只能有一个控件
        store.selectKey(control.key);
        message.info(t('shell.designer.controlExists'));
        return;
      }
      // 标签页的每一页是跟着标签页一起进来的子控件
      store.insertControl(control, target, children);
    },
    [message, t],
  );

  const dropPalette = useCallback(
    (type: ControlTypeId, target: DropTarget | null) => {
      // 系统类控件（单据号、创建人……）绑定业务模型自带的系统数据项
      const systemItem = useWorkspace
        .getState()
        .workspace.dataItems.find((item) => item.schemaCode === schemaCode && item.isSystem && item.controlType === type);
      addControl(type, systemItem, target);
    },
    [schemaCode, addControl],
  );

  const dropDataItem = useCallback(
    (item: DataItem, target: DropTarget | null) => {
      addControl(item.controlType ?? defaultControlType(item.propertyType), item, target);
    },
    [addControl],
  );

  const save = useCallback(async (): Promise<boolean> => {
    if (!useDesigner.getState().dirty) return true;
    setSaving(true);
    const ok = await persistDesigner(schemaCode);
    setSaving(false);
    return ok;
  }, [schemaCode]);

  // 左侧面板"单击添加"的回调：保持引用稳定，面板才是 memo 的
  const addAtEnd = useCallback((type: ControlTypeId) => dropPalette(type, null), [dropPalette]);
  const addDataItemAtEnd = useCallback((item: DataItem) => dropDataItem(item, null), [dropDataItem]);
  // 这个元素也要保持引用稳定：页面层因为"有没有未保存的修改"之类的状态重渲染时，
  // 不能把 DesignerDnd（连同里面的 dnd-kit 上下文、整张画布）带着一起重渲染。
  const designerBody = useMemo(
    () => <DesignerBody onAdd={addAtEnd} onAddDataItem={addDataItemAtEnd} />,
    [addAtEnd, addDataItemAtEnd],
  );

  const onBack = async () => {
    // 草稿是自动保存的，正常情况下离开前只需要把最后这一下补上
    const ok = await save();
    if (ok) {
      onExit();
      return;
    }
    modal.confirm({
      title: t('shell.designer.leaveTitle'),
      content: t('shell.designer.leaveContent'),
      okText: t('shell.designer.leaveAnyway'),
      cancelText: t('shell.common.cancel'),
      okButtonProps: { danger: true },
      onOk: () => onExit(),
    });
  };

  const onPublish = () => {
    const code = useDesigner.getState().sheetCode;
    if (!code) return;
    // 发布备注（可选）：写进版本快照，版本历史列表里看得到
    let remarks = '';
    modal.confirm({
      title: '发布表单',
      content: (
        <div>
          <p>发布会把当前草稿记为一个版本快照（含表单 DSL 与运行时产物），版本历史里可预览、可恢复。</p>
          <Input
            placeholder="版本备注（可选，显示在版本历史里）"
            maxLength={100}
            onChange={(e) => {
              remarks = e.target.value;
            }}
          />
        </div>
      ),
      okText: '发布',
      cancelText: '取消',
      onOk: async () => {
        if (!(await persistDesigner(schemaCode))) {
          message.error(t('shell.designer.saveFailed'));
          return;
        }
        setPublishing(true);
        try {
          const version = await useWorkspace.getState().publishSheet(code, remarks.trim() || undefined);
          message.success(tf(`${PAGE}.successTips.versionFormPublish`, { version: version.version }));
        } finally {
          setPublishing(false);
        }
      },
    });
  };

  if (!ready) {
    if (missing) {
      return (
        <Result
          status="404"
          title={t('shell.designer.notFound')}
          extra={
            <Button type="primary" onClick={() => void onExit()}>
              {t('shell.designer.back')}
            </Button>
          }
        />
      );
    }
    return (
      <div className="fd-loading">
        <Spin />
      </div>
    );
  }

  const statusText = saving ? t('shell.designer.saving') : dirty ? t('shell.designer.unsaved') : t('shell.designer.saved');
  const viewOptions: Array<{ value: SheetViewType; label: ReactNode }> = [
    { value: 'web', label: <ViewIcon icon="h-icon-all-pc-o" title={tf(`${PAGE}.webDesign`)} /> },
    { value: 'mobile', label: <ViewIcon icon="h-icon-all-mobile-o" title={tf(`${PAGE}.mobileDesign`)} /> },
  ];

  return (
    <div className="fd-page">
      <header className="fd-header">
        <Tooltip title={t('shell.designer.back')}>
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={() => void onBack()} />
        </Tooltip>
        <h1 className="fd-header__title">{title}</h1>
        <span className="fd-header__status" role="status">
          {statusText}
        </span>
        {modelCode && (
          <button
            className="chip"
            onClick={() => openModel(modelCode)}
            title="所属模型：表单字段来自模型，点击打开模型设计"
          >
            模型 · {modelName}
          </button>
        )}
        <div className="fd-header__spacer" />
        <Tooltip title={`${t('shell.designer.undo')} (Ctrl+Z)`}>
          <Button type="text" icon={<UndoOutlined />} disabled={!canUndo} onClick={() => useDesigner.getState().undo()} />
        </Tooltip>
        <Tooltip title={`${t('shell.designer.redo')} (Ctrl+Y)`}>
          <Button type="text" icon={<RedoOutlined />} disabled={!canRedo} onClick={() => useDesigner.getState().redo()} />
        </Tooltip>
        <span className="fd-header__divider" />
        <Segmented value={view} options={viewOptions} onChange={(next) => useDesigner.getState().setView(next as SheetViewType)} />
        <Tooltip title={t('shell.designer.dsl.title')}>
          <Button icon={<CodeOutlined />} onClick={() => setDslOpen(true)}>
            {t('shell.designer.dsl.open')}
          </Button>
        </Tooltip>
        <Button icon={<EyeOutlined />} onClick={() => setPreview(view)}>
          {tf(`${PAGE}.preview`)}
        </Button>
        <Tooltip title="发布快照列表：可只读预览或恢复为草稿">
          <Button icon={<HistoryOutlined />} onClick={() => setVersionsOpen(true)}>
            版本历史{versionCount > 0 ? ` (${versionCount})` : ''}
          </Button>
        </Tooltip>
        <span className="fd-header__divider" />
        <Tooltip title={t('shell.designer.shortcuts')}>
          <Button type="text" icon={<QuestionCircleOutlined />} onClick={() => setHelpOpen(true)} />
        </Tooltip>
        <Button loading={saving} onClick={() => void save()}>
          {tf(`${PAGE}.save`)}
        </Button>
        <Button type="primary" loading={publishing} onClick={onPublish}>
          {tf(`${PAGE}.publish`)}
        </Button>
      </header>

      <SchemaEditorProvider schemaCode={schemaCode}>
        <PropertyModalHost>
          {preview ? (
            <div className="fd-preview">
              <div className="fd-preview__bar">
                <Segmented value={preview} options={viewOptions} onChange={(next) => setPreview(next as SheetViewType)} />
                <Button onClick={() => setPreview(null)}>{t('shell.designer.exitPreview')}</Button>
              </div>
              <div className={`fd-preview__stage fd-preview__stage--${preview}`}>
                <DesignerPreview view={preview} schemaCode={schemaCode} />
              </div>
            </div>
          ) : (
            <DesignerDnd onDropPalette={dropPalette} onDropDataItem={dropDataItem}>{designerBody}</DesignerDnd>
          )}
        </PropertyModalHost>
      </SchemaEditorProvider>

      <Modal open={helpOpen} title={t('shell.designer.shortcutsTitle')} footer={null} onCancel={() => setHelpOpen(false)}>
        <ShortcutRows />
      </Modal>

      <DslDrawer open={dslOpen} onClose={() => setDslOpen(false)} />
      <VersionsDrawer open={versionsOpen} onClose={() => setVersionsOpen(false)} sheetCode={sheetCode} />
    </div>
  );
}

function ViewIcon({ icon, title }: { icon: string; title: string }) {
  return (
    <span className="fd-header__viewicon" title={title}>
      <IconFont type={icon} />
    </span>
  );
}

/**
 * 设计器预览：订阅当前草稿，先编译成 DSL 再回读成文档来渲染。
 *
 * 这样"预览里看到的"和"发布出去的那份东西"是同一个产物（DSL），
 * 而不是两套渲染路径各说各话。编译时发现的问题就地提示，不打断设计。
 * 单独一个组件是为了让"订阅 doc"只发生在预览期间——页面本身不能订阅 doc，
 * 否则每次编辑都会把整页（连同画布）带着重渲染。
 */
function DesignerPreview({ view, schemaCode }: { view: SheetViewType; schemaCode: string }) {
  const { t } = useTranslation();
  const doc = useDesigner((s) => s.doc);
  // 模型字段级规则（必填/校验）：预览与运行时产物同口径合并生效
  const fields = useSchemaDataItems(schemaCode);
  const { doc: previewDoc, diagnostics, fellBack } = useMemo(() => roundTripDoc(doc), [doc]);
  const warnings = diagnostics.filter((item) => item.level !== 'error');
  return (
    <>
      {fellBack && <Alert type="warning" showIcon message={t('shell.designer.preview.fellBack')} />}
      {!fellBack && warnings.length > 0 && (
        <Alert type="info" showIcon message={t('shell.designer.preview.dslWarnings')} description={warnings.map((item) => item.message).join('；')} />
      )}
      <RuntimeForm doc={previewDoc} view={view} fields={fields} />
    </>
  );
}

function ShortcutRows() {
  const { t } = useTranslation();
  const rows: Array<[string[], string]> = [
    [['Ctrl', 'Z'], t('shell.designer.shortcutsUndo')],
    [['Ctrl', 'Shift', 'Z'], t('shell.designer.shortcutsRedo')],
    [['Ctrl', 'Y'], t('shell.designer.shortcutsRedo')],
    [['Delete'], t('shell.designer.shortcutsDelete')],
    [['Ctrl', 'C'], t('shell.designer.shortcutsCopy')],
    [['Ctrl', 'X'], t('shell.designer.shortcutsCut')],
    [['Ctrl', 'V'], t('shell.designer.shortcutsPaste')],
    [['Ctrl', 'D'], t('shell.designer.shortcutsDuplicate')],
    [['Esc'], t('shell.designer.shortcutsEsc')],
  ];
  return (
    <div className="fd-shortcuts">
      {rows.map(([keys, text]) => (
        <div key={keys.join('+')} className="fd-shortcuts__row">
          <span className="fd-shortcuts__keys">
            {keys.map((key, i) => (
              <Fragment key={key}>
                {i > 0 && <span className="fd-shortcuts__plus">+</span>}
                <kbd>{key}</kbd>
              </Fragment>
            ))}
          </span>
          <span>{text}</span>
        </div>
      ))}
      <div className="fd-shortcuts__tip">{t('shell.designer.shortcutsMultiselect')}</div>
      <div className="fd-shortcuts__tip">{t('shell.designer.shortcutsRowSplit')}</div>
    </div>
  );
}
