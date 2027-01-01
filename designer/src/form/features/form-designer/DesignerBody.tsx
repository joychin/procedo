import { memo } from 'react';
import type { ControlTypeId, DataItem } from '@/spec/types';
import { DesignerSurface } from './canvas/Designer';
import { BatchToolbar } from './canvas/BatchToolbar';
import { useDesigner } from './model/designerStore';
import { DesignerPropertyPanel } from './panels/DesignerPropertyPanel';
import { PalettePanel } from './panels/PalettePanel';

/**
 * 设计器的三栏主体：左侧面板、画布、右侧属性面板。
 * 单独成组件（并且页面层用 useMemo 把这个元素固定下来），是为了把页面头的重渲染挡在外面，
 * 详见 FormDesignerPage 里的说明。
 */
export const DesignerBody = memo(function DesignerBody({
  onAdd,
  onAddDataItem,
}: {
  onAdd: (type: ControlTypeId) => void;
  onAddDataItem?: (item: DataItem) => void;
}) {
  const view = useDesigner((s) => s.view);

  return (
    <div className="fd-body">
      <aside className="fd-left">
        <PalettePanel onAdd={onAdd} onAddDataItem={onAddDataItem} />
      </aside>
      <main className="fd-canvas">
        {/* 批量工具条挂在滚动容器上，sticky 才能钉在可视区顶部（多选时才渲染） */}
        <BatchToolbar />
        <div className={`fd-canvas__inner fd-canvas__inner--${view}`}>
          <DesignerSurface />
        </div>
      </main>
      <aside className="fd-right">
        <DesignerPropertyPanel />
      </aside>
    </div>
  );
});
