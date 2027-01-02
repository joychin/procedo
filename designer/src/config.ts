/** 插件配置面(设计器插件计划批 C2):apiBase/mode/definitionCode 是 npm 包的公开接口。
 *
 * 宿主在挂载前调用 configureDesigner(或经 mountProcedoDesigner 选项);模块级
 * 单例在挂载前完成配置即可——多个实例共享一份配置(一个页面嵌一个设计器)。
 * 每次 configureDesigner 先从缺省值复位再应用入参：第二次挂载不会沿用上一次的
 * mode/definitionCode（全仓 review 2026-12-28 记录过「跨挂载粘滞」）。
 */

export type DesignerMode = 'edit' | 'readonly'

/** 表单设计（表单列表 + 画布设计器）方案未定，先隐藏全部入口；代码保留，改回 true 即可恢复。
 *  隐藏范围：顶部模式条页签、表单模式面板、模型页里的关联表单与计数、流程节点的任务表单卡。 */
export const FORM_DESIGN_ENABLED = false

type Config = {
  /** 引擎 API 前缀 = ``/api`` 之前的那段（api.ts 各 URL 自带 /api）。
   *  同域根路径留空；挂在子路径（如宿主把设计器 API 挂在 /designer）传 '/designer'。 */
  apiBase: string
  /** edit=仓库开发态全功能;readonly=宿主嵌入默认(审计面,画布不可编辑) */
  mode: DesignerMode
  /** 深链:挂载后直接打开该定义(审计场景常用);null=定义列表 */
  definitionCode: string | null
}

// 缺省 readonly(全仓 review 2026-10-13 批 2 P0-1):宿主嵌入按 README 三行示例
// 漏传 mode 时必须落在只读审计面——/api 写端点零鉴权(凭证归宿主网关),缺省
// edit 等于无感开放写路径。仓库开发态由 main.tsx 显式传 'edit'。
const DEFAULTS: Config = { apiBase: '', mode: 'readonly', definitionCode: null }

let config: Config = { ...DEFAULTS }

export function configureDesigner(
  opts: { apiBase?: string; mode?: DesignerMode; definitionCode?: string | null } = {},
): void {
  config = { ...DEFAULTS }
  if (typeof opts.apiBase === 'string') config.apiBase = opts.apiBase.replace(/\/+$/, '')
  if (opts.mode === 'edit' || opts.mode === 'readonly') config.mode = opts.mode
  if (opts.definitionCode !== undefined) config.definitionCode = opts.definitionCode
  // 高频误写（embed 注释与 SKILL 曾这么示例）：api.ts 的 URL 已带 /api，
  // apiBase 再给 '/api' 会拼成 /api/api/...。不改变入参，只把错误喊出来。
  if (/\/api$/i.test(config.apiBase)) {
    console.warn(
      '[procedo-designer] apiBase 应为 /api 之前的前缀（同域根路径用 ""，挂子路径用 "/designer"）；' +
        `收到 "${config.apiBase}" 会拼成 "${config.apiBase}/api/..."`,
    )
  }
}

export const designerConfig = {
  apiBase: (): string => config.apiBase,
  readonly: (): boolean => config.mode === 'readonly',
  definitionCode: (): string | null => config.definitionCode,
}
