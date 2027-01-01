import { useEffect } from 'react';
import { isTypingTarget } from '@/ui/keyboard';
import { useDesigner } from './model/designerStore';
import { removeSelectedWithToast } from './removeSelectedWithToast';

/**
 * 设计器快捷键：Delete 删除、Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y 撤销重做、Ctrl+C / X / V / D 复制剪切粘贴再制、Esc 取消选中。
 * 直接读 store，不订阅，所以编辑文档不会让挂了这个钩子的组件重渲染。
 */
export function useDesignerShortcuts(enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;

    const onKeyDown = (event: KeyboardEvent) => {
      if (isTypingTarget(event.target) || event.altKey) return;
      const store = useDesigner.getState();
      const mod = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      const hasSelection = store.selection.length > 0;

      if (mod && key === 'z') {
        event.preventDefault();
        if (event.shiftKey) store.redo();
        else store.undo();
      } else if (mod && key === 'y') {
        event.preventDefault();
        store.redo();
      } else if (mod && key === 'c') {
        if (hasSelection) {
          event.preventDefault();
          store.copySelected();
        }
      } else if (mod && key === 'x') {
        if (hasSelection) {
          event.preventDefault();
          store.copySelected();
          store.removeSelected();
        }
      } else if (mod && key === 'v') {
        if (store.hasClipboard()) {
          event.preventDefault();
          store.paste();
        }
      } else if (mod && key === 'd') {
        if (hasSelection) {
          event.preventDefault();
          store.duplicateSelected();
        }
      } else if ((event.key === 'Delete' || event.key === 'Backspace') && hasSelection) {
        event.preventDefault();
        removeSelectedWithToast();
      } else if (event.key === 'Escape') {
        store.clearSelection();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [enabled]);
}
