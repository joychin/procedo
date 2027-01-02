import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import { AgentCollabPanel } from './AgentCollabPanel'
import type { DesignerAdapter, PublishOptions, SimulateInput } from '../core/contract'
import type { Spec } from '../types'

function initial(): Spec {
  return {
    code: 'leave',
    name: '请假审批',
    nodes: [
      { code: 'start', kind: 'start', name: '开始' },
      { code: 'approve', kind: 'user_task', name: '主管审批' },
      { code: 'end', kind: 'end', name: '结束' },
    ],
    flows: [
      { source: 'start', target: 'approve' },
      { source: 'approve', target: 'end' },
    ],
    layout: {},
  }
}

afterEach(() => {
  cleanup()
})

describe('AgentCollabPanel 对话预览闭环', () => {
  it('提交候选 → diff 预览 → 采用后面布替换、seq+1、候选清空；发布走显式确认且带归因', async () => {
    const publish = vi.fn(async (_spec: Spec, _opts?: PublishOptions) => ({
      code: _spec.code, version: 5, revision: 1, breaking: false, triggered_rules: [], identical_to: null, status: 'published',
    }))
    const simulate = vi.fn(async (_spec: Spec, _input: SimulateInput) => ({
      instance_id: 'sim-1', definition_code: 'leave', final_state: 'completed', visited: ['start', 'approve', 'end'], stubbed: [], stalled_at: null, route_decisions: [],
    }))
    const adapter: DesignerAdapter = { publish, simulate }
    render(<AgentCollabPanel initialSpec={initial()} adapter={adapter} />)

    fireEvent.click(screen.getByRole('button', { name: '生成示例候选填入' }))
    fireEvent.click(screen.getByRole('button', { name: '提交为 Agent 候选' }))
    await screen.findByText('与当前同源 · 可采用')
    expect(screen.getByText('seq = 0')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '采用这版（替换画布）' }))
    expect(screen.getByTestId('session-seq').textContent).toBe('seq = 1')
    expect(screen.getByText('暂无待审候选。')).toBeTruthy()

    // 模拟：填真实 start_user 后走 adapter.simulate，不写业务库
    fireEvent.change(screen.getByLabelText('模拟发起人 start_user'), { target: { value: 'u_zhang' } })
    fireEvent.click(screen.getByRole('button', { name: '模拟当前稿' }))
    await screen.findByText(/completed/)
    expect(simulate.mock.calls[0]?.[1]).toMatchObject({ start_user: 'u_zhang' })

    // 未勾选确认前发布按钮不可点；勾选并填 published_by 后调 adapter.publish(当前权威稿)
    const pubBtn = screen.getByRole('button', { name: '确认发布新版本' }) as HTMLButtonElement
    expect(pubBtn.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('发布人 published_by'), { target: { value: 'u_admin' } })
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(pubBtn)
    await waitFor(() => expect(publish).toHaveBeenCalledTimes(1))
    expect(publish.mock.calls[0]?.[0]).toMatchObject({ code: 'leave' })
    expect(publish.mock.calls[0]?.[1]).toEqual({ published_by: 'u_admin' })
    await screen.findByText(/已发布 v5\.1/)
  })

  it('候选生成期间画布被手改：UI 标过期并隐藏直接采用，勾选确认后才允许强制覆盖', async () => {
    const { container } = render(<AgentCollabPanel initialSpec={initial()} />)
    fireEvent.click(screen.getByRole('button', { name: '生成示例候选填入' }))
    fireEvent.click(screen.getByRole('button', { name: '提交为 Agent 候选' }))
    await screen.findByText('与当前同源 · 可采用')

    // 在右侧流程设置里改流程名称 → 触发 onSpecChange 手改回写 seq=1（无需画布节点 DOM 命中）
    const nameInput = (await waitFor(() => {
      const input = Array.from(container.querySelectorAll('input')).find((el) => el.value === '请假审批')
      expect(input).toBeTruthy()
      return input!
    })) as HTMLInputElement
    fireEvent.change(nameInput, { target: { value: '手改的流程名称' } })

    await screen.findByText('已过期 · 禁止盲盖')
    expect(screen.getByTestId('session-seq').textContent).toBe('seq = 1')
    expect(screen.queryByRole('button', { name: '采用这版（替换画布）' })).toBeNull()

    // 勾选确认覆盖前强制按钮禁用；勾选后点击，手改被候选替换且 seq 再 +1
    const forceBtn = screen.getByRole('button', { name: '强制覆盖采用（seq 前进）' }) as HTMLButtonElement
    expect(forceBtn.disabled).toBe(true)
    fireEvent.click(screen.getByLabelText(/我已看过上方手改差异/))
    fireEvent.click(forceBtn)
    await screen.findByText('暂无待审候选。')
    expect(screen.getByTestId('session-seq').textContent).toBe('seq = 2')
  })
})
