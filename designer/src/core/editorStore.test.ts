/** Spike C 判据的正式回归（framework 化方案 第六节 + 4.4 同步协议）。
 *
 * 来源：designer 框架化定位方案（2027-01-02）批 0——实例级 store 与受控回灌
 * 最小原型四条通过判据；其中判据 3 同时回归旧 store.ts applySpecJson 用
 * Object.assign 合并导致「外部删掉的顶层键残留」的缺陷。
 */

import { describe, expect, it } from 'vitest'
import { createEditorStore } from './editorStore'
import { fullCapabilities, readonlyCapabilities } from './contract'
import type { Spec } from '../types'
import type { DesignerAdapter } from './contract'

const adapterStub: DesignerAdapter = {}

function baseSpec(): Spec {
  return {
    code: 'demo',
    name: '演示',
    nodes: [
      { code: 'start', name: '发起', kind: 'start' },
      { code: 'end', name: '结束', kind: 'end' },
    ],
    flows: [{ source: 'start', target: 'end' }],
    layout: {},
    input: { type: 'object' },
  }
}

describe('实例隔离（判据 1）', () => {
  it('同页两个实例互不影响：改 A 不动 B 的 spec/dirty/撤销栈', () => {
    const a = createEditorStore({ adapter: adapterStub, capabilities: fullCapabilities(), defaultSpec: baseSpec() })
    const b = createEditorStore({ adapter: adapterStub, capabilities: fullCapabilities(), defaultSpec: baseSpec() })

    a.getState().mutate((draft) => {
      draft.name = 'A 改的'
    })

    expect(a.getState().spec?.name).toBe('A 改的')
    expect(a.getState().dirty).toBe(true)
    expect(a.getState().past).toHaveLength(1)

    expect(b.getState().spec?.name).toBe('演示')
    expect(b.getState().dirty).toBe(false)
    expect(b.getState().past).toHaveLength(0)
  })
})

describe('受控回灌与回声抑制（判据 2）', () => {
  it('连续 3 次编辑、外层原样回传：past 仍 3 条、editSeq=3、不重复 emit 外部替换', () => {
    const seen: { seq: number; name: string }[] = []
    const store = createEditorStore({
      adapter: adapterStub,
      capabilities: fullCapabilities(),
      defaultSpec: baseSpec(),
      onSpecChange: (next, meta) => seen.push({ seq: meta.editSeq, name: next.name }),
    })

    for (const name of ['v1', 'v2', 'v3']) {
      store.getState().mutate((draft) => {
        draft.name = name
      })
      // 外层受控写法：把吐出的同一个对象引用传回
      store.getState().notifyControlledSpec(store.getState().spec!)
    }

    expect(seen.map((s) => s.seq)).toEqual([1, 2, 3])
    expect(store.getState().past).toHaveLength(3)

    // 深拷贝回传（宿主每次 render 克隆对象）也是回声，不是外部替换
    const cloned = JSON.parse(JSON.stringify(store.getState().spec)) as Spec
    store.getState().notifyControlledSpec(cloned)
    expect(store.getState().past).toHaveLength(3)

    // undo 三次逐步退回，redo 正常
    store.getState().undo()
    expect(store.getState().spec?.name).toBe('v2')
    store.getState().undo()
    expect(store.getState().spec?.name).toBe('v1')
    store.getState().undo()
    expect(store.getState().spec?.name).toBe('演示')
    store.getState().redo()
    expect(store.getState().spec?.name).toBe('v1')
    // undo 也是编辑：吐出回调跟给宿主，回传不叠加历史
    expect(seen.length).toBeGreaterThanOrEqual(6)
  })
})

describe('外部整份替换（判据 3：Object.assign 删键残留回归）', () => {
  it('setSpecExternal 传入删掉顶层键的 JSON：键真的消失、撤销栈重置、不触发 onSpecChange', () => {
    let emitted = 0
    const store = createEditorStore({
      adapter: adapterStub,
      capabilities: fullCapabilities(),
      defaultSpec: baseSpec(),
      onSpecChange: () => {
        emitted += 1
      },
    })

    // 先制造历史与删键动作
    store.getState().mutate((draft) => {
      draft.name = '改过'
    })
    expect(store.getState().past).toHaveLength(1)

    const removed = JSON.parse(JSON.stringify(store.getState().spec)) as Spec
    delete (removed as Record<string, unknown>).input

    // 旧实现（Object.assign 合并）会让 input 残留；整份替换必须真删
    emitted = 0
    store.getState().setSpecExternal(removed)
    expect(store.getState().spec).not.toHaveProperty('input')
    expect(store.getState().past).toHaveLength(0)
    expect(store.getState().future).toHaveLength(0)
    expect(store.getState().dirty).toBe(false)
    // 外部替换不回调（防回声死循环）
    expect(emitted).toBe(0)
  })
})

describe('JSON 应用（判据 4）', () => {
  it('半截非法 JSON 不进 store 不 emit；合法后一次应用 = 一条撤销记录', () => {
    const seen: string[] = []
    const store = createEditorStore({
      adapter: adapterStub,
      capabilities: fullCapabilities(),
      defaultSpec: baseSpec(),
      onSpecChange: (next) => seen.push(next.name),
    })

    expect(store.getState().applySpecJson('{"code": "demo", "nam')).toBe(false)
    expect(store.getState().spec?.name).toBe('演示')
    expect(seen).toHaveLength(0)
    expect(store.getState().past).toHaveLength(0)

    expect(store.getState().applySpecJson('{"code":"demo","name":"JSON 改","nodes":[{"code":"start","name":"发起","kind":"start"}],"flows":[],"layout":{}}')).toBe(true)
    expect(store.getState().spec?.name).toBe('JSON 改')
    expect(store.getState().past).toHaveLength(1) // 一次应用一条撤销
    expect(seen).toEqual(['JSON 改'])

    store.getState().undo()
    expect(store.getState().spec?.name).toBe('演示')
  })

  it('readonly（无 editRawJson 能力）下 JSON 应用被拒', () => {
    const store = createEditorStore({
      adapter: adapterStub,
      capabilities: readonlyCapabilities(),
      defaultSpec: baseSpec(),
    })
    const json = JSON.stringify(baseSpec())
    expect(store.getState().applySpecJson(json)).toBe(false)
    // mutate 咽喉同样拦截
    store.getState().mutate((draft) => {
      draft.name = '不该生效'
    })
    expect(store.getState().spec?.name).toBe('演示')
    expect(store.getState().past).toHaveLength(0)
  })
})
