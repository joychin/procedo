import { createContext, useContext, useMemo, type ReactNode } from 'react';
import type { BizSchema, DataItem } from '@/spec/types';

/** 弹窗编辑器需要的上下文：当前业务模型的数据项（条件公式里要引用） */
export interface EditorContextValue {
  /** 当前业务模型的数据项（条件公式里要引用） */
  dataItems: DataItem[];
  /** 应用里全部业务模型（关联表单要选模型） */
  schemas: BizSchema[];
}

export const EditorContext = createContext<EditorContextValue>({ dataItems: [], schemas: [] });

export function EditorProvider({ dataItems, schemas, children }: EditorContextValue & { children: ReactNode }) {
  // value 的引用只在 dataItems 变化时才变，否则 Provider 每次渲染都会带着所有使用方一起渲染
  const value = useMemo(() => ({ dataItems, schemas }), [dataItems, schemas]);
  return <EditorContext.Provider value={value}>{children}</EditorContext.Provider>;
}

export function useEditorContext(): EditorContextValue {
  return useContext(EditorContext);
}
