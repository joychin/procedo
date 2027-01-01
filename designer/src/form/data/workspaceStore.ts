/** 表单宿主存储：以服务端 /api/forms + /api/models 为事实源的 Workspace 同形实现。

迁移自 procedo 版的 IndexedDB 工作区，对表单设计器暴露同一套接口，事实源从
「浏览器本地」换成设计器后端——模型、表单、流程定义一样落文件、进 git。
组件照旧通过 `useWorkspace((s) => s.workspace.xxx)` 订阅。

**模型驱动（模型是字段定义层）**：
- 模型（业务对象）的 fields 是数据项的唯一事实来源；表单属于模型（`model_code`），
  数据项面板列模型字段，控件绑的就是模型字段（`controlType`/`propertyType` 来自模型）。
- 表单里新拖出的字段（pending）保存时经 `upsertDataItems(modelCode)` 落进**模型**——
  多张表单共享同一套字段定义。
- 流程挂在模型上（模型记录 `flows` 数组）；模型字段可同步成流程变量。
- 兼容旧数据：没有 `model_code` 的表单沿用老口径——`schemaCode = flow_code`（数据项
  面板合并流程变量，origin: 'flow'）或表单自身（表单记录 own data_items）。
 */

import { create } from 'zustand';
import { compileSheet } from '@/features/form-designer/dsl/published';
import { FormControlType, DataItemType } from '@/spec/enums';
import type { BizSchema, ControlTypeId, DataItem, Sheet, SheetContent, SheetVersion } from '@/spec/types';
import { genCode } from './ids';
import {
  fetchFlowSpec,
  formApi,
  modelApi,
  type FormRecord,
  type ModelRecord,
  type PublishedSheet,
} from './api';
import { compileForm } from '@/features/form-designer/runtime/compileForm';

/** 保留 procedo 版的 Workspace 形状，apps 恒空（本设计器没有应用实体） */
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
  /** 业务模型（业务对象）记录 */
  models: ModelRecord[];
  /** 绑定流程的变量转成的数据项，按 schemaCode 索引（旧口径表单：schemaCode = 流程 code） */
  flowItemsBySchema: Record<string, DataItem[]>;

  load(): Promise<void>;
  createForm(input: { name: string; modelCode?: string | null; flowCode?: string | null }): Promise<Sheet>;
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

  // —— 模型（业务对象）CRUD ——
  createModel(input: { name: string; code?: string; description?: string }): Promise<ModelRecord>;
  updateModel(code: string, patch: { name?: string; description?: string }): Promise<void>;
  deleteModel(code: string): Promise<void>;
  /** 流程挂模型 / 解绑（流程归属：模型记录 flows 数组；一个流程只属于一个模型） */
  linkFlowModel(flowCode: string, modelCode: string | null): Promise<void>;
}

/** 表单所属 schema：模型优先 → 流程（旧口径） → 表单自身 */
export function schemaCodeOf(record: FormRecord): string {
  return record.model_code || record.flow_code || record.code;
}

/** 新模型的系统字段（创建人/时间/单据号这一列由系统给值，不可删除；与procedo口径一致） */
export function systemModelFields(schemaCode: string): DataItem[] {
  const field = (code: string, name: string, propertyType: DataItemType, controlType: FormControlType): DataItem => ({
    code,
    schemaCode,
    name,
    propertyType,
    controlType: controlType as ControlTypeId,
    isSystem: true,
  });
  return [
    field('sequence_no', '单据号', DataItemType.ShortText, FormControlType.SequenceNo),
    field('creater', '创建人', DataItemType.StaffSingle, FormControlType.CreateBy),
    field('created_time', '创建时间', DataItemType.Date, FormControlType.CreatedTime),
    field('modified_time', '修改时间', DataItemType.Date, FormControlType.ModifiedTime),
  ];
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

/** 把模型字段规范化：schemaCode 落成模型自己的 code（DataItem 形状往返无损） */
function normalizeModel(record: ModelRecord): ModelRecord {
  return { ...record, fields: (record.fields ?? []).map((f) => ({ ...f, schemaCode: record.code })) };
}

/** 由表单记录 + 模型记录拼出 Workspace 投影（dataItems = 模型字段 + 旧口径表单自己的数据项） */
function assembleWorkspace(records: FormRecord[], models: ModelRecord[]): Workspace {
  const dataItems = [...models.flatMap((m) => m.fields), ...records.flatMap((r) => r.data_items)];
  const modelByCode = new Map(models.map((m) => [m.code, m]));
  const schemaCodes = [...new Set([...models.map((m) => m.code), ...records.map(schemaCodeOf)])];
  const schemas = schemaCodes.map(
    (code) => ({ code, appCode: '', name: modelByCode.get(code)?.name ?? code, createdAt: 0 }) as BizSchema,
  );
  return { version: 1, apps: [], schemas, dataItems, sheets: records.map(recordToSheet) };
}

export const useWorkspace = create<WorkspaceState>()((set, get) => {
  // 写入串行化：自动保存、数据项落盘、发布可能并发，后写覆盖先写会把新草稿冲掉
  let queue: Promise<unknown> = Promise.resolve();

  function run<T>(task: () => Promise<T>): Promise<T> {
    const result = queue.then(task, task);
    queue = result.catch(() => undefined);
    return result;
  }

  /** 就地改一条表单记录并整条 PUT 回服务端；成功后同步 workspace 投影 */
  async function mutateRecord(code: string, recipe: (record: FormRecord) => void): Promise<FormRecord> {
    const current = get().records.find((r) => r.code === code);
    if (!current) throw new Error(`表单不存在：${code}`);
    const record: FormRecord = JSON.parse(JSON.stringify(current)) as FormRecord;
    recipe(record);
    record.updated_at = new Date().toISOString();
    await run(() => formApi.put(record));
    const records = get().records.map((r) => (r.code === code ? record : r));
    set({ records, workspace: assembleWorkspace(records, get().models) });
    return record;
  }

  /** PUT 一条模型记录并刷新 models + workspace */
  async function putModel(record: ModelRecord): Promise<void> {
    await run(() => modelApi.put(record));
    const models = get().models.some((m) => m.code === record.code)
      ? get().models.map((m) => (m.code === record.code ? record : m))
      : [...get().models, record];
    set((state) => ({ models, workspace: assembleWorkspace(state.records, models) }));
  }

  /** 找个归属某个 schema 的表单记录（旧口径：表单自己的数据项存这里） */
  function recordOfSchema(schemaCode: string): FormRecord | undefined {
    return get().records.find((r) => schemaCodeOf(r) === schemaCode);
  }

  /** 表单的字段全集（模型字段 + 旧口径表单自己的数据项）：编译与预览按字段级规则用 */
  function schemaFieldsFor(record: FormRecord): DataItem[] {
    const model = get().models.find((m) => m.code === schemaCodeOf(record));
    return [...(model?.fields ?? []), ...record.data_items];
  }

  /** 模型字段变了：级联重算该模型下所有表单的运行时产物（compiled）并落盘。
   *  字段级必填/默认值改了要立刻在运行时生效，不能等每张表单各自再保存一次。 */
  async function recompileModelForms(modelCode: string): Promise<void> {
    const forms = get().records.filter((r) => schemaCodeOf(r) === modelCode);
    if (forms.length === 0) return;
    const recompiled: FormRecord[] = [];
    for (const form of forms) {
      const record = JSON.parse(JSON.stringify(form)) as FormRecord;
      record.compiled = compileForm(record.sheet.draft, schemaFieldsFor(record));
      record.updated_at = new Date().toISOString();
      await run(() => formApi.put(record));
      recompiled.push(record);
    }
    const byCode = new Map(recompiled.map((r) => [r.code, r]));
    const records = get().records.map((r) => byCode.get(r.code) ?? r);
    set((state) => ({ records, workspace: assembleWorkspace(records, state.models) }));
  }

  return {
    status: 'loading',
    error: null,
    workspace: emptyWorkspace(),
    records: [],
    models: [],
    flowItemsBySchema: {},

    load: async () => {
      try {
        const [{ forms }, { models: modelSummaries }] = await Promise.all([formApi.list(), modelApi.list()]);
        // 清单只带摘要；逐份取全量记录（文档都是小 JSON，几十份也无妨）
        const [records, rawModels] = await Promise.all([
          Promise.all(forms.filter((f) => f.valid).map((f) => formApi.get(f.code))),
          Promise.all(modelSummaries.filter((m) => m.valid).map((m) => modelApi.get(m.code))),
        ]);
        const models = rawModels.map(normalizeModel);
        // 旧口径：绑定流程且没有模型的表单，数据项面板合并该流程的变量（取不到按未绑定处理）
        const flowEntries = await Promise.all(
          [
            ...new Set(
              records
                .filter((r) => !r.model_code)
                .map((r) => r.flow_code)
                .filter((x): x is string => !!x),
            ),
          ].map(async (flowCode) => {
            const spec = await fetchFlowSpec(flowCode);
            return [flowCode, flowVariableDataItems(spec?.variables, flowCode)] as const;
          }),
        );
        set({
          status: 'ready',
          error: null,
          records,
          models,
          flowItemsBySchema: Object.fromEntries(flowEntries),
          workspace: assembleWorkspace(records, models),
        });
      } catch (err) {
        set({ status: 'error', error: err instanceof Error ? err.message : String(err) });
      }
    },

    createForm: async (input) => {
      const code = genCode('form');
      const modelCode = input.modelCode || null;
      const flowCode = input.flowCode || null;
      const schemaCode = modelCode || flowCode || code;
      const record: FormRecord = {
        code,
        name: input.name || code,
        model_code: modelCode,
        flow_code: flowCode,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        data_items: [],
        sheet: { draft: emptyDraft(code, schemaCode, input.name || code), published: null, history: [] },
      };
      await run(() => formApi.put(record));
      const records = [...get().records, record];
      set((state) => ({ records, workspace: assembleWorkspace(records, state.models) }));
      return recordToSheet(record);
    },

    removeForm: async (code) => {
      await run(() => formApi.remove(code));
      const records = get().records.filter((r) => r.code !== code);
      set((state) => ({ records, workspace: assembleWorkspace(records, state.models) }));
    },

    saveSheetDraft: async (code, draft) => {
      // 存一份拷贝：draft 是 store 里正被编辑的文档，不能反过来冻住它
      await mutateRecord(code, (record) => {
        record.sheet.draft = JSON.parse(JSON.stringify(draft)) as SheetContent;
        // 运行时产物随草稿现算：宿主（todo_center 等）读 compiled 渲染表单
        record.compiled = compileForm(record.sheet.draft, schemaFieldsFor(record));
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
        record.compiled = compileForm(record.sheet.draft, schemaFieldsFor(record));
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
      // 模型驱动：schema 对应一个模型 → 字段写进模型（多张表单共享同一套字段定义）
      const model = get().models.find((m) => m.code === schemaCode);
      if (model) {
        const record = JSON.parse(JSON.stringify(model)) as ModelRecord;
        for (const item of items) {
          const index = record.fields.findIndex((i) => i.code === item.code);
          const saved = { ...item, schemaCode } as DataItem;
          delete (saved as { pending?: boolean }).pending;
          if (index >= 0) record.fields[index] = { ...record.fields[index]!, ...saved };
          else record.fields.push(saved);
        }
        record.updated_at = new Date().toISOString();
        await putModel(record);
        await recompileModelForms(schemaCode);
        return;
      }
      // 旧口径：表单记录自己的 data_items
      const record = recordOfSchema(schemaCode);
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
      const model = get().models.find((m) => m.code === schemaCode);
      if (model) {
        const record = JSON.parse(JSON.stringify(model)) as ModelRecord;
        record.fields = record.fields.filter((i) => i.code !== code);
        record.updated_at = new Date().toISOString();
        await putModel(record);
        await recompileModelForms(schemaCode);
        return;
      }
      const record = recordOfSchema(schemaCode);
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
        record.compiled = compileForm(record.sheet.draft, schemaFieldsFor(record));
      });
    },

    // —— 模型（业务对象）CRUD ——

    createModel: async (input) => {
      const code = input.code?.trim() || genCode('model');
      const now = new Date().toISOString();
      const record: ModelRecord = {
        code,
        name: input.name.trim() || code,
        description: input.description ?? '',
        fields: systemModelFields(code),
        flows: [],
        created_at: now,
        updated_at: now,
      };
      await putModel(record);
      return record;
    },

    updateModel: async (code, patch) => {
      const current = get().models.find((m) => m.code === code);
      if (!current) throw new Error(`模型不存在：${code}`);
      const record: ModelRecord = { ...JSON.parse(JSON.stringify(current)), ...patch };
      record.updated_at = new Date().toISOString();
      await putModel(record);
    },

    deleteModel: async (code) => {
      await run(() => modelApi.remove(code));
      const models = get().models.filter((m) => m.code !== code);
      set((state) => ({ models, workspace: assembleWorkspace(state.records, models) }));
    },

    linkFlowModel: async (flowCode, modelCode) => {
      const updated: ModelRecord[] = [];
      for (const model of get().models) {
        const linked = model.flows.includes(flowCode);
        const shouldLink = model.code === modelCode;
        if (linked === shouldLink) continue;
        const next: ModelRecord = JSON.parse(JSON.stringify(model));
        next.flows = shouldLink ? [...next.flows, flowCode] : next.flows.filter((f) => f !== flowCode);
        next.updated_at = new Date().toISOString();
        updated.push(next);
      }
      for (const record of updated) {
        await run(() => modelApi.put(record));
      }
      if (updated.length > 0) {
        const models = get().models.map((m) => updated.find((u) => u.code === m.code) ?? m);
        set((state) => ({ models, workspace: assembleWorkspace(state.records, models) }));
      }
    },
  };
});