/** 表单宿主存储：以服务端 /api/forms 为事实源的 Workspace 同形实现。

迁移自 procedo 版的 IndexedDB 工作区（data/workspaceStore.ts），对表单设计器
暴露同一套接口（load / saveSheetDraft / publishSheet / upsertDataItems / ...），
事实源从「浏览器本地」换成设计器后端——表单与流程定义一样落文件、进 git。
组件照旧通过 `useWorkspace((s) => s.workspace.xxx)` 订阅。

schemaCode 口径：绑定流程的表单 schemaCode = 流程 code（数据项面板合并该流程的
变量，origin: 'flow'）；独立表单 schemaCode = 表单自己的 code。
 */

import { create } from 'zustand';
import { compileSheet } from '@/features/form-designer/dsl/published';
import { FormControlType, DataItemType } from '@/spec/enums';
import type { BizSchema, ControlTypeId, DataItem, Sheet, SheetContent, SheetVersion } from '@/spec/types';
import { genCode } from './ids';
import { fetchFlowSpec, formApi, type FormRecord, type PublishedSheet } from './api';
import { compileForm } from '@/features/form-designer/runtime/compileForm';

/** 保留 procedo 版的 Workspace 形状，apps/workflows 两片恒空（本设计器没有应用/流程实体） */
export interface Workspace {
  version: 1;
  apps: never[];
  schemas: BizSchema[];
  dataItems: DataItem[];
  sheets: Sheet[];
}

export function emptyWorkspace(): Workspace {
  return { version: 1, apps: [], schemas: [], dataItems: [], sheets: [] };
}

export interface WorkspaceState {
  status: 'loading' | 'ready' | 'error';
  error: string | null;
  workspace: Workspace;
  /** 服务端表单记录原文（sheets 是它的投影视图） */
  records: FormRecord[];
  /** 绑定流程的变量转成的数据项，按 schemaCode 索引（schemaCode = 流程 code） */
  flowItemsBySchema: Record<string, DataItem[]>;

  load(): Promise<void>;
  createForm(input: { name: string; flowCode?: string | null }): Promise<Sheet>;
  removeForm(code: string): Promise<void>;
  saveSheetDraft(code: string, draft: SheetContent): Promise<void>;
  publishSheet(code: string, remarks?: string): Promise<SheetVersion>;
  upsertDataItems(schemaCode: string, items: Array<Omit<DataItem, 'schemaCode'> & { schemaCode?: string }>): Promise<void>;
  removeDataItem(schemaCode: string, code: string): Promise<void>;
  /** 绑定流程的变量数据项（含 origin: 'flow' 标记；未绑定/未取到时为空数组） */
  flowDataItems(schemaCode: string): DataItem[];
  /** 重新取绑定流程的变量（表单字段写回流程变量后刷新数据项面板） */
  refreshFlowVars(flowCode: string): Promise<void>;
  /** 把已发布历史版本的内容恢复为草稿（重算运行时产物；历史行不动） */
  restoreSheetVersion(code: string, version: number): Promise<void>;
}

export function schemaCodeOf(record: FormRecord): string {
  return record.flow_code || record.code;
}

/** 流程变量 → 数据项。类型映射取「能直接拖进画布」的控件：文本/数字/是否/多选/长文本。 */
export function flowVariableDataItems(variables: Array<{ name: string; type: string; label?: string }> | undefined, schemaCode: string): DataItem[] {
  const mapping: Record<string, { propertyType: DataItemType; controlType: FormControlType }> = {
    string: { propertyType: DataItemType.ShortText, controlType: FormControlType.Text },
    number: { propertyType: DataItemType.Number, controlType: FormControlType.Number },
    boolean: { propertyType: DataItemType.Logic, controlType: FormControlType.Logic },
    list: { propertyType: DataItemType.Checkbox, controlType: FormControlType.Checkbox },
    object: { propertyType: DataItemType.LongText, controlType: FormControlType.Textarea },
  };
  return (variables ?? []).map((v) => {
    const hit = mapping[v.type] ?? mapping.string!;
    return {
      code: v.name,
      schemaCode,
      name: v.label || v.name,
      propertyType: hit.propertyType,
      controlType: hit.controlType as ControlTypeId,
      isSystem: false,
      origin: 'flow',
    } as DataItem;
  });
}

function recordToSheet(record: FormRecord): Sheet {
  const createdAt = Date.parse(record.created_at);
  const updatedAt = Date.parse(record.updated_at);
  return {
    code: record.code,
    schemaCode: schemaCodeOf(record),
    createdAt: Number.isNaN(createdAt) ? 0 : createdAt,
    updatedAt: Number.isNaN(updatedAt) ? 0 : updatedAt,
    draft: record.sheet.draft,
    published: record.sheet.published as PublishedSheet | null,
    history: record.sheet.history as SheetVersion[],
  };
}

function emptyDraft(code: string, schemaCode: string, name: string): SheetContent {
  return {
    attributes: { code, schemaCode, name, layoutType: 'horizontal', borderMode: 'open', formFramework: 3 },
    controls: {},
    layout: [],
  };
}

export const useWorkspace = create<WorkspaceState>()((set, get) => {
  // 写入串行化：自动保存、数据项落盘、发布可能并发，后写覆盖先写会把新草稿冲掉
  let queue: Promise<unknown> = Promise.resolve();

  function run<T>(task: () => Promise<T>): Promise<T> {
    const result = queue.then(task, task);
    queue = result.catch(() => undefined);
    return result;
  }

  /** 就地改一条记录并整条 PUT 回服务端；成功后同步 workspace 投影 */
  async function mutateRecord(code: string, recipe: (record: FormRecord) => void): Promise<FormRecord> {
    const current = get().records.find((r) => r.code === code);
    if (!current) throw new Error(`表单不存在：${code}`);
    const record: FormRecord = JSON.parse(JSON.stringify(current)) as FormRecord;
    recipe(record);
    record.updated_at = new Date().toISOString();
    await run(() => formApi.put(record));
    const records = get().records.map((r) => (r.code === code ? record : r));
    const sheets = records.map(recordToSheet);
    const dataItems = records.flatMap((r) => r.data_items);
    const schemas = [...new Set(records.map((r) => schemaCodeOf(r)))].map(
      (codeKey) => ({ code: codeKey, appCode: '', name: codeKey, createdAt: 0 }) as BizSchema,
    );
    set({ records, workspace: { ...get().workspace, sheets, dataItems, schemas } });
    return record;
  }

  return {
    status: 'loading',
    error: null,
    workspace: emptyWorkspace(),
    records: [],
    flowItemsBySchema: {},

    load: async () => {
      try {
        const { forms } = await formApi.list();
        // 清单只带摘要；逐份取全量记录（表单文档都是小 JSON，几十份也无妨）
        const records = await Promise.all(
          forms.filter((f) => f.valid).map((f) => formApi.get(f.code)),
        );
        // 绑定流程的变量 → 数据项（文件/托管两形态都认；取不到按未绑定处理，不拦设计器）
        const flowEntries = await Promise.all(
          [...new Set(records.map((r) => r.flow_code).filter((x): x is string => !!x))].map(
            async (flowCode) => {
              const spec = await fetchFlowSpec(flowCode)
              return [flowCode, flowVariableDataItems(spec?.variables, flowCode)] as const
            },
          ),
        );
        const schemas = [...new Set(records.map((r) => schemaCodeOf(r)))].map(
          (codeKey) => ({ code: codeKey, appCode: '', name: codeKey, createdAt: 0 }) as BizSchema,
        );
        set({
          status: 'ready',
          error: null,
          records,
          flowItemsBySchema: Object.fromEntries(flowEntries),
          workspace: {
            version: 1,
            apps: [],
            schemas,
            dataItems: records.flatMap((r) => r.data_items),
            sheets: records.map(recordToSheet),
          },
        });
      } catch (err) {
        set({ status: 'error', error: err instanceof Error ? err.message : String(err) });
      }
    },

    createForm: async (input) => {
      const code = genCode('form');
      const schemaCode = input.flowCode || code;
      const record: FormRecord = {
        code,
        name: input.name || code,
        flow_code: input.flowCode ?? null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        data_items: [],
        sheet: { draft: emptyDraft(code, schemaCode, input.name || code), published: null, history: [] },
      };
      await run(() => formApi.put(record));
      set((state) => ({
        records: [...state.records, record],
        workspace: {
          ...state.workspace,
          sheets: [...state.workspace.sheets, recordToSheet(record)],
          schemas: [
            ...state.workspace.schemas,
            { code: schemaCode, appCode: '', name: schemaCode, createdAt: 0 } as BizSchema,
          ],
        },
      }));
      return recordToSheet(record);
    },

    removeForm: async (code) => {
      await run(() => formApi.remove(code));
      set((state) => ({
        records: state.records.filter((r) => r.code !== code),
        workspace: {
          ...state.workspace,
          sheets: state.workspace.sheets.filter((s) => s.code !== code),
          dataItems: state.workspace.dataItems.filter((i) => {
            const record = state.records.find((r) => r.code === code);
            return !record || i.schemaCode !== schemaCodeOf(record);
          }),
        },
      }));
    },

    saveSheetDraft: async (code, draft) => {
      // 存一份拷贝：draft 是 store 里正被编辑的文档，不能反过来冻住它
      await mutateRecord(code, (record) => {
        record.sheet.draft = JSON.parse(JSON.stringify(draft)) as SheetContent;
        // 运行时产物随草稿现算：宿主（todo_center 等）读 compiled 渲染表单
        record.compiled = compileForm(record.sheet.draft);
      });
    },

    publishSheet: async (code, remarks) => {
      let published!: SheetVersion;
      await mutateRecord(code, (record) => {
        const version = (record.sheet.history.at(-1)?.version ?? 0) + 1;
        const { text: dsl } = compileSheet(record.sheet.draft);
        published = {
          version,
          publishedAt: Date.now(),
          remarks,
          content: record.sheet.draft,
          dsl,
        };
        record.sheet.history.push(published);
        record.compiled = compileForm(record.sheet.draft);
        record.sheet.published = {
          ...record.sheet.draft,
          version,
          publishedAt: published.publishedAt,
          remarks,
          dsl,
        } as PublishedSheet;
      });
      return published;
    },

    upsertDataItems: async (schemaCode, items) => {
      const record = get().records.find((r) => schemaCodeOf(r) === schemaCode);
      if (!record) throw new Error(`表单不存在（schema ${schemaCode}）`);
      await mutateRecord(record.code, (draft) => {
        for (const item of items) {
          const index = draft.data_items.findIndex((i) => i.code === item.code);
          const saved = { ...item, schemaCode } as DataItem;
          delete (saved as { pending?: boolean }).pending;
          if (index >= 0) draft.data_items[index] = { ...draft.data_items[index]!, ...saved };
          else draft.data_items.push(saved);
        }
      });
    },

    removeDataItem: async (schemaCode, code) => {
      const record = get().records.find((r) => schemaCodeOf(r) === schemaCode);
      if (!record) return;
      await mutateRecord(record.code, (draft) => {
        draft.data_items = draft.data_items.filter((i) => i.code !== code);
      });
    },

    flowDataItems: (schemaCode) => get().flowItemsBySchema[schemaCode] ?? [],

    refreshFlowVars: async (flowCode) => {
      const spec = await fetchFlowSpec(flowCode);
      set((state) => ({
        flowItemsBySchema: {
          ...state.flowItemsBySchema,
          [flowCode]: flowVariableDataItems(spec?.variables, flowCode),
        },
      }));
    },

    restoreSheetVersion: async (code, version) => {
      await mutateRecord(code, (record) => {
        const hit = record.sheet.history.find((item) => item.version === version);
        if (!hit) throw new Error(`版本不存在：v${version}`);
        record.sheet.draft = JSON.parse(JSON.stringify(hit.content)) as SheetContent;
        record.compiled = compileForm(record.sheet.draft);
      });
    },
  };
});
