/** 表单模式：表单列表（FormHome）与表单设计器的挂载点。
 *
 * 从流程设计器「设计表单」跳进来时带 sheetCode 直接进编辑器；
 * 返回按钮回表单列表，再点「流程设计」回画布（两个模式都保持挂载，状态不丢）。
 */

import { useEffect, useState } from 'react'
import { App as AntdApp, Button, Empty, Form, Input, Modal, Select, Space, Table, Tag, Typography } from 'antd'
import { PlusOutlined } from '@ant-design/icons'
import { I18nextProvider } from 'react-i18next'
import { i18n } from './form/app/i18n'
import { useShell } from './shellStore'
import { schemaCodeOf, useWorkspace } from './form/data/workspaceStore'
import { api } from './api'
import type { DefinitionSummary } from './types'
import { FormDesignerPage } from './form/features/form-designer/FormDesignerPage'
import './form/assets/iconfont.css'

export function FormMode() {
  const sheetCode = useShell((s) => s.sheetCode)
  const openForm = useShell((s) => s.openForm)
  const status = useWorkspace((s) => s.status)
  const load = useWorkspace((s) => s.load)

  // 表单模式首秀时装载一次（失败在 FormHome 里呈现，可重试）
  useEffect(() => {
    if (status === 'loading') void load()
  }, [status, load])

  if (sheetCode) {
    return (
      <FormHomeGate sheetCode={sheetCode} onExit={() => openForm(null)} />
    )
  }
  return <FormHome />
}

/** 表单记录就绪后才挂设计器（页内自己处理 missing） */
function FormHomeGate({ sheetCode, onExit }: { sheetCode: string; onExit: () => void }) {
  const status = useWorkspace((s) => s.status)
  if (status === 'loading') return <div className="form-home"><Typography.Text type="secondary">加载中…</Typography.Text></div>
  if (status === 'error') return <FormError />
  return (
    <I18nextProvider i18n={i18n}>
      <FormDesignerPage sheetCode={sheetCode} onExit={onExit} />
    </I18nextProvider>
  )
}

function FormError() {
  const error = useWorkspace((s) => s.error)
  const load = useWorkspace((s) => s.load)
  return (
    <div className="form-home">
      <Empty description={`表单加载失败：${error ?? ''}`}>
        <Button onClick={() => void load()}>重试</Button>
      </Empty>
    </div>
  )
}

/** 表单列表：服务端 /api/forms 的投影；新建可顺手绑定流程（数据项面板合并其变量） */
function FormHome() {
  const { message, modal } = AntdApp.useApp()
  const openForm = useShell((s) => s.openForm)
  const status = useWorkspace((s) => s.status)
  const error = useWorkspace((s) => s.error)
  const records = useWorkspace((s) => s.records)
  const load = useWorkspace((s) => s.load)
  const removeForm = useWorkspace((s) => s.removeForm)
  const createForm = useWorkspace((s) => s.createForm)
  const [creating, setCreating] = useState(false)

  if (status === 'error') return <FormError />

  return (
    <div className="form-home">
      <div className="form-home__head">
        <Typography.Title level={4} style={{ margin: 0 }}>表单</Typography.Title>
        <Space>
          <Button onClick={() => void load()}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>新建表单</Button>
        </Space>
      </div>
      <Table
        rowKey="code"
        size="small"
        pagination={false}
        loading={status === 'loading'}
        locale={{ emptyText: <Empty description="还没有表单——点「新建表单」开始" /> }}
        dataSource={records}
        columns={[
          {
            title: '名称',
            render: (_, r) => (
              <a onClick={() => openForm(r.code)}>{r.name || r.code}</a>
            ),
          },
          { title: '编码', width: 240, render: (_, r) => <Typography.Text code>{r.code}</Typography.Text> },
          {
            title: '绑定流程',
            width: 220,
            render: (_, r) =>
              r.flow_code ? <Tag color="blue">{r.flow_code}</Tag> : <Typography.Text type="secondary">独立表单</Typography.Text>,
          },
          { title: '数据项', width: 90, render: (_, r) => r.data_items.length },
          { title: '更新时间', width: 180, render: (_, r) => r.updated_at?.replace('T', ' ').slice(0, 19) || '—' },
          {
            title: '',
            width: 90,
            align: 'right',
            render: (_, r) => (
              <Button
                type="text"
                danger
                size="small"
                onClick={() => {
                  modal.confirm({
                    title: `删除表单「${r.name || r.code}」`,
                    content: '删除后不可恢复；绑定它的流程节点会失去表单。',
                    okButtonProps: { danger: true },
                    onOk: () => {
                      void removeForm(r.code)
                      message.success('已删除')
                    },
                  })
                }}
              >
                删除
              </Button>
            ),
          },
        ]}
      />
      {creating && <CreateFormModal onClose={() => setCreating(false)} onCreate={createForm} onDone={(code) => { setCreating(false); openForm(code) }} />}
    </div>
  )
}

/** 流程清单按运行形态取：文件模式走 /api/files（目录即事实源），托管模式走 /api/definitions */
async function listFlowSummaries(): Promise<DefinitionSummary[]> {
  const runtime = await api.runtime()
  if (runtime.source === 'files') {
    const { files } = await api.listFiles()
    return files
      .filter((f) => f.valid && f.code)
      .map((f) => ({
        code: f.code as string,
        name: f.name || (f.code as string),
        draft_version: null,
        published_version: null,
        updated_at: f.updated_at ?? null,
      }))
  }
  return api.listDefinitions()
}

function CreateFormModal({
  onClose,
  onCreate,
  onDone,
}: {
  onClose: () => void
  onCreate: ReturnType<typeof useWorkspace.getState>['createForm']
  onDone: (code: string) => void
}) {
  const [form] = Form.useForm<{ name: string; flowCode?: string }>()
  const [flows, setFlows] = useState<DefinitionSummary[]>([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void listFlowSummaries()
      .then(setFlows)
      .catch(() => setFlows([]))
  }, [])

  const submit = async () => {
    const { name, flowCode } = await form.validateFields()
    setBusy(true)
    try {
      const sheet = await onCreate({ name: name.trim(), flowCode: flowCode || null })
      onDone(sheet.code)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      title="新建表单"
      okText="创建并打开"
      cancelText="取消"
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" initialValues={{ flowCode: undefined }}>
        <Form.Item name="name" label="表单名称" rules={[{ required: true, message: '给表单起个名字' }]}>
          <Input placeholder="如：报销申请单" maxLength={50} />
        </Form.Item>
        <Form.Item name="flowCode" label="绑定流程（可选）">
          <Select
            allowClear
            placeholder="绑定后，数据项面板会列出该流程的变量，拖入即成表单字段"
            options={flows.map((f) => ({ value: f.code, label: f.name || f.code }))}
          />
        </Form.Item>
      </Form>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        绑定流程的表单在流程设计器里可被节点引用；独立表单随时可以之后再绑。
      </Typography.Text>
    </Modal>
  )
}

/** 给流程设计器用的联动入口：跳到表单模式并打开（或新建）绑定表单 */
export function useFormLauncher() {
  const openForm = useShell((s) => s.openForm)
  return {
    open: (sheetCode: string) => openForm(sheetCode),
    /** schemaCode 口径见 workspaceStore：绑定流程 → 流程 code；独立表单 → 表单 code */
    schemaCodeOf,
  }
}
