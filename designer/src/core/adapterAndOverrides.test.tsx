/** 批 4a 复核修复回归：
 * 1. HTTP adapter.publish 直发当前 spec（不先 PUT 草稿再发无 body publish）；
 * 2. 发布确认对话框在 spec/defaultSpec（memory 来源）下可直接确认发布且不写草稿；
 * 3. fieldOverrides 按 basePath 点路径覆盖嵌套字段；
 * 4. 自定义 adapter.validate 返回的 ValidateIssue 合入校验面板状态。
 */

import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { SchemaForm } from './components/SchemaForm'
import { FlowEditor } from '../FlowEditor'
import { createEditorStore } from './editorStore'
import { EditorProvider } from './EditorProvider'
import { createHttpDesignerAdapter } from './httpAdapter'
import { fullCapabilities, type DesignerAdapter } from './contract'
import type { JSONSchema, Spec } from '../types'

function spec(): Spec {
  return {
    code: 'review_fix',
    name: '复核回归流程',
    nodes: [
      { code: 'start', name: '发起', kind: 'start' },
      { code: 'approve', name: '审批', kind: 'user_task' },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [
      { source: 'start', target: 'approve' },
      { source: 'approve', target: 'end' },
    ],
    layout: {},
  }
}

const publishResult = {
  code: 'review_fix',
  version: 1,
  revision: 2,
  breaking: false,
  triggered_rules: [],
  identical_to: null,
  status: 'published',
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('publish 直发当前内存 spec', () => {
  it('HTTP adapter.publish 只发一次带 body.spec 的 POST /publish，不写草稿接口', async () => {
    const calls: { url: string; method: string; body?: string }[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, method: init?.method ?? 'GET', body: init?.body as string | undefined })
        return new Response(JSON.stringify(publishResult), { status: 200 })
      }),
    )
    const adapter = createHttpDesignerAdapter({ apiBase: '/designer', actor: 'alice' })
    const s = spec()
    const res = await adapter.publish!(s)
    expect(res.version).toBe(1)
    expect(calls).toHaveLength(1)
    expect(calls[0].method).toBe('POST')
    expect(calls[0].url).toBe('/designer/api/definitions/review_fix/publish?published_by=alice')
    expect(JSON.parse(calls[0].body ?? '{}')).toEqual({ spec: s })
  })

  it('发布确认弹窗直接发内存 spec：不写 .drafts，memory 来源也能发', async () => {
    const adapter: DesignerAdapter = {
      validate: vi.fn(async () => ({ ok: true, issues: [] })),
      saveDraft: vi.fn(async (code: string) => ({ code, version: 9, status: 'draft' })),
      publish: vi.fn(async () => publishResult),
    }
    render(<FlowEditor defaultSpec={spec()} adapter={adapter} />)
    fireEvent.click(await screen.findByRole('button', { name: /发布/ }))
    const confirm = await screen.findByRole('button', { name: /确认发布/ })
    fireEvent.click(confirm)
    await waitFor(() => expect(adapter.publish).toHaveBeenCalledTimes(1))
    const firstCallSpec = (adapter.publish as unknown as ReturnType<typeof vi.fn>).mock.calls[0]?.[0]
    expect(firstCallSpec).toMatchObject({ code: 'review_fix' })
    expect(adapter.saveDraft).not.toHaveBeenCalled()
  })
})

describe('fieldOverrides 嵌套路径与自定义 adapter.validate', () => {
  it('嵌套字段按 basePath 点路径命中宿主 Override 并回写父对象', () => {
    const store = createEditorStore({ adapter: {}, capabilities: fullCapabilities() })
    const onChange = vi.fn()
    const schema: JSONSchema = {
      type: 'object',
      properties: {
        outer: {
          type: 'object',
          properties: { inner: { type: 'string' } },
        },
      },
    }
    render(
      <EditorProvider value={{ store, adapter: {}, capabilities: fullCapabilities() }}>
        <SchemaForm
          schema={schema}
          defs={{}}
          value={{ outer: { inner: 'old' } }}
          onChange={onChange}
          overrides={{
            'outer.inner': ({ value, onChange: change }) => (
              <button data-testid="custom-inner" onClick={() => change('new')}>
                自定义控件:{String(value)}
              </button>
            ),
          }}
        />
      </EditorProvider>,
    )
    fireEvent.click(screen.getByTestId('custom-inner'))
    expect(onChange).toHaveBeenCalledWith({ outer: { inner: 'new' } })
  })

  it('自定义 adapter.validate 追加的 ValidateIssue 进入 store.issues', async () => {
    const store = createEditorStore({
      adapter: {
        validate: async () => ({
          ok: false,
          issues: [
            {
              level: 'error',
              rule: 'acme.data_permission.required',
              message: '审批节点缺少数据权限级别',
              node: 'approve',
              flow: null,
            },
          ],
        }),
      },
      capabilities: fullCapabilities(),
      defaultSpec: spec(),
    })
    await store.getState().validateNow()
    expect(store.getState().issues.map((i) => i.rule)).toContain('acme.data_permission.required')
  })
})
