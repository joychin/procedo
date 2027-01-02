/** Agent 对话协同示例面板（批 4b / 定位 2）。
 *
 * 演示一条完整闭环（方案 5.2 时序）：
 *   宿主会话持权威 spec + seq（或内部演示会话）→ Agent 提交完整候选 JSON（带 baseSeq）
 *   → diffSpecs 展示「相对当前稿差异」与（若已过期）「期间画布手改差异」
 *   → 人选择采用 /（stale 时需显式勾选确认覆盖）/ 放弃
 *   → 隔离模拟（可填真实组织里存在的 start_user，默认不落业务库）
 *   → 显式确认发布当前权威稿（带 published_by 归因）或导出 JSON。
 *
 * 也可不引本组件，直接用 agentSession.ts 的纯函数 + <FlowEditor spec onSpecChange> 组装自己的对话壳。
 */

import { useMemo, useState, type CSSProperties } from 'react'
import { createRoot } from 'react-dom/client'
import { FlowEditor } from '../FlowEditor'
import {
  adoptCandidate,
  applyCanvasEdit,
  createAgentSession,
  discardCandidate,
  evaluateCandidate,
  submitAgentCandidate,
  type AgentSessionState,
} from '../core/agentSession'
import { type DraftDiffSummary } from '../core/diffSpecs'
import {
  fullCapabilities,
  mergeCapabilities,
  type CapabilityOverrides,
  type DesignerAdapter,
  type FieldOverrideMap,
  type PropertySectionExtension,
} from '../core/contract'
import { createHttpDesignerAdapter } from '../core/httpAdapter'
import type { PublishResult, SimulationReport, Spec } from '../types'

export type AgentCollabPanelProps = {
  initialSpec: Spec
  adapter?: DesignerAdapter
  apiBase?: string
  /** 默认全开编辑但关闭编辑器内嵌发布（publish: false），统一走右侧显式确认发布 */
  capabilities?: CapabilityOverrides
  /** 发布归因操作人预填值（宿主正式环境应由服务端会话身份决定，勿信前端自报） */
  publishedBy?: string
  height?: number | string
  extensions?: PropertySectionExtension[] | Record<string, PropertySectionExtension>
  fieldOverrides?: FieldOverrideMap
}

function diffList(title: string, diff: DraftDiffSummary) {
  return (
    <div style={{ marginTop: 6 }}>
      <div style={{ fontSize: 12, color: '#646a73' }}>{title}</div>
      {diff.entries.length === 0 && <div style={{ fontSize: 12, color: '#8f959e' }}>（无结构/语义差异）</div>}
      {diff.entries.map((e, i) => (
        <div key={`${e.kind}:${e.key}:${i}`} style={{ fontSize: 12, padding: '2px 0' }}>
          <strong>[{e.action}]</strong> {e.key}
          {e.detail ? <span style={{ color: '#646a73' }}> · {e.detail}</span> : null}
        </div>
      ))}
    </div>
  )
}

function makeDemoCandidate(current: Spec): Spec {
  const next = structuredClone(current)
  const existing = new Set(next.nodes.map((n) => n.code))
  let code = 'demo_review'
  for (let i = 2; existing.has(code); i += 1) code = `demo_review_${i}`
  const firstFlow = next.flows[0]
  next.nodes.push({ code, name: '演示复核', kind: 'user_task' })
  if (firstFlow) {
    const originalTarget = firstFlow.target
    next.flows = next.flows.map((f, idx) =>
      idx === 0 ? { ...f, target: code } : f,
    )
    next.flows.push({ source: code, target: originalTarget })
  }
  next.layout = next.layout ?? {}
  next.layout[code] = { x: 360, y: 240 }
  return next
}

export function AgentCollabPanel(props: AgentCollabPanelProps) {
  const {
    initialSpec,
    adapter: adapterProp,
    apiBase,
    capabilities,
    publishedBy,
    height = '100%',
    extensions,
    fieldOverrides,
  } = props

  const adapter = useMemo(
    () => adapterProp ?? (apiBase !== undefined ? createHttpDesignerAdapter({ apiBase }) : {}),
    [adapterProp, apiBase],
  )
  const editorCaps = useMemo(
    () => mergeCapabilities({ ...fullCapabilities(), publish: false }, capabilities),
    // 编辑器实例挂载期固定配置（FlowEditor 内部也只初始化一次）
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  )

  const [session, setSession] = useState<AgentSessionState>(() => createAgentSession(initialSpec))
  const [jsonText, setJsonText] = useState('')
  const [inputError, setInputError] = useState<string | null>(null)
  const [forceOk, setForceOk] = useState(false)

  const [startUser, setStartUser] = useState('')
  const [simReport, setSimReport] = useState<SimulationReport | null>(null)
  const [simTargetLabel, setSimTargetLabel] = useState('')
  const [simError, setSimError] = useState<string | null>(null)
  const [simBusy, setSimBusy] = useState(false)

  const [publishBy, setPublishBy] = useState(publishedBy ?? '')
  const [publishAgree, setPublishAgree] = useState(false)
  const [publishMsg, setPublishMsg] = useState<string | null>(null)
  const [publishBusy, setPublishBusy] = useState(false)

  const evaluation = evaluateCandidate(session)

  const handleSubmitCandidate = (raw: Spec, note?: string) => {
    try {
      setSession((s) => submitAgentCandidate(s, raw, note))
      setForceOk(false)
      setInputError(null)
    } catch (e) {
      setInputError(String(e instanceof Error ? e.message : e))
    }
  }

  const handleAdopt = (force: boolean) => {
    const res = adoptCandidate(session, { force })
    if (!res.adopted) {
      setInputError(res.reason ?? '未能采用候选')
      return
    }
    setInputError(null)
    setForceOk(false)
    setSession(res.state)
  }

  const runSimulate = async (target: Spec, label: string) => {
    if (!adapter.simulate) {
      setSimError('当前 adapter 未接入 simulate（缺后端隔离模拟接口）')
      return
    }
    setSimBusy(true)
    setSimError(null)
    try {
      const report = await adapter.simulate(target, {
        variables: {},
        ...(startUser.trim() ? { start_user: startUser.trim() } : {}),
      })
      setSimReport(report)
      setSimTargetLabel(label)
    } catch (e) {
      setSimError(String(e instanceof Error ? e.message : e))
    } finally {
      setSimBusy(false)
    }
  }

  const doPublish = async () => {
    if (!adapter.publish) {
      setPublishMsg('当前 adapter 未接入 publish，请用「导出 JSON」后走你们的 CI/CD 发布')
      return
    }
    setPublishBusy(true)
    setPublishMsg(null)
    try {
      const res: PublishResult = await adapter.publish(session.spec, {
        published_by: publishBy.trim() || undefined,
      })
      setPublishMsg(`已发布 v${res.version}.${res.revision}（当前生效版本；老实例仍按原快照跑完）`)
      setPublishAgree(false)
    } catch (e) {
      setPublishMsg(`发布失败：${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setPublishBusy(false)
    }
  }

  const downloadJson = () => {
    const blob = new Blob([JSON.stringify(session.spec, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${session.spec.code}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const card: CSSProperties = {
    border: '1px solid #e5e6eb',
    borderRadius: 6,
    padding: 10,
    marginBottom: 10,
    background: '#fff',
    fontSize: 13,
  }

  return (
    <div
      className="procedo-designer procedo-agent-collab"
      data-testid="agent-collab-panel"
      style={{ display: 'flex', width: '100%', height, minHeight: 480, border: '1px solid #dee0e3', borderRadius: 8, overflow: 'hidden' }}
    >
      {/* 左：宿主对话层（权威 spec + seq + 候选与操作） */}
      <div style={{ width: 380, flexShrink: 0, display: 'flex', flexDirection: 'column', overflowY: 'auto', background: '#f7f8fa', borderRight: '1px solid #dee0e3', padding: 10 }}>
        <div style={card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong>宿主会话状态</strong>
            <span className="chip" data-testid="session-seq">seq = {session.seq}</span>
          </div>
          <div style={{ fontSize: 12, color: '#646a73', marginTop: 4 }}>
            权威 JSON 在宿主会话（不在 designer 全局单例）。画布手改会推进 seq；Agent 候选带 baseSeq 回来核对。
          </div>
        </div>

        <div style={card}>
          <strong>1. 提交 Agent 候选 JSON（完整流程定义）</strong>
          <textarea
            aria-label="候选流程 JSON"
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
            placeholder="粘贴 Agent 输出的完整流程 JSON…"
            style={{ width: '100%', boxSizing: 'border-box', height: 84, marginTop: 6, fontSize: 12 }}
          />
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn"
              onClick={() => setJsonText(JSON.stringify(makeDemoCandidate(session.spec), null, 2))}
            >
              生成示例候选填入
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!jsonText.trim()}
              onClick={() => {
                try {
                  handleSubmitCandidate(JSON.parse(jsonText) as Spec, '文本框候选')
                } catch {
                  setInputError('候选 JSON 解析失败，请检查是否粘入了完整合法 JSON')
                }
              }}
            >
              提交为 Agent 候选
            </button>
          </div>
          {inputError && <div className="field-err" style={{ marginTop: 6 }}>{inputError}</div>}
        </div>

        <div style={card} data-testid="candidate-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong>2. 候选预览与采用</strong>
            {evaluation.status === 'fresh' && <span className="chip">与当前同源 · 可采用</span>}
            {evaluation.status === 'stale' && <span className="chip chip-danger">已过期 · 禁止盲盖</span>}
          </div>
          {evaluation.status === 'none' && (
            <div style={{ fontSize: 12, color: '#8f959e', marginTop: 6 }}>暂无待审候选。</div>
          )}
          {session.candidate && (
            <>
              <div style={{ fontSize: 12, color: '#646a73', marginTop: 4 }}>
                候选基于 baseSeq={session.candidate.baseSeq}，当前画布 seq={session.seq}
              </div>
              {diffList('候选相对当前画布稿的差异：', evaluation.diffFromCurrent)}
              {evaluation.status === 'stale' && evaluation.editsSinceBase && (
                <div style={{ background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 4, padding: 6, marginTop: 6 }}>
                  <div style={{ fontSize: 12, fontWeight: 600, color: '#ad4e00' }}>
                    生成候选期间画布被手改过（默认不自动覆盖）
                  </div>
                  {diffList('期间画布手改内容：', evaluation.editsSinceBase)}
                </div>
              )}
              <div style={{ marginTop: 8, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {evaluation.status === 'fresh' ? (
                  <button type="button" className="btn btn-primary" onClick={() => handleAdopt(false)}>
                    采用这版（替换画布）
                  </button>
                ) : null}
                <button type="button" className="btn" onClick={() => setSession((s) => discardCandidate(s))}>
                  放弃候选
                </button>
              </div>
              {evaluation.status === 'stale' && (
                <div style={{ marginTop: 8 }}>
                  <label style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'center' }}>
                    <input
                      type="checkbox"
                      checked={forceOk}
                      onChange={(e) => setForceOk(e.target.checked)}
                    />
                    我已看过上方手改差异，确认用候选覆盖当前画布
                  </label>
                  <button
                    type="button"
                    className="btn"
                    style={{ marginTop: 6 }}
                    disabled={!forceOk}
                    onClick={() => handleAdopt(true)}
                  >
                    强制覆盖采用（seq 前进）
                  </button>
                </div>
              )}
            </>
          )}
        </div>

        <div style={card}>
          <strong>3. 隔离模拟（预览用，默认不写业务库）</strong>
          <input
            aria-label="模拟发起人 start_user"
            placeholder="真实组织里的发起人账号 start_user（如 u_zhang）"
            value={startUser}
            onChange={(e) => setStartUser(e.target.value)}
            className="input"
            style={{ width: '100%', boxSizing: 'border-box', marginTop: 6 }}
          />
          <div style={{ display: 'flex', gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
            <button type="button" className="btn" disabled={simBusy} onClick={() => void runSimulate(session.spec, '当前权威稿')}>
              模拟当前稿
            </button>
            <button
              type="button"
              className="btn"
              disabled={simBusy || !session.candidate}
              onClick={() => session.candidate && void runSimulate(session.candidate.spec, '候选稿')}
            >
              模拟候选稿
            </button>
          </div>
          {simError && <div className="field-err" style={{ marginTop: 6 }}>{simError}</div>}
          {simReport && (
            <div data-testid="sim-report" style={{ marginTop: 6, fontSize: 12, background: '#f2f8f1', padding: 6, borderRadius: 4 }}>
              <div>对象：{simTargetLabel} · 终态：<strong>{simReport.final_state}</strong></div>
              <div>经过：{simReport.visited.join(' → ') || '(空)'}</div>
              {simReport.stalled_at && <div style={{ color: '#ad4e00' }}>卡在：{simReport.stalled_at}</div>}
            </div>
          )}
        </div>

        <div style={card}>
          <strong>4. 显式确认发布 或 导出 JSON</strong>
          <div style={{ fontSize: 12, color: '#646a73', marginTop: 4 }}>
            发布对象是「当前权威稿 seq={session.seq}」（未采用的候选不会被偷发）。
          </div>
          <input
            aria-label="发布人 published_by"
            className="input"
            style={{ width: '100%', boxSizing: 'border-box', marginTop: 6 }}
            placeholder="发布操作人 published_by（归因）"
            value={publishBy}
            onChange={(e) => setPublishBy(e.target.value)}
          />
          <label style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'center', marginTop: 6 }}>
            <input
              type="checkbox"
              checked={publishAgree}
              onChange={(e) => setPublishAgree(e.target.checked)}
            />
            确认：已经在办的老单子照旧办完，新提的单走新流程
          </label>
          <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!publishAgree || publishBusy || !adapter.publish}
              title={adapter.publish ? '调用 adapter.publish(当前权威 spec)' : 'adapter 未接入 publish，可导出 JSON'}
              onClick={() => void doPublish()}
            >
              {publishBusy ? '发布中…' : '确认发布新版本'}
            </button>
            <button type="button" className="btn" onClick={downloadJson}>导出 JSON</button>
          </div>
          {publishMsg && <div data-testid="publish-msg" style={{ marginTop: 6, fontSize: 12 }}>{publishMsg}</div>}
        </div>
      </div>

      {/* 右：受控 FlowEditor——权威 spec 来自宿主会话 */}
      <div style={{ flex: 1, minWidth: 0, position: 'relative' }}>
        <FlowEditor
          spec={session.spec}
          onSpecChange={(next) => setSession((s) => applyCanvasEdit(s, next))}
          adapter={adapter}
          capabilities={editorCaps}
          {...(extensions !== undefined ? { extensions } : {})}
          {...(fieldOverrides !== undefined ? { fieldOverrides } : {})}
        />
      </div>
    </div>
  )
}

export type AgentCollabHandle = { unmount: () => void }

/** script 标签/任意后端页面一行挂载 Agent 对话协同示例（须先引 procedo-designer.css）。 */
export function mountAgentCollabPanel(
  el: HTMLElement | string,
  opts: AgentCollabPanelProps,
): AgentCollabHandle {
  const host = typeof el === 'string' ? document.querySelector<HTMLElement>(el) : el
  if (!host) throw new Error('mountAgentCollabPanel: 挂载点不存在')
  const root = createRoot(host)
  root.render(<AgentCollabPanel {...opts} />)
  return { unmount: () => root.unmount() }
}
