/** core 公开函数聚合（public-api.ts 的导出面；纯函数集中一处便于冻结与导出）。 */

export { diffSpecs } from './diffSpecs'
export type { DraftDiffEntry, DraftDiffSummary } from './diffSpecs'
export {
  fullCapabilities,
  readonlyCapabilities,
  capabilitiesForMode,
  hasEditCapability,
  mergeCapabilities,
} from './contract'
export { createMemoryDesignerAdapter } from '../FlowEditor'
export {
  createAgentSession,
  submitAgentCandidate,
  applyCanvasEdit,
  evaluateCandidate,
  adoptCandidate,
  discardCandidate,
} from './agentSession'
