/** 批 4b DefinitionManagerShell 行为测试（业务可见断言 + 「什么没发生」断言） */

import { act, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import {
  DefinitionManagerShell,
  mountDefinitionManager,
} from './DefinitionManagerShell'
import type { DesignerAdapter } from '../core/contract'
import type { Spec } from '../types'

function flowSpec(code: string, name = code): Spec {
  return {
    code,
    name,
    nodes: [
      { code: 'start', name: '开始', kind: 'start' },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [{ source: 'start', target: 'end' }],
    layout: {},
  }
}

afterEach(() => {
  cleanup()
})

describe('DefinitionManagerShell', () => {
  it('默认只读兜底：列表/版本/diff 可看，打开优先读已发布版；保存/发布/新建按钮均不出现', async () => {
    const adapter: DesignerAdapter = {
      listDefinitions: vi.fn(async () => [
        { code: 'leave', name: '请假审批', draft_version: 3, published_version: 2, updated_at: '2027-01-02' },
      ]),
      loadDefinition: vi.fn(async (code: string, opts?: { published?: boolean }) => ({
        code,
        name: opts?.published ? '请假审批（线上版）' : '请假审批（草稿）',
        draft_version: 3,
        published_version: 2,
        spec: flowSpec(code, opts?.published ? '线上版图纸' : '草稿版图纸'),
      })),
      saveDraft: vi.fn(async (code: string) => ({ code, version: 4, status: 'draft' })),
      publish: vi.fn(async () => ({ code: 'leave', version: 3, revision: 0, breaking: false, triggered_rules: [], identical_to: null, status: 'published' })),
      listVersions: vi.fn(async () => [
        { major: 2, revision: 0, breaking: false, published_at: '2027-01-01', published_by: 'admin' },
      ]),
      getVersion: vi.fn(async () => flowSpec('leave', 'v2 快照')),
    }
    render(<DefinitionManagerShell adapter={adapter} initialCode="leave" />)

    await screen.findByText('线上版图纸')
    expect(adapter.loadDefinition).toHaveBeenCalledWith('leave', { published: true })
    expect(screen.queryByRole('button', { name: '新建并打开' })).toBeNull()
    expect(screen.queryByRole('button', { name: /^发布/ })).toBeNull()
    expect(screen.queryByRole('button', { name: '保存草稿' })).toBeNull()

    // 只读下版本历史可看：点开抽屉能看到 v2.0
    const { fireEvent } = await import('@testing-library/react')
    fireEvent.click(screen.getByRole('button', { name: '版本历史' }))
    await screen.findByText('v2.0')
    expect(adapter.saveDraft).not.toHaveBeenCalled()
    expect(adapter.publish).not.toHaveBeenCalled()
  })

  it('files 模式读 /api/files 文件清单并标出无效 JSON，不混成数据库定义列表', async () => {
    const adapter: DesignerAdapter = {
      describeEnvironment: vi.fn(async () => ({
        source: 'files' as const,
        definitions_dir: '/tmp/defs',
        session_ephemeral: false,
        vocabulary_source: '',
        vocabulary_functions: [],
      })),
      listFiles: vi.fn(async () => ({
        dir: '/tmp/defs',
        files: [
          { file: 'a.json', code: 'good_flow', name: '好流程', valid: true, error: '', updated_at: '' },
          { file: 'bad.json', code: 'broken', name: '坏流程', valid: false, error: '缺少 end 节点', updated_at: '' },
        ],
      })),
      getFile: vi.fn(async () => ({ file: 'a.json', spec: flowSpec('good_flow', '好流程'), dir: '/tmp/defs' })),
      listDefinitions: vi.fn(async () => []),
    }
    render(<DefinitionManagerShell adapter={adapter} />)
    await screen.findByText(/目录 JSON 文件（\/api\/files）/)
    await screen.findByText('坏流程')
    expect(screen.getByText(/JSON\/装载无效/)).toBeTruthy()
    await waitFor(() => expect(adapter.getFile).toHaveBeenCalledWith('a.json'))
  })

  it('edit 模式复制历史版到画布只是未保存修改：不自动写草稿，画布上出现快照内容', async () => {
    const { fireEvent } = await import('@testing-library/react')
    const adapter: DesignerAdapter = {
      listDefinitions: vi.fn(async () => [
        { code: 'leave', name: '请假审批', draft_version: 1, published_version: 2, updated_at: '' },
      ]),
      loadDefinition: vi.fn(async (code: string) => ({
        code,
        name: '当前草稿',
        draft_version: 1,
        published_version: 2,
        spec: flowSpec(code, '当前草稿图纸'),
      })),
      listVersions: vi.fn(async () => [
        { major: 1, revision: 0, breaking: false, published_at: '2026-12-30', published_by: 'root' },
      ]),
      getVersion: vi.fn(async () => flowSpec('leave', '历史版节点已替换')),
      saveDraft: vi.fn(async (code: string) => ({ code, version: 2, status: 'draft' })),
    }
    render(<DefinitionManagerShell adapter={adapter} mode="edit" initialCode="leave" />)
    await screen.findByText('当前草稿图纸')

    fireEvent.click(screen.getByRole('button', { name: '版本历史' }))
    fireEvent.click(await screen.findByRole('button', { name: '复制到画布' }))
    await screen.findByText('历史版节点已替换')
    expect(adapter.saveDraft).not.toHaveBeenCalled()
  })

  it('mountDefinitionManager 免 React 挂载与 unmount 卸载可用', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const handle = mountDefinitionManager(host, { adapter: {} })
    await waitFor(() => expect(host.querySelector('[data-testid="definition-manager-shell"]')).not.toBeNull())
    act(() => handle.unmount())
    expect(host.querySelector('[data-testid="definition-manager-shell"]')).toBeNull()
    host.remove()
  })
})
