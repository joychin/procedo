import { Button, message } from 'antd';
import { i18n } from '@/app/i18n';
import { useDesigner } from './model/designerStore';

/**
 * 删除选中的控件，并给一条可撤销的提示。
 * 画布工具栏、批量工具条、Delete 快捷键共用这一个入口；Ctrl+X 剪切不走这里（还有粘贴在后面，不用提醒）。
 */
export function removeSelectedWithToast(): void {
  const store = useDesigner.getState();
  const count = store.selection.length;
  if (count === 0) return;
  store.removeSelected();
  // 连删几个时替换同一条提示，而不是叠一摞
  const key = 'fd-removed';
  message.open({
    key,
    type: 'success',
    duration: 5,
    content: (
      <span>
        {i18n.t('shell.designer.deletedToast', { count })}
        <Button
          type="link"
          size="small"
          style={{ padding: 0, marginLeft: 8 }}
          onClick={() => {
            message.destroy(key);
            useDesigner.getState().undo();
          }}
        >
          {i18n.t('shell.designer.undoAction')}
        </Button>
      </span>
    ),
  });
}
