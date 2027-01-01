/** 「同步字段 → 流程变量」按钮：表单里新增、绑定流程的 variables 里还没有的字段，
 *  经确认后写回流程定义（文件模式写回 JSON，托管模式写草稿）。
 *
 * 单独成组件（不挂在页面层订阅 doc）：每次编辑只重渲染这个按钮，不带着整页重渲染。
 */

import { useMemo, useState } from 'react';
import { App as AntdApp, Button } from 'antd';
import { useShallow } from 'zustand/react/shallow';
import { useDesigner } from './model/designerStore';
import { useWorkspace } from '@/data/workspaceStore';
import { appendFlowVariables } from '@/data/api';
import { compileForm } from './runtime/compileForm';
import { missingFlowVariables } from './runtime/flowSync';

export function SyncFlowButton({ flowCode }: { flowCode: string }) {
  const { message, modal } = AntdApp.useApp();
  const attributes = useDesigner((s) => s.doc.attributes);
  const controls = useDesigner((s) => s.doc.controls);
  const layout = useDesigner((s) => s.doc.layout);
  const flowItems = useWorkspace(useShallow((s) => s.flowDataItems(flowCode)));
  const refreshFlowVars = useWorkspace((s) => s.refreshFlowVars);
  const [busy, setBusy] = useState(false);

  const { additions, skipped } = useMemo(() => {
    if (!flowCode) return { additions: [], skipped: [] };
    return missingFlowVariables(compileForm({ attributes, controls, layout }), flowItems);
  }, [flowCode, attributes, controls, layout, flowItems]);

  if (!flowCode || additions.length === 0) return null;

  const onSync = () => {
    modal.confirm({
      title: `同步 ${additions.length} 个字段到流程变量`,
      content: (
        <div>
          <p>以下表单字段还不是流程「{flowCode}」的变量，同步后可在连线条件与取人公式里引用：</p>
          <ul>
            {additions.map((item) => (
              <li key={item.name}>
                <code>{item.name}</code>（{item.label}，{item.type}）
              </li>
            ))}
          </ul>
          {skipped.length > 0 && (
            <p>以下字段名不是合法变量名（字母/下划线开头，仅字母数字下划线），已跳过：{skipped.join('、')}</p>
          )}
        </div>
      ),
      okText: '同步',
      cancelText: '取消',
      onOk: async () => {
        setBusy(true);
        try {
          const { added } = await appendFlowVariables(flowCode, additions);
          await refreshFlowVars(flowCode);
          message.success(added.length ? `已向流程 ${flowCode} 追加 ${added.length} 个变量` : '流程变量已是最新');
        } catch (err) {
          message.error(`同步失败：${err instanceof Error ? err.message : String(err)}`);
        } finally {
          setBusy(false);
        }
      },
    });
  };

  return (
    <Button
      size="small"
      loading={busy}
      onClick={onSync}
      title="把表单里新增、流程变量里还没有的字段写回流程定义"
    >
      同步 {additions.length} 字段 → 流程变量
    </Button>
  );
}