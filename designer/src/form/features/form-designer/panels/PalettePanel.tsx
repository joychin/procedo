import { SearchOutlined } from '@ant-design/icons';
import { useDraggable } from '@dnd-kit/core';
import { Input, Tabs, Tag, Tooltip } from 'antd';
import { memo, useMemo, useState, useSyncExternalStore } from 'react';
import { useTranslation } from 'react-i18next';
import { useShallow } from 'zustand/react/shallow';
import { useTf } from '@/app/i18nUtils';
import { getDataItemTypeMeta, paletteGroups } from '@/spec';
import type { ControlTypeId, DataItem } from '@/spec/types';
import { IconFont } from '../canvas/IconFont';
import { dataItemId, paletteId } from '../canvas/dnd';
import { listControlPlugins, subscribeControlPlugins, type ResolvedControlPlugin } from '../plugins/registry';
import { useEditorContext } from '../editors/context';
import { boundDataItemNames } from '../model/dataItems';
import { useDesigner } from '../model/designerStore';

const PAGE = 'languages.Apps.FormDesignPage';

/** 左侧面板：数据项、控件两个页签。条目可以单击直接加到画布末尾，也可以拖到指定位置。 */
export const PalettePanel = memo(function PalettePanel({
  onAdd,
  onAddDataItem,
}: {
  onAdd: (type: ControlTypeId) => void;
  /** 单击未使用的数据项：按它新建控件加到画布末尾（与「单击或拖拽添加控件」的提示一致） */
  onAddDataItem?: (item: DataItem) => void;
}) {
  const tf = useTf();
  return (
    <div className="fd-palette no-select">
      <Tabs
        size="small"
        defaultActiveKey="dataItems"
        items={[
          // 术语统一（模型驱动批）：数据项在模型设计里叫「字段」，这里同叫「字段」
          { key: 'dataItems', label: '字段', children: <DataItemList onAdd={onAddDataItem} /> },
          { key: 'controls', label: tf(`${PAGE}.Control`), children: <ControlList onAdd={onAdd} /> },
        ]}
      />
    </div>
  );
});

function matches(keyword: string, ...texts: string[]): boolean {
  const kw = keyword.trim().toLowerCase();
  return kw === '' || texts.some((text) => text.toLowerCase().includes(kw));
}

// ---------- 数据项 ----------

function DataItemList({ onAdd }: { onAdd?: (item: DataItem) => void }) {
  const { t } = useTranslation();
  const tf = useTf();
  const { dataItems } = useEditorContext();
  // 用"排好序的编码数组"订阅：内容没变时引用也不变，输入控件名称之类的编辑不会让这个列表重渲染
  const bound = useDesigner(useShallow((s) => boundDataItemNames(s.doc.controls)));
  const used = useMemo(() => new Set(bound), [bound]);
  const view = useDesigner((s) => s.view);
  const [keyword, setKeyword] = useState('');

  const shown = useMemo(
    () => dataItems.filter((item) => matches(keyword, item.name, item.code)),
    [dataItems, keyword],
  );

  return (
    <div className="fd-panel-body">
      <div className="fd-panel-search">
        <Input
          size="small"
          allowClear
          prefix={<SearchOutlined />}
          placeholder={t('shell.designer.searchDataItem')}
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
        />
      </div>
      {shown.length === 0 && <div className="fd-panel-empty">{tf(`${PAGE}.noData`)}</div>}
      {shown.map((item) => (
        <DataItemRow
          key={`${item.schemaCode}/${item.code}`}
          item={item}
          used={used.has(item.code)}
          draggable={view === 'web'}
          onAdd={onAdd}
        />
      ))}
    </div>
  );
}

const DataItemRow = memo(function DataItemRow({
  item,
  used,
  draggable,
  onAdd,
}: {
  item: DataItem;
  used: boolean;
  draggable: boolean;
  onAdd?: (item: DataItem) => void;
}) {
  const { t } = useTranslation();
  // 一个数据项只能对应一个控件，已经用掉的不能再拖；移动端沿用网页端的字段，不能单独添加
  const { attributes, listeners, setNodeRef } = useDraggable({
    id: dataItemId(item.code),
    data: { dataItem: item },
    disabled: !draggable || used,
  });
  const selectKey = useDesigner((s) => s.selectKey);
  const meta = getDataItemTypeMeta(item.propertyType);

  // 已添加的单击 = 选中画布上对应控件；未使用且能添加的单击 = 直接加到画布末尾
  //（与画布提示「单击或拖拽添加控件」一致，不必非得拖）
  const onClick = () => {
    if (used) selectKey(item.code);
    else if (draggable) onAdd?.(item);
  };

  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      className={`fd-dataitem ${used ? 'fd-dataitem--used' : ''} ${item.pending ? 'fd-dataitem--pending' : ''}`}
      title={used ? `${item.name}（${item.code}）——单击选中画布上的控件` : draggable ? `${item.name}（${item.code}）——单击添加到画布末尾，或拖到指定位置` : `${item.name}（${item.code}）`}
      onClick={onClick}
    >
      <span className="fd-dataitem__badge" style={{ background: meta?.color ?? '#f0f0f0' }}>
        {meta?.label ?? item.propertyType}
      </span>
      <span className="fd-dataitem__name fd-ellipsis">{item.name}</span>
      {item.pending ? (
        <Tag className="fd-dataitem__tag" color="orange">
          {t('shell.designer.pendingDataItem')}
        </Tag>
      ) : used ? (
        <Tag className="fd-dataitem__tag">{t('shell.designer.usedDataItem')}</Tag>
      ) : null}
    </div>
  );
});

// ---------- 控件 ----------

function ControlList({ onAdd }: { onAdd: (type: ControlTypeId) => void }) {
  const { t } = useTranslation();
  const view = useDesigner((s) => s.view);
  const [keyword, setKeyword] = useState('');
  // 已注册的扩展控件。注册表可能在运行时变化（插件动态注册），所以用 useSyncExternalStore 订阅
  const plugins = useSyncExternalStore(subscribeControlPlugins, listControlPlugins);

  const groups = useMemo(() => {
    const builtin = paletteGroups
      .map((group) => ({
        group: group.group,
        items: group.items
          .filter((info) => matches(keyword, info.title, info.type))
          .map((info) => ({ key: String(info.formControllerType), type: info.formControllerType as ControlTypeId, title: info.title, icon: info.icon, plugin: false })),
      }))
      .filter((group) => group.items.length > 0);

    // 扩展控件按插件声明的分组插在最后（「扩展控件」默认组）
    const byGroup = new Map<string, ResolvedControlPlugin[]>();
    for (const plugin of plugins) {
      if (!matches(keyword, plugin.title, plugin.id)) continue;
      const list = byGroup.get(plugin.group) ?? [];
      list.push(plugin);
      byGroup.set(plugin.group, list);
    }
    const extended = [...byGroup.entries()].map(([group, items]) => ({
      group,
      items: items.map((plugin) => ({ key: plugin.type, type: plugin.type as ControlTypeId, title: plugin.title, icon: plugin.icon ?? 'h-icon-all-component-o', plugin: true })),
    }));
    return [...builtin, ...extended];
  }, [keyword, plugins]);

  return (
    <div className="fd-panel-body">
      <div className="fd-panel-search">
        <Input
          size="small"
          allowClear
          prefix={<SearchOutlined />}
          placeholder={t('shell.designer.searchControl')}
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
        />
      </div>
      {groups.length === 0 && <div className="fd-panel-empty">{t('shell.designer.searchControlEmpty')}</div>}
      {groups.map((group) => (
        <section key={group.group} className="fd-palette__group">
          <div className="fd-palette__group-title">{group.group}</div>
          <div className="fd-palette__grid">
            {group.items.map((item) => (
              <PaletteItem
                key={item.key}
                type={item.type}
                title={item.title}
                icon={item.icon}
                badge={item.plugin ? t('shell.designer.pluginBadge') : undefined}
                disabled={view === 'mobile'}
                onAdd={onAdd}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

const PaletteItem = memo(function PaletteItem({
  type,
  title,
  icon,
  badge,
  disabled,
  onAdd,
}: {
  type: ControlTypeId;
  title: string;
  icon: string;
  /** 扩展控件的小标记 */
  badge?: string;
  /** 移动端沿用网页端的字段，不能单独添加 */
  disabled: boolean;
  onAdd: (type: ControlTypeId) => void;
}) {
  const { t } = useTranslation();
  const { attributes, listeners, setNodeRef } = useDraggable({ id: paletteId(type), disabled });

  const onClick = () => {
    if (disabled) return;
    onAdd(type);
  };

  const hint = disabled ? t('shell.designer.mobileNoAdd') : undefined;

  return (
    <Tooltip title={hint}>
      <div
        ref={setNodeRef}
        {...attributes}
        {...listeners}
        className={`fd-palette__item ${disabled ? 'fd-palette__item--disabled' : ''}`}
        onClick={onClick}
      >
        <IconFont type={icon} className="fd-palette__icon" />
        <span className="fd-ellipsis">{title}</span>
        {badge && <span className="fd-palette__badge">{badge}</span>}
      </div>
    </Tooltip>
  );
});
