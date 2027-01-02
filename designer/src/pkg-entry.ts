/** 本地 npm 包（bundler）入口：与 public-api.ts 运行时值一一对应。
 *
 * 与 `embed.tsx`（免构建 script 标签直开产物）的区别：本入口经
 * `vite.pkg.config.ts` 构建时保留裸 `react` / `react-dom` 外部依赖（不改写为
 * `./vendor/*.js`），由宿主 bundler 用自身安装的 React 解析——保证宿主把
 * `<FlowEditor />` 当子组件渲染时与宿主是同一个 React 实例（修复复核 P0）。
 *
 * 引入 CSS 由 Vite 抽取为 `dist-lib/procedo-designer.css`（导出名
 * `procedo-designer/style.css`），React 宿主 import 组件时一并 import 该 CSS。
 */

import './index.css'

export {
  mountProcedoDesigner,
  configureDesigner,
  FlowEditor,
  DefinitionManagerShell,
  mountDefinitionManager,
  AgentCollabPanel,
  mountAgentCollabPanel,
} from './embed'
export {
  fullCapabilities,
  readonlyCapabilities,
  capabilitiesForMode,
  hasEditCapability,
  mergeCapabilities,
  createMemoryDesignerAdapter,
  diffSpecs,
  createAgentSession,
  submitAgentCandidate,
  applyCanvasEdit,
  evaluateCandidate,
  adoptCandidate,
  discardCandidate,
} from './core/exports'
