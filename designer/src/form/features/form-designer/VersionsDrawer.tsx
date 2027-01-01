/** 表单版本历史：发布快照的列表、只读预览与「恢复为草稿」。
 *
 * 发布（publishSheet）每次把草稿内容 + 编译出的 DSL 追加进 history；本抽屉读它。
 * 恢复只改草稿（重算运行时产物），历史行原样保留——回退也可再撤销（Ctrl+Z 走设计器撤销栈）。
 * 预览与「查看 DSL」一样走 roundTripDoc（草稿 → DSL → 文档），看的就是发布物。
 */

import { useMemo, useState } from 'react';
import { App as AntdApp, Button, Drawer, Empty, Popconfirm, Space, Tag, Typography } from 'antd';
import { useShallow } from 'zustand/react/shallow';
import { useWorkspace } from '@/data/workspaceStore';
import { roundTripDoc } from './dsl/published';
import { RuntimeForm } from './canvas/runtime/RuntimeForm';
import { useDesigner } from './model/designerStore';
import type { SheetContent } from '@/spec/types';

interface VersionRow {
  version: number;
  publishedAt: number;
  remarks?: string;
  content: SheetContent;
  dsl?: string;
}

export function VersionsDrawer({
  open,
  onClose,
  sheetCode,
}: {
  open: boolean;
  onClose: () => void;
  sheetCode: string;
}) {
  const { message } = AntdApp.useApp();
  const history = useWorkspace(
    useShallow((s) => (s.records.find((r) => r.code === sheetCode)?.sheet.history ?? []) as VersionRow[]),
  );
  const restore = useWorkspace((s) => s.restoreSheetVersion);
  const [previewVersion, setPreviewVersion] = useState<number | null>(null);

  const previewVersionRow = previewVersion == null ? null : history.find((v) => v.version === previewVersion) ?? null;

  const onRestore = async (version: VersionRow) => {
    try {
      await restore(sheetCode, version.version);
      // 设计器载入恢复后的草稿（页面层不会因工作区变化自动重装，这里显式换文档）
      useDesigner.getState().load(sheetCode, JSON.parse(JSON.stringify(version.content)) as SheetContent);
      message.success(`已把 v${version.version} 恢复为草稿（未发布）`);
      onClose();
    } catch (err) {
      message.error(`恢复失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <Drawer open={open} onClose={onClose} width={620} title={`版本历史（${history.length}）`}>
      {history.length === 0 ? (
        <Empty description="还没有发布记录——发布一次就会留下版本快照" />
      ) : (
        <div className="fd-versions">
          {[...history].reverse().map((item) => (
            <div key={item.version} className="fd-versions__row">
              <div className="fd-versions__line">
                <Space size={8} wrap>
                  <Tag color="blue">v{item.version}</Tag>
                  <Typography.Text type="secondary">
                    {new Date(item.publishedAt).toLocaleString()}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {Object.keys(item.content.controls ?? {}).length} 个控件
                  </Typography.Text>
                  {item.remarks ? <Typography.Text>{item.remarks}</Typography.Text> : null}
                </Space>
                <Space size={8}>
                  <Button
                    size="small"
                    onClick={() => setPreviewVersion(previewVersion === item.version ? null : item.version)}
                  >
                    {previewVersion === item.version ? '收起预览' : '预览'}
                  </Button>
                  <Popconfirm
                    title={`把 v${item.version} 恢复为草稿？`}
                    description="当前草稿会被覆盖；历史版本记录不受影响。"
                    okText="恢复"
                    cancelText="取消"
                    onConfirm={() => void onRestore(item)}
                  >
                    <Button size="small" danger>
                      恢复为草稿
                    </Button>
                  </Popconfirm>
                </Space>
              </div>
              {previewVersion === item.version && previewVersionRow && (
                <VersionPreview content={previewVersionRow.content} />
              )}
            </div>
          ))}
        </div>
      )}
    </Drawer>
  );
}

function VersionPreview({ content }: { content: SheetContent }) {
  const { doc, diagnostics } = useMemo(() => roundTripDoc(content), [content]);
  const schemaCode = content.attributes?.schemaCode ?? '';
  // 字段级规则（模型字段）：预览同样合并生效
  const fields = useWorkspace(
    useShallow((s) => s.workspace.dataItems.filter((item) => item.schemaCode === schemaCode)),
  );
  const warnings = diagnostics.filter((item) => item.level !== 'error');
  return (
    <div className="fd-versions__preview">
      {warnings.length > 0 && (
        <Typography.Text type="secondary">
          {warnings.map((item) => item.message).join('；')}
        </Typography.Text>
      )}
      <RuntimeForm doc={doc} view="web" fields={fields} />
    </div>
  );
}