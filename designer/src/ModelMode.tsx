/** 模型设计模式：业务模型（业务对象）+ 字段定义。
 *
 * 模型是表单与流程的共同底座（面向对象 / 模型驱动，对齐飞书 aPaaS 的数据表与
 * 业务模型）：字段在模型上定义一次——表单绑定模型后从模型字段拖控件，流程挂在模型上
 * 引用字段。列表可新建/删除模型；详情页管字段（新建/编辑属性/删除）并列出挂在模型下
 * 的表单与流程。
 */

import { useEffect, useMemo, useState } from 'react';
import {
  App as AntdApp,
  Button,
  Checkbox,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import { ArrowLeftOutlined, DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons';
import { I18nextProvider } from 'react-i18next';
import { i18n } from './form/app/i18n';
import { useShell } from './shellStore';
import { schemaCodeOf, useWorkspace } from './form/data/workspaceStore';
import type { ModelRecord } from './form/data/api';
import type { DataItem } from './form/spec/types';
import { dataItemTypes, getDataItemTypeMeta } from './form/spec';
import { DataItemPropertiesModal } from './form/dataItems/DataItemPropertiesModal';
import { api } from './api';
import { FORM_DESIGN_ENABLED } from './config';
import { useEditorInstance } from './core/EditorProvider';

const FIELD_CODE_PATTERN = /^[A-Za-z_][A-Za-z0-9_]*$/;
/** 系统字段专用类型（单据号/创建人/时间戳……），用户新建字段不提供 */
const SYSTEM_ONLY_TYPES = new Set([100, 101, 102, 103, 104, 105, 106, 107, 108, 109]);

export function ModelMode() {
  const status = useWorkspace((s) => s.status);
  const load = useWorkspace((s) => s.load);
  const modelCode = useShell((s) => s.modelCode);
  const openModel = useShell((s) => s.openModel);

  useEffect(() => {
    if (status === 'loading') void load();
  }, [status, load]);

  if (status === 'loading') {
    return (
      <div className="form-home">
        <Typography.Text type="secondary">加载中…</Typography.Text>
      </div>
    );
  }
  if (status === 'error') {
    const error = useWorkspace.getState().error;
    return (
      <div className="form-home">
        <Empty description={`模型加载失败：${error ?? ''}`}>
          <Button onClick={() => void load()}>重试</Button>
        </Empty>
      </div>
    );
  }
  return (
    <I18nextProvider i18n={i18n}>
      {modelCode ? (
        <ModelDetail code={modelCode} onBack={() => openModel(null)} />
      ) : (
        <ModelHome onOpen={openModel} />
      )}
    </I18nextProvider>
  );
}

/** 模型列表：名称 / 编码 / 字段数 / 关联表单数 / 关联流程数 */
function ModelHome({ onOpen }: { onOpen: (code: string) => void }) {
  const { message, modal } = AntdApp.useApp();
  const models = useWorkspace((s) => s.models);
  const records = useWorkspace((s) => s.records);
  const createModel = useWorkspace((s) => s.createModel);
  const deleteModel = useWorkspace((s) => s.deleteModel);
  const load = useWorkspace((s) => s.load);
  const [creating, setCreating] = useState(false);

  const formCount = useMemo(() => {
    const map = new Map<string, number>();
    for (const record of records) {
      const key = schemaCodeOf(record);
      map.set(key, (map.get(key) ?? 0) + 1);
    }
    return map;
  }, [records]);

  return (
    <div className="form-home">
      <div className="form-home__head">
        <div>
          <Typography.Title level={4} style={{ margin: 0 }}>
            模型
          </Typography.Title>
          <Typography.Text type="secondary">
            {FORM_DESIGN_ENABLED
              ? '模型（业务对象）是字段定义的唯一来源：表单用模型字段搭界面，流程的字段也来自模型（模型驱动）。'
              : '模型（业务对象）是字段定义的唯一来源：流程的字段来自模型（模型驱动）。'}
          </Typography.Text>
        </div>
        <Space>
          <Button onClick={() => void load()}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>
            新建模型
          </Button>
        </Space>
      </div>
      <Table
        rowKey="code"
        size="small"
        pagination={false}
        locale={{
          emptyText: (
            <Empty
              description={
                FORM_DESIGN_ENABLED
                  ? '还没有模型——先建一个业务对象（比如「费用报销单」），表单和流程都从它的字段长出来'
                  : '还没有模型——先建一个业务对象（比如「费用报销单」），流程的字段从它的字段长出来'
              }
            />
          ),
        }}
        dataSource={models}
        columns={[
          { title: '名称', render: (_, m) => <a onClick={() => onOpen(m.code)}>{m.name || m.code}</a> },
          { title: '编码', width: 200, render: (_, m) => <Typography.Text code>{m.code}</Typography.Text> },
          { title: '字段', width: 80, render: (_, m) => m.fields.length },
          ...(FORM_DESIGN_ENABLED ? [{ title: '表单', width: 80, render: (_: unknown, m: ModelRecord) => formCount.get(m.code) ?? 0 }] : []),
          { title: '流程', width: 80, render: (_, m) => m.flows.length },
          {
            title: '更新时间',
            width: 170,
            render: (_, m) => m.updated_at?.replace('T', ' ').slice(0, 19) || '—',
          },
          {
            title: '',
            width: 70,
            align: 'right',
            render: (_, m) => (
              <Button
                type="text"
                danger
                size="small"
                icon={<DeleteOutlined />}
                title="删除模型"
                onClick={() => {
                  const forms = formCount.get(m.code) ?? 0;
                  modal.confirm({
                    title: `删除模型「${m.name || m.code}」`,
                    content:
                      FORM_DESIGN_ENABLED && forms > 0
                        ? `有 ${forms} 张表单绑定在这个模型上——删除后这些表单的字段来源会失效。确定删除？`
                        : '删除后不可恢复；字段定义一并删除。',
                    okButtonProps: { danger: true },
                    onOk: async () => {
                      await deleteModel(m.code);
                      message.success('已删除');
                    },
                  });
                }}
              />
            ),
          },
        ]}
      />
      {creating && (
        <ModelFormModal
          onClose={() => setCreating(false)}
          onSubmit={async (values) => {
            const record = await createModel(values);
            setCreating(false);
            onOpen(record.code);
          }}
        />
      )}
    </div>
  );
}

/** 新建 / 编辑模型（名称 + 编码 + 说明） */
function ModelFormModal({
  initial,
  onClose,
  onSubmit,
}: {
  initial?: { name?: string; description?: string };
  onClose: () => void;
  onSubmit: (values: { name: string; code?: string; description?: string }) => Promise<void>;
}) {
  const [form] = Form.useForm<{ name: string; code?: string; description?: string }>();
  const [busy, setBusy] = useState(false);
  const editing = initial !== undefined;

  const submit = async () => {
    const values = await form.validateFields();
    setBusy(true);
    try {
      await onSubmit(values);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      title={editing ? '编辑模型' : '新建模型'}
      okText={editing ? '保存' : '创建并进入'}
      cancelText="取消"
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" initialValues={initial ?? {}}>
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: '给业务对象起个名字' }]}>
          <Input placeholder="如：费用报销单" maxLength={50} autoFocus />
        </Form.Item>
        {!editing && (
          <Form.Item
            name="code"
            label="编码（可选）"
            extra="字母开头的小写标识符，留空自动生成"
            rules={[{ pattern: /^[a-z][a-z0-9_]*$/, message: '小写字母开头，只含小写字母、数字、下划线' }]}
          >
            <Input placeholder="如：expense" maxLength={40} />
          </Form.Item>
        )}
        <Form.Item name="description" label="说明（可选）">
          <Input.TextArea rows={2} maxLength={200} placeholder="这个业务对象承载什么数据" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** 模型详情：字段表 + 关联表单 + 关联流程 */
function ModelDetail({ code, onBack }: { code: string; onBack: () => void }) {
  const flowEditor = useEditorInstance();
  const { message } = AntdApp.useApp();
  const model = useWorkspace((s) => s.models.find((m) => m.code === code) ?? null);
  const records = useWorkspace((s) => s.records);
  const removeDataItem = useWorkspace((s) => s.removeDataItem);
  const upsertDataItems = useWorkspace((s) => s.upsertDataItems);
  const createForm = useWorkspace((s) => s.createForm);
  const updateModel = useWorkspace((s) => s.updateModel);
  const linkFlowModel = useWorkspace((s) => s.linkFlowModel);
  const openForm = useShell((s) => s.openForm);
  const setMode = useShell((s) => s.setMode);
  const [creatingField, setCreatingField] = useState(false);
  const [creatingFlow, setCreatingFlow] = useState(false);
  const [editingItem, setEditingItem] = useState<DataItem | null>(null);
  const [editingModel, setEditingModel] = useState(false);
  const [flowNames, setFlowNames] = useState<Record<string, string>>({});

  useEffect(() => {
    // 关联流程显示名字（文件/托管两形态）
    void (async () => {
      try {
        const runtime = await api.runtime();
        if (runtime.source === 'files') {
          const { files } = await api.listFiles();
          setFlowNames(
            Object.fromEntries(files.filter((f) => f.code).map((f) => [f.code as string, f.name || (f.code as string)])),
          );
        } else {
          const list = await api.listDefinitions();
          setFlowNames(Object.fromEntries(list.map((d) => [d.code, d.name || d.code])));
        }
      } catch {
        /* 名称取不到就显示 code */
      }
    })();
  }, []);

  if (!model) {
    return (
      <div className="form-home">
        <Empty description="模型不存在（可能已被删除）">
          <Button onClick={onBack}>返回模型列表</Button>
        </Empty>
      </div>
    );
  }

  const boundForms = records.filter((r) => schemaCodeOf(r) === code);
  const fieldCount = model.fields.length;

  const openFlow = async (flowCode: string) => {
    setMode('flow');
    try {
      const runtime = await api.runtime();
      if (runtime.source === 'files') {
        const { files } = await api.listFiles();
        const hit = files.find((f) => f.valid && f.code === flowCode);
        if (hit) {
          await flowEditor.getState().openFile(hit.file);
          return;
        }
      }
      await flowEditor.getState().openDefinition(flowCode);
    } catch (err) {
      message.error(`打开流程失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <div className="form-home">
      <div className="form-home__head">
        <div>
          <Space size={8} align="center">
            <Button type="text" size="small" icon={<ArrowLeftOutlined />} onClick={onBack} />
            <Typography.Title level={4} style={{ margin: 0 }}>
              {model.name}
            </Typography.Title>
            <Typography.Text code>{model.code}</Typography.Text>
            <Button size="small" type="text" icon={<EditOutlined />} onClick={() => setEditingModel(true)}>
              编辑
            </Button>
          </Space>
          <div className="model-detail__desc">
            <Typography.Text type="secondary">{model.description || '暂无说明'}</Typography.Text>
            <Tag color="blue">{fieldCount} 个字段</Tag>
            {FORM_DESIGN_ENABLED && <Tag>{boundForms.length} 张表单</Tag>}
            <Tag>{model.flows.length} 个流程</Tag>
          </div>
        </div>
        <Space>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreatingField(true)}>
            新建字段
          </Button>
        </Space>
      </div>

      <div className="model-section">
        <div className="model-section__title">字段</div>
        <Table<DataItem>
          rowKey="code"
          size="small"
          pagination={false}
          dataSource={model.fields}
          locale={{ emptyText: '还没有字段——点「新建字段」定义业务对象的数据项' }}
          columns={[
            {
              title: '名称',
              render: (_, item) => (
                <Space size={6}>
                  <span>{item.name}</span>
                  {item.requiredFormula === 'true' && <span className="model-field__req">*</span>}
                  {item.isSystem && <Tag color="default">系统</Tag>}
                </Space>
              ),
            },
            { title: '编码', width: 190, render: (_, item) => <Typography.Text code>{item.code}</Typography.Text> },
            {
              title: '类型',
              width: 120,
              render: (_, item) => {
                const meta = getDataItemTypeMeta(item.propertyType);
                return (
                  <Tag color={meta?.color ?? undefined} style={{ margin: 0 }}>
                    {meta?.label ?? item.propertyType}
                  </Tag>
                );
              },
            },
            {
              title: '必填',
              width: 84,
              render: (_, item) =>
                item.isSystem ? (
                  '—'
                ) : (
                  <Tooltip title="静态必填：任何用这个字段的表单里都必填（条件必填在「属性 → 必填条件」里配）">
                    <Switch
                      size="small"
                      checked={item.requiredFormula === 'true'}
                      onChange={(checked) =>
                        void upsertDataItems(code, [{ ...item, requiredFormula: checked ? 'true' : undefined }])
                      }
                    />
                  </Tooltip>
                ),
            },
            {
              title: '默认值',
              width: 120,
              render: (_, item) => {
                const raw = item.defaultValue;
                if (raw === undefined || raw === null || raw === '') return '—';
                if (typeof raw === 'object') return JSON.stringify(raw);
                return String(raw);
              },
            },
            {
              title: '',
              width: 130,
              align: 'right',
              render: (_, item) => (
                <Space size={0}>
                  <Button type="link" size="small" onClick={() => setEditingItem(item)}>
                    属性
                  </Button>
                  {!item.isSystem && (
                    <Popconfirm
                      title={`删除字段「${item.name}」？`}
                      description="引用它的控件会保留，但运行时表单不再产出该字段。"
                      okText="删除"
                      cancelText="取消"
                      okButtonProps={{ danger: true }}
                      onConfirm={async () => {
                        await removeDataItem(code, item.code);
                        message.success('已删除字段');
                      }}
                    >
                      <Button type="text" danger size="small" icon={<DeleteOutlined />} title="删除字段" />
                    </Popconfirm>
                  )}
                </Space>
              ),
            },
          ]}
        />
      </div>

      {FORM_DESIGN_ENABLED && (
        <div className="model-section">
          <div className="model-section__title">
            关联表单 <Typography.Text type="secondary">（属于这个模型的表单，字段取自上方字段定义）</Typography.Text>
          </div>
          {boundForms.length === 0 ? (
            <Typography.Text type="secondary">还没有绑定该模型的表单。</Typography.Text>
          ) : (
            <div className="model-links">
              {boundForms.map((record) => (
                <div key={record.code} className="model-link-row">
                  <Space size={8}>
                    <span>{record.name || record.code}</span>
                    <Typography.Text code>{record.code}</Typography.Text>
                  </Space>
                  <Button size="small" onClick={() => openForm(record.code)}>
                    设计表单
                  </Button>
                </div>
              ))}
            </div>
          )}
          <Button
            size="small"
            icon={<PlusOutlined />}
            style={{ marginTop: 8 }}
            onClick={async () => {
              const sheet = await createForm({ name: `${model.name}表单`, modelCode: code });
              openForm(sheet.code);
            }}
          >
            新建表单（属于此模型）
          </Button>
        </div>
      )}

      <div className="model-section">
        <div className="model-section__title">
          流程 <Typography.Text type="secondary">（属于这个模型的流程；流程字段来自上方模型字段）</Typography.Text>
        </div>
        {model.flows.length === 0 ? (
          <Typography.Text type="secondary">还没有属于这个模型的流程。</Typography.Text>
        ) : (
          <div className="model-links">
            {model.flows.map((flowCode) => (
              <div key={flowCode} className="model-link-row">
                <Space size={8}>
                  <span>{flowNames[flowCode] ?? flowCode}</span>
                  <Typography.Text code>{flowCode}</Typography.Text>
                </Space>
                <Space size={6}>
                  <Button size="small" type="link" onClick={() => void openFlow(flowCode)}>
                    去流程设计
                  </Button>
                  <Popconfirm
                    title={`把流程「${flowCode}」从模型解绑？`}
                    okText="解绑"
                    cancelText="取消"
                    onConfirm={async () => {
                      await linkFlowModel(flowCode, null);
                      message.success('已解绑');
                    }}
                  >
                    <Button size="small" type="text" danger>
                      解绑
                    </Button>
                  </Popconfirm>
                </Space>
              </div>
            ))}
          </div>
        )}
        <Button
          size="small"
          icon={<PlusOutlined />}
          style={{ marginTop: 8 }}
          onClick={() => setCreatingFlow(true)}
        >
          新建流程（属于此模型）
        </Button>
      </div>

      {creatingFlow && <CreateFlowModal model={model} onClose={() => setCreatingFlow(false)} />}
      {creatingField && (
        <CreateFieldModal
          modelCode={code}
          existingCodes={model.fields.map((f) => f.code)}
          onClose={() => setCreatingField(false)}
        />
      )}
      {editingItem && <DataItemPropertiesModal item={editingItem} onClose={() => setEditingItem(null)} />}
      {editingModel && (
        <ModelFormModal
          initial={{ name: model.name, description: model.description ?? '' }}
          onClose={() => setEditingModel(false)}
          onSubmit={async (values) => {
            await updateModel(code, { name: values.name, description: values.description });
            setEditingModel(false);
          }}
        />
      )}
    </div>
  );
}

/** 新建字段：名称 / 编码 / 类型 / 必填（默认值、显示/只读/校验条件在「属性」里配） */
function CreateFieldModal({
  modelCode,
  existingCodes,
  onClose,
}: {
  modelCode: string;
  existingCodes: string[];
  onClose: () => void;
}) {
  const { message } = AntdApp.useApp();
  const upsertDataItems = useWorkspace((s) => s.upsertDataItems);
  const [form] = Form.useForm<{ name: string; code: string; propertyType: number; required?: boolean }>();
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const values = await form.validateFields();
    setBusy(true);
    try {
      await upsertDataItems(modelCode, [
        {
          code: values.code,
          name: values.name,
          propertyType: values.propertyType as DataItem['propertyType'],
          isSystem: false,
          ...(values.required ? { requiredFormula: 'true' } : {}),
        },
      ]);
      message.success('已新建字段');
      onClose();
    } finally {
      setBusy(false);
    }
  };

  const typeOptions = dataItemTypes
    .filter((meta) => !SYSTEM_ONLY_TYPES.has(meta.value))
    .map((meta) => ({ value: meta.value, label: meta.label }));

  return (
    <Modal
      open
      title="新建字段"
      okText="创建"
      cancelText="取消"
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" preserve={false} initialValues={{ propertyType: 0, required: false }}>
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: '给字段起个名字' }]}>
          <Input maxLength={50} placeholder="如：报销金额" autoFocus />
        </Form.Item>
        <Form.Item
          name="code"
          label="编码"
          extra="字母/下划线开头，只含字母、数字、下划线；流程变量与条件公式按它引用"
          rules={[
            { required: true, message: '给字段一个编码' },
            { pattern: FIELD_CODE_PATTERN, message: '合法标识符：字母/下划线开头，只含字母、数字、下划线' },
            {
              validator: (_, value: string) =>
                value && existingCodes.includes(value)
                  ? Promise.reject(new Error('编码已存在（模型内唯一）'))
                  : Promise.resolve(),
            },
          ]}
        >
          <Input maxLength={40} placeholder="如：amount" />
        </Form.Item>
        <Form.Item name="propertyType" label="类型" rules={[{ required: true }]}>
          <Select options={typeOptions} showSearch optionFilterProp="label" />
        </Form.Item>
        <Form.Item name="required" valuePropName="checked">
          <Checkbox>必填（任何用这个字段的表单里都必填）</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** 新建属于此模型的流程：最简流程定义落盘 + 挂到模型上；打开流程时自动把模型字段同步成流程字段。 */
function CreateFlowModal({ model, onClose }: { model: ModelRecord; onClose: () => void }) {
  const flowEditor = useEditorInstance();
  const { message } = AntdApp.useApp();
  const linkFlowModel = useWorkspace((s) => s.linkFlowModel);
  const setMode = useShell((s) => s.setMode);
  const [form] = Form.useForm<{ name: string; code?: string }>();
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const values = await form.validateFields();
    setBusy(true);
    try {
      const runtime = await api.runtime();
      const existing = new Set<string>();
      if (runtime.source === 'files') {
        const { files } = await api.listFiles();
        for (const file of files) if (file.code) existing.add(file.code);
      } else {
        for (const item of await api.listDefinitions()) existing.add(item.code);
      }
      const code = values.code?.trim() || `flow_${Date.now().toString(36)}`;
      if (existing.has(code)) {
        message.error(`流程编码已存在：${code}`);
        return;
      }
      // 先挂模型、再创建并打开（字段经流程设置里「从模型导入」显式进入流程变量）
      await linkFlowModel(code, model.code);
      setMode('flow');
      const name = values.name.trim();
      if (runtime.source === 'files') await flowEditor.getState().createFile(code, name);
      else await flowEditor.getState().createDefinition(code, name);
      onClose();
    } catch (err) {
      message.error(`新建流程失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      title="新建流程"
      okText="创建并进入流程设计"
      cancelText="取消"
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
      destroyOnHidden
    >
      <Form form={form} layout="vertical">
        <Form.Item
          name="name"
          label="流程名称"
          rules={[{ required: true, whitespace: true, message: '给流程起个名字' }]}
        >
          <Input placeholder={`如：${model.name}审批`} maxLength={50} autoFocus />
        </Form.Item>
        <Form.Item
          name="code"
          label="编码（可选）"
          extra="小写字母开头，只含小写字母、数字、下划线；留空自动生成"
          rules={[{ pattern: /^[a-z][a-z0-9_]*$/, message: '小写字母开头，只含小写字母、数字、下划线' }]}
        >
          <Input placeholder="如：expense_approval" maxLength={40} />
        </Form.Item>
      </Form>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        流程属于模型「{model.name}」：创建后流程字段自动取模型字段，连线条件、取人公式可直接点选。
      </Typography.Text>
    </Modal>
  );
}
