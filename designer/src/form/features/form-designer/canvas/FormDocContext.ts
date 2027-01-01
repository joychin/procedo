import { createContext, useContext } from 'react';
import type { SheetContent } from '@/spec/types';
import { useDesigner } from '../model/designerStore';

/**
 * 渲染一份"独立的表单文档"（可交互预览、已发布版本预览）时，用这个上下文把文档往下传。
 *
 * 设计画布不提供这个上下文，组件照旧订阅 designerStore——拖动、属性面板的实时更新靠它。
 * 预览和发布页则完全脱离设计器状态：文档从哪来（当前草稿、发布时编译的 DSL）由调用方决定，
 * 渲染层只认传进来的那一份。这是"发布物是 DSL、运行时是解释器"这条路线成立的前提。
 */
export const FormDocContext = createContext<SheetContent | null>(null);

export function useFormDoc(): SheetContent | null {
  return useContext(FormDocContext);
}

/**
 * 文档里的一个控件。上下文里有文档就读它，否则订阅设计器 store。
 * 两条路都会执行到 useDesigner，hooks 顺序稳定；上下文存在时选择器返回 undefined，订阅不产生更新。
 */
export function useDocControl(key: string): SheetContent['controls'][string] | undefined {
  const doc = useFormDoc();
  const fromDesigner = useDesigner((s) => (doc ? undefined : s.doc.controls[key]));
  return doc ? doc.controls[key] : fromDesigner;
}
