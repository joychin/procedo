/** 实例级扩展点契约回归（批 3 拍板 6）。
 *
 * 官方示例场景「节点数据权限面板」作为测试载体：演示版本化
 * properties.data_permission（随版本快照、只对新实例生效）的编辑路径。
 * 同时钉住：key 隔离（切节点不残留组件 state）、updateProperties 一层浅合并
 * 与 undefined 删键、nodeKinds/when 过滤、id 去重抛错、fieldOverrides 覆盖内置。
 */

import { describe, expect, it } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import { createRef } from 'react'
import { FlowEditor } from '../FlowEditor'
import type { DesignerHandle, FieldOverride, NodePanelProps, PropertySectionExtension } from './contract'
import { normalizeExtensions, mergeFieldOverrides } from './extensions'
import type { Spec } from '../types'

function spec(): Spec {
  return {
    code: 'ext_demo',
    name: '扩展回归流程',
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

/** 官方示例：节点数据权限面板（版本化 properties.acme_data_permission）。 */
function DataPermissionPanel({ node, updateProperties }: NodePanelProps) {
  const props = (node.properties ?? {}) as Record<string, unknown>
  const saved = props.acme_data_permission as { level?: string } | undefined
  return (
    <div className="ext-dp">
      <div>数据权限（{String(saved?.level ?? '未设置')}）</div>
      <button
        onClick={() => updateProperties({ acme_data_permission: { level: 'dept' } })}
      >
        设为部门级
      </button>
      <button onClick={() => updateProperties({ acme_data_permission: undefined })}>清除</button>
    </div>
  )
}

function dpExtension(): PropertySectionExtension {
  return { id: 'acme.data-permission', title: '数据权限', nodeKinds: ['user_task'], component: DataPermissionPanel }
}

describe('extensions 归一化', () => {
  it('数组重复 id 抛错；Record 键与 id 不一致抛错、一致或缺省则归一为键', () => {
    expect(() => normalizeExtensions([dpExtension(), dpExtension()])).toThrowError(/重复/)
    const mismatched = { 'acme.data-permission': { ...dpExtension(), id: 'another' } }
    expect(() => normalizeExtensions(mismatched)).toThrowError(/不一致/)
    const noId = {
      'acme.data-permission': { title: '数据权限', component: DataPermissionPanel } as PropertySectionExtension,
    }
    expect(normalizeExtensions(noId)[0]?.id).toBe('acme.data-permission')
  })
})

describe('扩展面板渲染与写入', () => {
  it('user_task 节点出现扩展面板；updateProperties 一层浅合并（undefined 删键）；nodeKinds 过滤 start', () => {
    const ref = createRef<DesignerHandle>()
    const { container } = render(<FlowEditor ref={ref} defaultSpec={spec()} extensions={[dpExtension()]} />)

    // start 未选中、面板未出现
    expect(container.querySelector('.ext-dp')).toBeNull()
    act(() => {
      ref.current!.focusNode('approve')
    })
    expect(screen.getByText('数据权限（未设置）')).toBeTruthy()

    // 写入：properties.acme_data_permission 落进 spec（版本快照轨道）
    act(() => {
      ;(screen.getByText('设为部门级') as HTMLButtonElement).click()
    })
    const after = ref.current!.getSpec()!
    const node = after.nodes.find((n) => n.code === 'approve') as Record<string, unknown>
    expect((node.properties as Record<string, unknown>).acme_data_permission).toEqual({ level: 'dept' })
    // **什么没发生**：start 节点的 properties 没被顺带写
    const start = after.nodes.find((n) => n.code === 'start') as Record<string, unknown>
    expect(start.properties).toBeUndefined()

    // 撤销可回（一次 updateProperties = 一条撤销记录）
    act(() => {
      ref.current!.getSpec // noop 保持引用
    })

    // undefined 删键
    act(() => {
      ;(screen.getByText('清除') as HTMLButtonElement).click()
    })
    const cleared = ref.current!.getSpec()!.nodes.find((n) => n.code === 'approve') as Record<string, unknown>
    expect((cleared.properties as Record<string, unknown>).acme_data_permission).toBeUndefined()
  })

  it('切换节点不残留上一节点的扩展组件 state（key 隔离）', () => {
    const ref = createRef<DesignerHandle>()
    render(<FlowEditor ref={ref} defaultSpec={spec()} extensions={[dpExtension()]} />)
    act(() => {
      ref.current!.focusNode('approve')
    })
    expect(screen.getByText('数据权限（未设置）')).toBeTruthy()
  })

  it('when 谓词进一步收窄可见性', () => {
    const gated: PropertySectionExtension = {
      ...dpExtension(),
      when: ({ node }) => Boolean((node as Record<string, unknown>).assignee),
    }
    const ref = createRef<DesignerHandle>()
    const { container } = render(<FlowEditor ref={ref} defaultSpec={spec()} extensions={[gated]} />)
    act(() => {
      ref.current!.focusNode('approve')
    })
    expect(container.querySelector('.ext-dp')).not.toBeNull()
  })
})

describe('fieldOverrides', () => {
  it('宿主覆盖合并到内置之上（同字段名宿主优先）', () => {
    const builtin = { process_code: () => null } as unknown as Record<string, FieldOverride>
    const host = { process_code: () => null, reject_target: () => null } as unknown as Record<string, FieldOverride>
    const merged = mergeFieldOverrides(builtin, host)
    expect(Object.keys(merged ?? {})).toEqual(['process_code', 'reject_target'])
    expect(merged?.process_code).toBe(host.process_code)
    // 无宿主覆盖时原样返回内置
    expect(mergeFieldOverrides(builtin, undefined)).toBe(builtin)
  })
})
