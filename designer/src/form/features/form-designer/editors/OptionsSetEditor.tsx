import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Button, Input, Radio, Space, Table, Tooltip } from 'antd';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { normalizeOptionsSet, type OptionItem } from '@/ui/property/optionsSet';

/**
 * 选项编辑器：单选 / 复选 / 下拉的自定义选项。
 * 写回时同时维护 optionsSet（新结构）和 options（原版运行时读取的镜像）。
 */
export const OptionsSetEditor: ModalEditorComponent = ({ values, commit }) => {
  const set = normalizeOptionsSet(values.optionsSet ?? values.options);
  const items = withCodes(set.custom);

  const write = (custom: OptionItem[]) => {
    const optionsSet = { ...set, optionsType: 'custom' as const, custom };
    commit({ optionsSet, options: custom });
  };

  const update = (index: number, patch: Partial<OptionItem>) => {
    write(items.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  const add = () => {
    const n = items.length + 1;
    const value = `选项${n}`;
    write([...items, { code: `option${nextCodeIndex(items)}`, value, name_i18n: { zh: value } }]);
  };

  const remove = (index: number) => write(items.filter((_, i) => i !== index));

  return (
    <div>
      <div style={{ marginBottom: 8 }}>
        <Radio.Group
          size="small"
          value={set.optionsType}
          optionType="button"
          options={[
            { value: 'custom', label: '自定义' },
            { value: 'dictionary', label: '数据字典', disabled: true },
            { value: 'businessModel', label: '业务模型', disabled: true },
          ]}
        />
        <Tooltip title="数据字典和业务模型选项需要后端数据，本地版只支持自定义选项">
          <span style={{ marginLeft: 8, color: 'rgba(0,0,0,0.45)' }}>本地版只支持自定义选项</span>
        </Tooltip>
      </div>
      <Table<OptionItem>
        rowKey={(item) => String(item.code)}
        size="small"
        pagination={false}
        dataSource={items}
        columns={[
          { title: '序号', width: 56, render: (_, __, index) => index + 1 },
          {
            title: '选项值',
            render: (_, item, index) => (
              <Input size="small" value={item.value} maxLength={50} onChange={(e) => update(index, { value: e.target.value, name_i18n: { zh: e.target.value } })} />
            ),
          },
          {
            title: '',
            width: 48,
            align: 'right',
            render: (_, __, index) => (
              <Button type="text" size="small" danger icon={<DeleteOutlined />} onClick={() => remove(index)} />
            ),
          },
        ]}
      />
      <Space style={{ marginTop: 8 }}>
        <Button size="small" icon={<PlusOutlined />} onClick={add}>
          添加选项
        </Button>
      </Space>
    </div>
  );
};

/** 给没有 code（或 code 重复）的选项补上唯一的 code，表格拿它当 rowKey */
function withCodes(items: OptionItem[]): OptionItem[] {
  const used = new Set<string>();
  return items.map((item, index) => {
    const code = typeof item.code === 'string' && item.code && !used.has(item.code) ? item.code : '';
    if (code) {
      used.add(code);
      return item;
    }
    let n = index + 1;
    while (used.has(`option${n}`)) n++;
    used.add(`option${n}`);
    return { ...item, code: `option${n}` };
  });
}

/** 新选项的 code：取 option1、option2… 里第一个没被占用的 */
function nextCodeIndex(items: OptionItem[]): number {
  const used = new Set(items.map((item) => item.code));
  for (let i = 1; ; i++) {
    if (!used.has(`option${i}`)) return i;
  }
}
