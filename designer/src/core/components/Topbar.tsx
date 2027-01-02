/** 顶栏:返回 / 定义信息 / 生命周期状态 / 保存状态 / 校验与发布动作。
 *  按钮显隐统一读实例能力表（拍板 5）：保存 ← saveDraft、发布 ← publish、
 *  试运行/场景 ← simulate、其余编辑动作 ← 任一编辑能力；能力开而 adapter
 *  方法缺失时按钮置灰并说明（当前环境未接入该能力），不假绿。 */

import { useState } from 'react'
import { useCanEdit, useEditor, useEditorAdapter, useEditorCapabilities, useEditorInstance } from '../EditorProvider'
import { ScenarioDialog } from './ScenarioDialog'

export function Topbar() {
  const editor = useEditorInstance()
  const adapter = useEditorAdapter()
  const caps = useEditorCapabilities()
  const editable = useCanEdit()
  const defInfo = useEditor((s) => s.defInfo)
  const viewingPublished = useEditor((s) => s.viewingPublished)
  const spec = useEditor((s) => s.spec)
  const issues = useEditor((s) => s.issues)
  const saveState = useEditor((s) => s.saveState)
  const dirty = useEditor((s) => s.dirty)
  const saveNow = useEditor((s) => s.saveNow)
  const back = useEditor((s) => s.closeDefinition)
  const setPublishOpen = useEditor((s) => s.setPublishOpen)
  const setRightTab = useEditor((s) => s.setRightTab)
  const undo = useEditor((s) => s.undo)
  const redo = useEditor((s) => s.redo)
  const relayout = useEditor((s) => s.relayout)
  const openDryRun = useEditor((s) => s.openDryRun)
  const exportSpec = useEditor((s) => s.exportSpec)
  const runtime = useEditor((s) => s.runtime)
  const past = useEditor((s) => s.past.length)
  const future = useEditor((s) => s.future.length)
  // 场景(审阅动作,只读模式同样可用(零副作用))
  const [scenarioOpen, setScenarioOpen] = useState(false)
  // 只读(宿主嵌入):审计面——保存/撤销/重排/校验/发布全部隐藏
  const readonly = !editable
  // 能力开而 adapter 缺方法 = 当前环境未接入：按钮置灰说明，不假绿
  const saveMissing = caps.saveDraft && defInfo?.source === 'file'
    ? !adapter.saveFile
    : caps.saveDraft && defInfo?.source === 'db'
      ? !adapter.saveDraft
      : false
  const publishMissing = caps.publish && !adapter.publish

  // 未打开流程:编辑态不渲染顶栏(品牌与模式切换在外壳模式条里,空 header 会留一条白带);
  // 只读嵌入没有模式条,品牌留在这里
  if (!defInfo || !spec) {
    return readonly ? brandOnly() : null
  }
  const errorCount = issues.filter((i) => i.level === 'error').length
  const warnCount = issues.filter((i) => i.level === 'warning').length

  return (
    <header className="topbar">
      {readonly && brandOnly()}
      <button className="icon-btn" onClick={back} title="关闭当前流程">←</button>
      {!readonly && <span className="brand-sub">流程设计器</span>}
      <div className="def-info">
        <span className="def-name">{spec.name || defInfo.name || defInfo.code}</span>
        <span className="def-code">{defInfo.fileName ?? defInfo.code}</span>
        {/* 来源：文件=目录里的 JSON（保存写回它）；local=浏览器本地文件（未入库） */}
        {defInfo.source === 'file' && <span className="chip" title="保存直接写回这个 JSON 文件">JSON 文件</span>}
        {defInfo.source === 'local' && (
          <span className="chip chip-draft" title="浏览器里打开的本地文件——保存即下载，未入库">未入库</span>
        )}
        {viewingPublished && (
          <span className="chip" title="只读审计：显示最新发布版（服务端草稿不在此视图）">
            只读·发布版
          </span>
        )}
        {!viewingPublished && defInfo.source !== 'local' && defInfo.draftVersion != null && (
          <span className="chip chip-draft">草稿 v{defInfo.draftVersion}</span>
        )}
        {defInfo.source !== 'local' && defInfo.publishedVersion != null && (
          <span className="chip chip-pub">v{defInfo.publishedVersion} 已发布</span>
        )}
        {defInfo.source === 'file' && defInfo.publishedVersion == null && (
          <span className="chip" title="该 code 尚无已发布版本——对比线上版与版本判定预演不可用">未发布</span>
        )}
      </div>
      <div className="spacer" />
      {!readonly && (
        <>
          <button className="icon-btn" onClick={undo} disabled={!past} title="撤销 (Ctrl+Z)">↺</button>
          <button className="icon-btn" onClick={redo} disabled={!future} title="重做 (Ctrl+Shift+Z)">↻</button>
          <button className="icon-btn" onClick={relayout} title="按分层重新排布全部节点">⌗</button>
        </>
      )}
      {caps.simulate && (
        <button className="btn" onClick={openDryRun} title="路由预演 + 完整模拟(草稿可跑,证据先于发布)">▶ 试运行</button>
      )}
      {caps.simulate && (
        <button className="btn" onClick={() => setScenarioOpen(true)} title="场景回归:可复跑脚本 + 断言(与 CI 同一份文件)">🧪 场景</button>
      )}
      {!readonly && (
        <>
          <button
            className={`btn ${dirty ? 'btn-primary' : ''}`}
            onClick={() => void saveNow()}
            // 本地会话的保存＝导出（没有落盘通道），所以不看 dirty——随时可导出
            disabled={saveMissing || (defInfo.source !== 'local' && (!dirty || saveState === 'saving'))}
            title={
              saveMissing
                ? '当前环境未接入保存能力（adapter 缺 saveDraft/saveFile）'
                : defInfo.source === 'file'
                  ? '保存并写回 JSON 文件 (Ctrl+S / Cmd+S)'
                  : defInfo.source === 'local'
                    ? '导出为 JSON 文件 (Ctrl+S / Cmd+S)——本地会话没有其他落盘通道'
                    : '保存草稿 (Ctrl+S / Cmd+S)'
            }
          >
            {saveState === 'saving'
              ? '保存中…'
              : dirty
                ? defInfo.source === 'local' ? '● 导出' : '● 保存'
                : defInfo.source === 'local' ? '导出' : '已保存'}
          </button>
          <span className={`save-state ${saveState}`}>
            {saveState === 'saving' && '保存中…'}
            {saveState === 'saved' && '✓ 已保存'}
            {saveState === 'error' && '✕ 保存失败'}
            {saveState === 'idle' && ''}
          </span>
          <button className={`btn ${errorCount ? 'btn-danger' : ''}`} onClick={() => { setRightTab('issues'); void editor.getState().validateNow() }} title="运行设计时校验">
            校验{errorCount ? ` · ${errorCount}错` : ''}{!errorCount && warnCount ? ` · ${warnCount}警` : ''}
          </button>
          {/* 本地会话没有「已保存」这个概念（保存即下载），独立导出按钮只对入库来源有意义 */}
          {defInfo.source !== 'local' && (
            <button
              className="btn"
              onClick={() => void exportSpec()}
              title="导出为 JSON 文件（不含画布坐标）——提交 git 后由流水线 deploy"
            >
              导出
            </button>
          )}
          {/* 发布只存在于数据库形态：文件形态下进生产的那一步是 CI/CD 的 deploy；
              本地打开的 JSON（source=local）没有服务端草稿可发，同样不给入口。
              capabilities.publish 关闭或 adapter.publish 缺失时也不出/置灰 */}
          {caps.publish && runtime.source === 'db' && defInfo.source === 'db' && (
            <button
              className="btn btn-primary"
              disabled={publishMissing}
              title={publishMissing ? '当前环境未接入发布能力（adapter 缺 publish）' : undefined}
              onClick={() => setPublishOpen(true)}
            >
              {defInfo.publishedVersion != null ? `发布 v${defInfo.publishedVersion + 1}` : '发布 v1'}
            </button>
          )}
        </>
      )}
      {scenarioOpen && (
        <ScenarioDialog spec={spec} code={defInfo.code} onClose={() => setScenarioOpen(false)} />
      )}
    </header>
  )
}

/** 只读嵌入形态的品牌条(编辑态品牌归外壳模式条 ModeBar) */
function brandOnly() {
  return (
    <div className="brand">
      <span className="brand-name">procedo</span>
      <span className="brand-sub">流程设计器</span>
    </div>
  )
}
