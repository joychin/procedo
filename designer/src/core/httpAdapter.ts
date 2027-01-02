/** 默认 HTTP DesignerAdapter：对接 examples/web 的 /api 面（apiBase 显式注入）。
 *
 * 与 api.ts（外壳直连层）的区别：本实现不读全局 designerConfig——apiBase 在
 * 构造时给定（mountProcedoDesigner / App 外壳负责从挂载配置取）；核心组件
 * 只经 DesignerAdapter 契约消费，不感知传输层。
 *
 * 各端点请求体形状的适配（validate/diff/verdict 的 body 直接是 spec；
 * dry-run/simulate/scenarios/run 是 {spec: ...} 包装）都在本文件内部消化，
 * 核心不感知（拍板 2 注记）。
 */

import type {
  DesignerAdapter,
  FormulaPreviewResult,
  PublishOptions,
  ScenarioDetail,
  ScenarioRunReport,
  SimulateInput,
  VersionSummary,
} from './contract'
import type {
  Catalog,
  DefinitionDetail,
  DefinitionFile,
  DefinitionSummary,
  DiffResult,
  DirectorySummary,
  DryRunResult,
  NodeKindMeta,
  PublishResult,
  RuntimeInfo,
  Spec,
  ValidateIssue,
  VerdictPreview,
} from '../types'
import type { SimulationReport } from '../types'

/** 请求助手：JSON 收发 + 错误体解析（与 api.request 同语义，但 apiBase 来自构造参数） */
async function request<T>(apiBase: string, url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${apiBase}${url}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  const text = await resp.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      if (resp.ok) throw new Error(`响应不是 JSON（HTTP ${resp.status}）：${text.slice(0, 120)}`)
    }
  }
  if (!resp.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail
    const message =
      typeof detail === 'string'
        ? detail
        : detail != null
          ? JSON.stringify(detail)
          : (body as { error?: { message?: string } } | null)?.error?.message ||
            text.slice(0, 200) ||
            resp.statusText
    const err = new Error(message)
    ;(err as unknown as { payload?: unknown }).payload = detail ?? body
    ;(err as unknown as { status?: number }).status = resp.status
    throw err
  }
  return body as T
}

export type HttpAdapterOptions = {
  /** /api 之前的前缀（同域根路径 ''；子路径挂载如 '/designer'） */
  apiBase: string
  /** 发布/保存归因操作人（受信部署应优先信服务端会话身份） */
  actor?: string
}

export function createHttpDesignerAdapter(opts: HttpAdapterOptions): DesignerAdapter {
  const base = opts.apiBase.replace(/\/+$/, '')
  const req = <T,>(url: string, init?: RequestInit) => request<T>(base, url, init)

  const adapter: DesignerAdapter = {
    async listNodeKinds() {
      return req<NodeKindMeta[]>('/api/node-kinds')
    },

    async describeEnvironment() {
      return req<RuntimeInfo>('/api/runtime')
    },

    async listFiles() {
      return req<{ dir: string; files: DefinitionFile[] }>('/api/files')
    },

    async getFile(fileName: string) {
      return req<{ file: string; spec: Spec; dir: string }>(
        `/api/files/${encodeURIComponent(fileName)}`,
      )
    },

    async saveFile(fileName: string, spec: Spec) {
      return req<{ file: string; code: string; issues: ValidateIssue[] }>(
        `/api/files/${encodeURIComponent(fileName)}`,
        { method: 'PUT', body: JSON.stringify(spec) },
      )
    },

    async listDefinitions() {
      return req<DefinitionSummary[]>('/api/definitions')
    },

    async loadDefinition(code: string, requestOpts?: { published?: boolean }) {
      return req<DefinitionDetail>(
        `/api/definitions/${encodeURIComponent(code)}${requestOpts?.published ? '?source=published' : ''}`,
      )
    },

    async listVersions(code: string) {
      return req<VersionSummary[]>(`/api/definitions/${encodeURIComponent(code)}/versions`)
    },

    async getVersion(code: string, major: number, revision?: number) {
      const q = revision != null ? `&revision=${revision}` : ''
      return req<Spec>(`/api/definitions/${encodeURIComponent(code)}/versions/${major}?${q}`)
    },

    async verdict(spec: Spec) {
      return req<VerdictPreview>(`/api/definitions/${encodeURIComponent(spec.code)}/verdict`, {
        method: 'POST',
        body: JSON.stringify(spec),
      })
    },

    async saveDraft(code: string, spec: Spec) {
      return req<{ code: string; version: number; status: string }>(
        `/api/definitions/${encodeURIComponent(code)}`,
        { method: 'PUT', body: JSON.stringify(spec) },
      )
    },

    /** 发布：服务端草稿通道（saveDraft 落 .drafts → publish 消费草稿文件）。
     *  批 2 起改走 /publish 可选 body spec 直发（不碰 .drafts）。 */
    async publish(spec: Spec, publishOpts?: PublishOptions) {
      const code = spec.code
      await req<{ code: string; version: number; status: string }>(
        `/api/definitions/${encodeURIComponent(code)}`,
        { method: 'PUT', body: JSON.stringify(spec) },
      )
      const actor = publishOpts?.published_by ?? opts.actor
      const actorQuery = actor ? `?published_by=${encodeURIComponent(actor)}` : ''
      return req<PublishResult>(`/api/definitions/${encodeURIComponent(code)}/publish${actorQuery}`, {
        method: 'POST',
      })
    },

    async validate(spec: Spec, validateOpts?: { deploy?: boolean }) {
      return req<{ ok: boolean; issues: ValidateIssue[] }>(
        `/api/validate${validateOpts?.deploy ? '?deploy=true' : ''}`,
        { method: 'POST', body: JSON.stringify(spec) },
      )
    },

    async dryRun(spec, variables, assumptions) {
      return req<DryRunResult>('/api/dry-run', {
        method: 'POST',
        body: JSON.stringify({ spec, variables, assumptions }),
      })
    },

    async getCatalog() {
      return req<Catalog>('/api/catalog')
    },

    async previewFormula(formula: string, variables: Record<string, unknown>): Promise<FormulaPreviewResult> {
      return req<FormulaPreviewResult>('/api/formula/preview', {
        method: 'POST',
        body: JSON.stringify({ formula, variables }),
      })
    },

    async diffWithPublished(spec: Spec) {
      return req<DiffResult>(`/api/definitions/${encodeURIComponent(spec.code)}/diff`, {
        method: 'POST',
        body: JSON.stringify(spec),
      })
    },

    async simulate(spec: Spec, input: SimulateInput) {
      return req<SimulationReport>(`/api/definitions/${encodeURIComponent(spec.code)}/simulate`, {
        method: 'POST',
        body: JSON.stringify({
          spec,
          variables: input.variables,
          ...(input.controls ? { controls: input.controls } : {}),
          ...(input.start_user ? { start_user: input.start_user } : {}),
        }),
      })
    },

    async listHandlers() {
      const payload = await req<{ handlers: string[] }>('/api/handlers')
      return payload.handlers
    },

    async directorySummary() {
      return req<DirectorySummary>('/api/directory/summary')
    },

    async getScenario(code: string): Promise<ScenarioDetail> {
      return req<ScenarioDetail>(`/api/definitions/${encodeURIComponent(code)}/scenario`)
    },

    async runScenario(code: string, script: Record<string, unknown>, spec?: Spec) {
      return req<ScenarioRunReport>(`/api/definitions/${encodeURIComponent(code)}/scenarios/run`, {
        method: 'POST',
        body: JSON.stringify(spec ? { script, spec } : { script }),
      })
    },
  }
  return adapter
}
