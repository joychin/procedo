import { Button } from 'antd';
import type { ControlTypeId, FormControl, SheetViewType } from '@/spec/types';
import type { DataLocale } from '../../model/options';
import { getControlPlugin, isPluginType } from '../../plugins/registry';

/**
 * 扩展控件的渲染入口：设计态和运行态各调插件自己的组件，
 * 插件没提供对应组件时给一个明确的说明（而不是静默空白）。
 *
 * 内置控件不走这里，仍在 controls/DesignWidget.tsx 和 runtime/RuntimeField.tsx 里按类型分发。
 */

export function isPlugin(type: ControlTypeId | string | undefined): boolean {
  return isPluginType(type);
}

interface PluginDesignSlotProps {
  control: FormControl;
  view: SheetViewType;
  locale: DataLocale;
}

/** 设计态的扩展控件 */
export function PluginDesignWidget({ control, view, locale }: PluginDesignSlotProps) {
  const plugin = getControlPlugin(control.type);
  if (!plugin) return <MissingPlugin type={String(control.type)} />;
  const Design = plugin.design;
  if (!Design) {
    return (
      <div className="fd-plugin-placeholder">
        <span>{plugin.title}</span>
        <span className="fd-plugin-placeholder__note">（插件未提供设计态组件，拖入后按默认外观显示）</span>
      </div>
    );
  }
  return (
    <Design
      options={{ ...plugin.defaults, ...control.options }}
      name={typeof control.options.name === 'string' ? control.options.name : plugin.title}
      view={view}
      locale={locale}
    />
  );
}

interface PluginRuntimeSlotProps {
  control: FormControl;
  view: SheetViewType;
  locale: DataLocale;
  value: unknown;
  onChange: (next: unknown) => void;
  disabled: boolean;
  status?: 'error';
}

/** 运行态的扩展控件 */
export function PluginRuntimeWidget({ control, view, locale, value, onChange, disabled, status }: PluginRuntimeSlotProps) {
  const plugin = getControlPlugin(control.type);
  if (!plugin) return <MissingPlugin type={String(control.type)} />;
  const Runtime = plugin.runtime;
  if (!Runtime) {
    // 只有设计态组件的插件，预览里给一个只读示意，不让用户以为能填
    return (
      <div className="fd-plugin-placeholder">
        <span>{String(value ?? '')}</span>
        <span className="fd-plugin-placeholder__note">（插件没有运行态组件）</span>
      </div>
    );
  }
  return (
    <Runtime
      options={{ ...plugin.defaults, ...control.options }}
      name={typeof control.options.name === 'string' ? control.options.name : plugin.title}
      view={view}
      locale={locale}
      value={value}
      onChange={onChange}
      disabled={disabled}
      status={status}
    />
  );
}

/** 表单里用到了没注册的插件（导入的 DSL 来自别的环境）：明确提示，不静默丢控件 */
function MissingPlugin({ type }: { type: string }) {
  return (
    <div className="fd-plugin-missing">
      <span>未安装的扩展控件：{type}</span>
      <Button type="link" size="small" disabled>
        安装插件
      </Button>
    </div>
  );
}
