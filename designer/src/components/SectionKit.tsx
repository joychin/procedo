/** 流程设置面板的共用小件:折叠节 + JSON 映射编辑框。
 *  从 ProcessSettings 拆出(该文件超 400 行);响应契约节(InvocationResponseSection)共用。 */

import { useState } from 'react'

export function Collapsible({ title, hint, defaultOpen = false, children }: {
  title: string
  hint?: string
  defaultOpen?: boolean
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="ps-section">
      <button type="button" className="ps-section-head" onClick={() => setOpen(!open)}>
        <span className={`chevron ${open ? 'open' : ''}`}>▸</span>
        <span>{title}</span>
        {hint && <span className="opt">{hint}</span>}
      </button>
      {open && <div className="ps-section-body">{children}</div>}
    </div>
  )
}

export function JsonMappingField({ label, value, onChange }: {
  label: string
  value: Record<string, string>
  onChange: (next: Record<string, string>) => void
}) {
  const [text, setText] = useState(() => JSON.stringify(value ?? {}, null, 2))
  const [bad, setBad] = useState(false)
  return (
    <div className="field">
      <div className="field-label"><span>{label}</span></div>
      <textarea
        className={`json-area ${bad ? 'bad' : ''}`}
        rows={3}
        spellCheck={false}
        value={text}
        onChange={(e) => {
          const t = e.target.value
          setText(t)
          try {
            const parsed = JSON.parse(t || '{}')
            onChange(parsed)
            setBad(false)
          } catch {
            setBad(true)
          }
        }}
      />
      {bad && <div className="json-bad">JSON 格式有误,修正后自动生效</div>}
    </div>
  )
}
