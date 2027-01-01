/** 表单文档的传输形状与 CRUD 客户端。

服务端是 examples/web 的 /api/forms 面（文件模式落 <definitions_dir>/forms/<code>.json，
与 .drafts/ 同一安全边界）。表单不是引擎语义——引擎三边界只认 definition.input，
表单文档属于 ui-system-design §6「展示编排层」，内核零改动。
 */

import { request } from '../../api'
import type { DefinitionDetail, DefinitionFile, Spec } from '../../types'
import type { DataItem, SheetContent } from '@/spec/types'
import type { CompiledForm } from '@/features/form-designer/runtime/compileForm'

/** 已发布版本（发布时把草稿编译成 DSL 存进来，见 features/form-designer/dsl/published.ts） */
export type PublishedSheet = SheetContent & {
  version: number
  publishedAt: number
  remarks?: string
  dsl?: string
}

/** 一次 PUT/GET 的完整表单记录（服务端原样存取，不做字段拆解） */
export interface FormRecord {
  code: string
  name: string
  /** 所属业务模型 code（模型驱动：数据项面板列模型字段，控件绑模型字段编码） */
  model_code?: string | null
  /** 绑定的流程定义 code（运行时渲染归属；null = 不绑流程） */
  flow_code: string | null
  created_at: string
  updated_at: string
  /** 已保存的数据项（画布上推导出的 pending 项在保存表单草稿时一并落进来） */
  data_items: DataItem[]
  /** 运行时产物：保存/发布时由 compileForm(草稿) 现算（input + form_layout + 诊断）。
   *  宿主经 GET /api/forms/{code}/runtime 取用，交给 PUIForm 渲染。 */
  compiled?: CompiledForm | null
  sheet: {
    draft: SheetContent
    published: PublishedSheet | null
    history: Array<{ version: number; publishedAt: number; remarks?: string; content: SheetContent; dsl?: string }>
  }
}

/** 业务模型（业务对象）：字段定义层，表单与流程的共同底座。
 *  字段（DataItem）在模型上定义一次——表单绑定模型后从模型字段拖控件、控件绑字段编码；
 *  流程挂模型后模型字段可同步成流程变量。落 <definitions_dir>/models/<code>.json。 */
export interface ModelRecord {
  code: string
  name: string
  description?: string
  /** 字段（数据项）；系统字段 isSystem: true，不可删除 */
  fields: DataItem[]
  /** 挂在这个模型上的流程 code 列表（模型→流程归属，替代流程文件写不进去的顶层字段） */
  flows: string[]
  created_at: string
  updated_at: string
}

export interface ModelSummary {
  code: string
  name: string
  field_count: number
  flow_count: number
  updated_at: string | null
  valid: boolean
  error: string
}

export interface FormSummary {
  code: string
  name: string
  flow_code: string | null
  updated_at: string
  valid: boolean
  error: string
}

export const formApi = {
  list: () => request<{ dir: string; forms: FormSummary[] }>('/api/forms'),

  get: (code: string) => request<FormRecord>(`/api/forms/${encodeURIComponent(code)}`),

  /** 新建与覆盖同一操作；服务端只做形状与 code 一致性检查（表单无引擎语义可校验） */
  put: (record: FormRecord) =>
    request<{ code: string }>(`/api/forms/${encodeURIComponent(record.code)}`, {
      method: 'PUT',
      body: JSON.stringify(record),
    }),

  remove: (code: string) =>
    request<{ code: string }>(`/api/forms/${encodeURIComponent(code)}`, { method: 'DELETE' }),
}

export const modelApi = {
  list: () => request<{ dir: string; models: ModelSummary[] }>('/api/models'),

  get: (code: string) => request<ModelRecord>(`/api/models/${encodeURIComponent(code)}`),

  put: (record: ModelRecord) =>
    request<{ code: string }>(`/api/models/${encodeURIComponent(record.code)}`, {
      method: 'PUT',
      body: JSON.stringify(record),
    }),

  remove: (code: string) =>
    request<{ code: string }>(`/api/models/${encodeURIComponent(code)}`, { method: 'DELETE' }),
}

/** 表单字段 → 流程变量的追加项（反向同步：表单 → 流程） */
export interface FlowVariableAddition {
  name: string
  type: 'string' | 'number' | 'boolean' | 'list' | 'object'
  label?: string
}

/** 把表单新字段追加成绑定流程的 variables。返回真正新增的变量名（已有的同名变量原样保留）。
 *  文件模式写回定义目录里的 JSON（走 /api/files 的校验与原子写）；托管模式写草稿。
 *  写入失败抛错——调用方提示，不能静默当作成功。 */
export async function appendFlowVariables(
  flowCode: string,
  additions: FlowVariableAddition[],
): Promise<{ added: string[] }> {
  const runtime = await request<{ source: 'files' | 'db' }>('/api/runtime')
  const merge = (spec: Spec): string[] => {
    const existing = new Set((spec.variables ?? []).map((v) => v.name))
    const fresh = additions.filter((a) => !existing.has(a.name))
    if (fresh.length > 0) {
      spec.variables = [
        ...(spec.variables ?? []),
        ...fresh.map((a) => ({ name: a.name, type: a.type, label: a.label ?? '' })),
      ]
    }
    return fresh.map((a) => a.name)
  }
  if (runtime.source === 'files') {
    const { files } = await request<{ files: DefinitionFile[] }>('/api/files')
    const hit = files.find((f) => f.valid && f.code === flowCode)
    if (!hit) throw new Error(`流程定义不在定义目录里：${flowCode}`)
    const detail = await request<{ spec: Spec }>(`/api/files/${encodeURIComponent(hit.file)}`)
    const added = merge(detail.spec)
    if (added.length === 0) return { added }
    await request(`/api/files/${encodeURIComponent(hit.file)}`, {
      method: 'PUT',
      body: JSON.stringify(detail.spec),
    })
    return { added }
  }
  const detail = await request<DefinitionDetail>(`/api/definitions/${encodeURIComponent(flowCode)}`)
  const added = merge(detail.spec)
  if (added.length === 0) return { added }
  await request(`/api/definitions/${encodeURIComponent(flowCode)}`, {
    method: 'PUT',
    body: JSON.stringify(detail.spec),
  })
  return { added }
}

/** 按运行形态取绑定流程的 Spec：文件模式走 /api/files（目录即事实源），托管模式走 /api/definitions。
 *  取不到（流程没部署/目录里没有）返回 null——表单设计器按「未绑定」降级，不拦设计。 */
export async function fetchFlowSpec(flowCode: string): Promise<Spec | null> {
  const runtime = await request<{ source: 'files' | 'db' }>('/api/runtime')
  if (runtime.source === 'files') {
    const { files } = await request<{ files: DefinitionFile[] }>('/api/files')
    const hit = files.find((f) => f.valid && f.code === flowCode)
    if (!hit) return null
    const detail = await request<{ spec: Spec }>(`/api/files/${encodeURIComponent(hit.file)}`)
    return detail.spec
  }
  try {
    const detail = await request<DefinitionDetail>(`/api/definitions/${encodeURIComponent(flowCode)}`)
    return detail.spec
  } catch {
    return null
  }
}
