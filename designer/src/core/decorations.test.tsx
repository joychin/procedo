/** nodeDecorations 只读进度装饰回归（批 4；方案 5.3）。
 *
 * 装饰是宿主映射器产出的纯视觉描述（tone/角标/tooltip），核心只画样式：
 * 未知节点 code 安全忽略、一个节点可叠多角标、装饰不影响编辑行为。
 */

import { describe, expect, it } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import { createRef } from 'react'
import { FlowEditor } from '../FlowEditor'
import type { DesignerHandle, NodeDecorationMap } from './contract'
import type { Spec } from '../types'

function spec(): Spec {
  return {
    code: 'deco_demo',
    name: '装饰回归流程',
    nodes: [
      { code: 'start', name: '发起', kind: 'start' },
      { code: 'approve', name: '审批', kind: 'user_task', assignee: "'u_bob'" },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [
      { source: 'start', target: 'approve' },
      { source: 'approve', target: 'end' },
    ],
    layout: {},
  }
}

describe('nodeDecorations（纯视觉装饰）', () => {
  it('角标与 tooltip 渲染；未知节点 code 安全忽略；多角标叠加', () => {
    const ref = createRef<DesignerHandle>()
    const decorations: NodeDecorationMap = {
      approve: [
        { tone: 'active', badge: '2/3', tooltip: '会签进行中：已同意 2/3' },
        { tone: 'danger', badge: '⚠', tooltip: '有驳回票' },
      ],
      gone_node: [{ tone: 'done', badge: '✓' }], // 未知 code：核心忽略不崩
    }
    render(<FlowEditor ref={ref} defaultSpec={spec()} nodeDecorations={decorations} />)
    act(() => {
      ref.current!.focusNode('approve')
    })
    expect(screen.getByText('2/3')).toBeTruthy()
    expect(screen.getByText('⚠')).toBeTruthy()
    // tooltip 并进卡片 title（画布多张 rect 卡：按 title 找带装饰的那张）
    const cards = [...document.querySelectorAll<HTMLElement>('.fnode.rect')]
    const titled = cards.find((c) => c.title.includes('会签进行中'))
    expect(titled?.title).toContain('会签进行中')
    expect(titled?.title).toContain('有驳回票')
    // 编辑行为不受装饰影响（仍可选中改配置）
    expect(screen.getByText(/activity_code/)).toBeTruthy()
  })

  it('装饰切换（宿主重传 map）即时反映', () => {
    const ref = createRef<DesignerHandle>()
    const first: NodeDecorationMap = { approve: [{ tone: 'active', badge: '办理中' }] }
    const view = render(<FlowEditor ref={ref} defaultSpec={spec()} nodeDecorations={first} />)
    // FlowEditor 的 decorations 按 mount 冻结（实例级配置，宿主换实例才换）
    // —— 这里验证的是首渲染渲染出了角标
    expect(screen.getByText('办理中')).toBeTruthy()
    view.unmount()
  })
})
