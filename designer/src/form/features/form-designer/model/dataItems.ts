import { useMemo, useRef } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useWorkspace } from '@/data/workspaceStore';
import { FormControlType } from '@/spec';
import { controlDataItemType, controlHasDataItem } from './controlMeta';
import type { DataItem, FormControl } from '@/spec/types';
import { useDesigner } from './designerStore';
import { localize } from './options';

/** 控件绑定的数据项编码。不绑定数据项的控件（布局类等）返回 null。 */
export function boundDataItemName(control: FormControl): string | null {
  // 标签页的每一页只是结构，不绑定数据项
  if (control.type === FormControlType.TabsPanel || !controlHasDataItem(control.type)) return null;
  const name = control.options.dataItemName;
  // 没写 dataItemName 的（原版保存时才补）按约定就是自己的 key
  return typeof name === 'string' && name ? name : control.key;
}

/** 画布里已经用掉的数据项编码。一个数据项只能对应一个控件（控件的 key 就是它的编码）。 */
export function usedDataItemNames(controls: Record<string, FormControl>): Set<string> {
  const used = new Set<string>();
  for (const control of Object.values(controls)) {
    const name = boundDataItemName(control);
    if (name) used.add(name);
  }
  return used;
}

/** 同上，但是排好序的数组：配合 useShallow 订阅，内容不变时引用也不变 */
export function boundDataItemNames(controls: Record<string, FormControl>): string[] {
  return [...usedDataItemNames(controls)].sort();
}

/**
 * 文档里"应该有、但工作区里还没有"的数据项。
 * 从控件面板拖入的控件会带一个新数据项，原版是在点保存时才真正建出来；这里保持一致，
 * 保存之前用推导出来的这份顶上，撤销掉控件也不会留下孤儿数据项。
 */
export function pendingDataItems(controls: Record<string, FormControl>, schemaCode: string, existing: readonly DataItem[]): DataItem[] {
  const doc = { controls };
  const known = new Set(existing.filter((item) => item.schemaCode === schemaCode).map((item) => item.code));
  const pending: DataItem[] = [];
  for (const control of Object.values(controls)) {
    const code = boundDataItemName(control);
    if (!code || known.has(code)) continue;
    known.add(code);
    // 子表的列：数据项挂在子表的数据项下面
    const sheet = control.parentKey ? doc.controls?.[control.parentKey] : undefined;
    const parentCode = sheet?.type === FormControlType.Sheet ? boundDataItemName(sheet) : undefined;
    pending.push({
      code,
      schemaCode,
      name: localize(control.options, 'zh', control.key),
      propertyType: controlDataItemType(control.type),
      controlType: control.type,
      isSystem: false,
      pending: true,
      ...(parentCode ? { parentCode } : {}),
    });
  }
  return pending;
}

function sameDataItem(a: DataItem, b: DataItem): boolean {
  return a.code === b.code && a.name === b.name && a.propertyType === b.propertyType && a.controlType === b.controlType && a.isSystem === b.isSystem;
}

/**
 * 当前业务模型的数据项 = 绑定流程的变量（origin: 'flow'，只读）+ 工作区里已有的
 * + 画布上推导出来的待保存项。返回值在内容不变时保持同一个引用，这样输入控件
 * 名称之类的普通编辑不会让依赖它的组件全部重渲染。
 */
export function useSchemaDataItems(schemaCode: string): DataItem[] {
  const serverItems = useWorkspace(useShallow((s) => s.workspace.dataItems.filter((item) => item.schemaCode === schemaCode)));
  // 绑定流程的变量排在前面：控件绑了变量名时 pendingDataItems 靠 known 去重，不会再生成第二份
  const flowItems = useWorkspace(useShallow((s) => s.flowDataItems(schemaCode)));
  const controls = useDesigner((s) => s.doc.controls);
  const last = useRef<DataItem[]>([]);
  return useMemo(() => {
    // 同名时流程变量优先：历史数据里可能存过与变量同名的数据项，避免面板出现两行
    const stored = [...flowItems, ...serverItems.filter((item) => !flowItems.some((f) => f.code === item.code))];
    const pending = pendingDataItems(controls, schemaCode, stored);
    const next = pending.length === 0 ? stored : [...stored, ...pending];
    const prev = last.current;
    const unchanged = next.length === prev.length && next.every((item, i) => item === prev[i] || sameDataItem(item, prev[i]!));
    last.current = unchanged ? prev : next;
    return last.current;
  }, [serverItems, flowItems, controls, schemaCode]);
}
