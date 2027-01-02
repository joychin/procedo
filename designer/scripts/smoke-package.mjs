/** 本地 npm 包入口冒烟（批 4a 复核 P0 防回归）：用宿主的 React 渲染包入口 <FlowEditor />。
 *
 * 若包入口错误地引用了 ./vendor/react.js（bundler 内嵌第二份 React），这里会立刻抛
 * Invalid hook call / null dispatcher，构建命令 build:lib 随之失败。
 * 用法：node scripts/smoke-package.mjs（在 build:lib 末尾自动执行）。
 */

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import React from 'react'
import { renderToString } from 'react-dom/server'

const here = dirname(fileURLToPath(import.meta.url))
const pkgDir = dirname(here)
const pkgJson = JSON.parse(readFileSync(join(pkgDir, 'package.json'), 'utf-8'))
const entryRel = pkgJson.exports['.'].import
const mod = await import(join(pkgDir, entryRel))

const expected = [
  'mountProcedoDesigner',
  'FlowEditor',
  'DefinitionManagerShell',
  'mountDefinitionManager',
  'AgentCollabPanel',
  'mountAgentCollabPanel',
  'createAgentSession',
  'submitAgentCandidate',
  'applyCanvasEdit',
  'evaluateCandidate',
  'adoptCandidate',
  'discardCandidate',
  'configureDesigner',
  'fullCapabilities',
  'readonlyCapabilities',
  'capabilitiesForMode',
  'hasEditCapability',
  'mergeCapabilities',
  'createMemoryDesignerAdapter',
  'diffSpecs',
]
assert.deepEqual(Object.keys(mod).sort(), [...expected].sort(), '包入口运行时导出面与 public-api 不一致')

const spec = {
  code: 'smoke_pkg',
  name: '包入口冒烟',
  nodes: [
    { code: 'start', kind: 'start', name: '开始' },
    { code: 'end', kind: 'end', name: '结束' },
  ],
  flows: [{ source: 'start', target: 'end' }],
}

const html = renderToString(React.createElement(mod.FlowEditor, { defaultSpec: spec }))
assert.ok(html.length > 100, `包入口 FlowEditor 渲染结果异常：${html.length}`)
const managerHtml = renderToString(React.createElement(mod.DefinitionManagerShell, {}))
assert.ok(managerHtml.length > 100, `包入口 DefinitionManagerShell 渲染结果异常：${managerHtml.length}`)
const agentHtml = renderToString(React.createElement(mod.AgentCollabPanel, { initialSpec: spec }))
assert.ok(agentHtml.length > 100, `包入口 AgentCollabPanel 渲染结果异常：${agentHtml.length}`)
console.log('smoke-package: 宿主 React 渲染包入口 FlowEditor / DefinitionManagerShell / AgentCollabPanel 通过（无双 React hooks 冲突）')
