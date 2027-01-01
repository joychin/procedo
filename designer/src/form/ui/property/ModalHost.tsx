import { createContext, useContext, useMemo, useState, type ComponentType, type ReactNode } from 'react';
import { Button, Modal, Space } from 'antd';

/**
 * 弹窗型属性的宿主。描述符里 inputMethod = Modal / CustomModal 的属性，点击"设置"后在这里打开编辑器。
 * 编辑器按 attrType（如 radioOption、showRule）注册，可以读写整个控件的 options。
 */

/** 编辑器读写的是控件（或表单）的全部属性值 */
export interface ModalEditorProps {
  values: Record<string, unknown>;
  /** 把改动合并进编辑中的草稿；点"确定"时整份草稿写回文档 */
  commit: (patch: Record<string, unknown>) => void;
  /** 当前语言（数据里的语言标识，如 zh） */
  locale: string;
  /** 正在编辑的属性名（有的编辑器要按属性名决定写回哪个字段） */
  fieldKey?: string;
}

export type ModalEditorComponent = ComponentType<ModalEditorProps>;

interface OpenRequest {
  title: string;
  fieldKey?: string;
  editor: ModalEditorComponent;
  values: Record<string, unknown>;
  onOk: (patch: Record<string, unknown>) => void;
}

interface ModalHostApi {
  /** 没有注册对应编辑器时返回 false */
  open: (req: Omit<OpenRequest, 'editor'> & { editor?: ModalEditorComponent; attrType: string }) => boolean;
}

const ModalHostContext = createContext<ModalHostApi | null>(null);

export function usePropertyModal(): ModalHostApi {
  const api = useContext(ModalHostContext);
  if (!api) throw new Error('usePropertyModal 必须在 <PropertyModalHost> 内使用');
  return api;
}

const registry = new Map<string, ModalEditorComponent>();

export function registerModalEditor(attrTypes: string | string[], editor: ModalEditorComponent): void {
  for (const type of Array.isArray(attrTypes) ? attrTypes : [attrTypes]) registry.set(type, editor);
}

export function getModalEditor(attrType: string): ModalEditorComponent | undefined {
  return registry.get(attrType);
}

export function PropertyModalHost({ children }: { children: ReactNode }) {
  const [request, setRequest] = useState<(OpenRequest & { seq: number }) | null>(null);

  const api = useMemo<ModalHostApi>(
    () => ({
      open: (req) => {
        const editor = req.editor ?? getModalEditor(req.attrType);
        if (!editor) return false;
        setRequest({ ...req, editor, seq: Date.now() });
        return true;
      },
    }),
    [],
  );

  const Editor = request?.editor;
  const close = () => setRequest(null);

  return (
    <ModalHostContext.Provider value={api}>
      {children}
      <Modal open={request !== null} title={request?.title} width={640} footer={null} destroyOnHidden onCancel={close}>
        {request && Editor && (
          <EditorFrame
            key={request.seq}
            editor={Editor}
            values={request.values}
            onCancel={close}
            fieldKey={request.fieldKey}
            onOk={(draft) => {
              request.onOk(draft);
              close();
            }}
          />
        )}
      </Modal>
    </ModalHostContext.Provider>
  );
}

/** 给编辑器套上"确定 / 取消"的底栏。编辑过程改的是草稿，点确定才写回。 */
function EditorFrame({
  editor: Editor,
  values,
  fieldKey,
  onOk,
  onCancel,
}: {
  editor: ModalEditorComponent;
  values: Record<string, unknown>;
  fieldKey?: string;
  onOk: (draft: Record<string, unknown>) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<Record<string, unknown>>(() => JSON.parse(JSON.stringify(values)));
  return (
    <div className="prop-modal-editor">
      <Editor
        values={draft}
        locale="zh"
        fieldKey={fieldKey}
        commit={(patch) => setDraft((prev) => ({ ...prev, ...patch }))}
      />
      <div className="prop-modal-editor__footer">
        <Space>
          <Button onClick={onCancel}>取消</Button>
          <Button type="primary" onClick={() => onOk(draft)}>
            确定
          </Button>
        </Space>
      </div>
    </div>
  );
}
