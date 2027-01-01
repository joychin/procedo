import type { ReactNode } from 'react';
import { useWorkspace } from '@/data/workspaceStore';
import { EditorProvider } from './editors/context';
import { useSchemaDataItems } from './model/dataItems';

/**
 * 给设计器里的弹窗编辑器、数据项面板提供"当前业务模型的数据项"。
 * 单独成一层是因为它订阅了整张控件表，每次编辑都会重渲染；
 * children 是上层传进来的现成元素，不会跟着它把画布重新渲染一遍。
 */
export function SchemaEditorProvider({ schemaCode, children }: { schemaCode: string; children: ReactNode }) {
  const dataItems = useSchemaDataItems(schemaCode);
  // 应用里的全部业务模型（引用是稳定的，只在模型增删改时变）
  const schemas = useWorkspace((s) => s.workspace.schemas);
  return <EditorProvider dataItems={dataItems} schemas={schemas}>{children}</EditorProvider>;
}
