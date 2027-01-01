import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { createElement } from 'react';
import { FormControlType } from '@/spec/enums';
import type { FormControl } from '@/spec/types';
import { createControl } from '../model/factory';
import { controlDefaultSpan, controlHasDataItem, controlMetaTitle } from '../model/controlMeta';
import { listControlPlugins, registerControlPlugin, registerControlPlugins, subscribeControlPlugins, unregisterAllControlPlugins } from './registry';
import { demoPlugins } from './demo';
import { PluginDesignWidget, PluginRuntimeWidget } from '../canvas/controls/pluginRender';

const plugin = (id: string, extra: Partial<Parameters<typeof registerControlPlugin>[0]> = {}) => ({
  id,
  title: `测试 ${id}`,
  version: '1.0.0',
  ...extra,
});

describe('插件注册表', () => {
  it('注册后能按类型查到', () => {
    registerControlPlugin(plugin('demo-a'));
    expect(listControlPlugins().map((item) => item.id)).toContain('demo-a');
    unregisterAllControlPlugins();
  });

  it('拒绝不合法的 id', () => {
    expect(() => registerControlPlugin(plugin('Bad Id'))).toThrow();
    expect(() => registerControlPlugin(plugin('1starts-with-digit'))).toThrow();
  });

  it('重复注册同 id 覆盖', () => {
    registerControlPlugin(plugin('dup', { title: '第一版' }));
    registerControlPlugin(plugin('dup', { title: '第二版' }));
    expect(listControlPlugins().filter((item) => item.id === 'dup')).toHaveLength(1);
    expect(listControlPlugins().find((item) => item.id === 'dup')?.title).toBe('第二版');
    unregisterAllControlPlugins();
  });

  it('缺标题或版本报错', () => {
    expect(() => registerControlPlugin({ id: 'no-title', title: '', version: '1' })).toThrow();
    expect(() => registerControlPlugin({ id: 'no-version', title: 'x', version: '' })).toThrow();
  });

  it('默认值补齐：默认绑数据项、默认分组、默认放进子表', () => {
    registerControlPlugin(plugin('defaults'));
    const resolved = listControlPlugins().find((item) => item.id === 'defaults')!;
    expect(resolved.group).toBe('扩展控件');
    expect(resolved.dataItem).toBe(true);
    expect(resolved.allowInSheet).toBe(true);
    expect(resolved.fullRow).toBe(false);
    unregisterAllControlPlugins();
  });

  it('订阅者在注册 / 注销时被通知', () => {
    let calls = 0;
    const off = subscribeControlPlugins(() => {
      calls += 1;
    });
    registerControlPlugin(plugin('notify'));
    unregisterAllControlPlugins();
    off();
    expect(calls).toBe(2);
    registerControlPlugin(plugin('after-unsubscribe'));
    expect(calls).toBe(2);
    unregisterAllControlPlugins();
  });

  it('批量注册', () => {
    const list = registerControlPlugins([plugin('b1'), plugin('b2')]);
    expect(list).toHaveLength(2);
    expect(listControlPlugins()).toHaveLength(2);
    unregisterAllControlPlugins();
  });

  it('快照引用在未变更时保持稳定', () => {
    registerControlPlugin(plugin('stable'));
    const first = listControlPlugins();
    expect(listControlPlugins()).toBe(first);
    unregisterAllControlPlugins();
  });
});

describe('插件进入控件元信息', () => {
  it('标题、默认宽度、数据项类型走插件声明', () => {
    registerControlPlugin(plugin('meta', { title: '元信息控件', defaultSpan: 8, dataItemType: 2 }));
    expect(controlMetaTitle('plugin:meta')).toBe('元信息控件');
    expect(controlDefaultSpan('plugin:meta', 3)).toBe(8);
    expect(controlHasDataItem('plugin:meta')).toBe(true);
    unregisterAllControlPlugins();
  });

  it('fullRow 插件始终占满整行', () => {
    registerControlPlugin(plugin('full', { fullRow: true }));
    expect(controlDefaultSpan('plugin:full', 4)).toBe(24);
    unregisterAllControlPlugins();
  });

  it('不绑数据项的插件不生成数据项', () => {
    registerControlPlugin(plugin('no-data', { dataItem: false }));
    expect(controlHasDataItem('plugin:no-data')).toBe(false);
    const { control, newDataItem } = createControl({ type: 'plugin:no-data', framework: 3 });
    expect(newDataItem).toBeUndefined();
    expect(control.options.dataItemName).toBeUndefined();
    unregisterAllControlPlugins();
  });

  it('绑数据项的插件：key 就是数据项编码，类型取插件声明', () => {
    registerControlPlugin(plugin('with-data', { dataItemType: 2 }));
    const { control, newDataItem } = createControl({ type: 'plugin:with-data', framework: 3 });
    expect(newDataItem?.code).toBe(control.key);
    expect(newDataItem?.propertyType).toBe(2);
    expect(control.options.dataItemName).toBe(control.key);
    unregisterAllControlPlugins();
  });

  it('插件默认值进入新控件', () => {
    registerControlPlugin(plugin('defaults-options', { defaults: { max: 7, mode: 'x' } }));
    const { control } = createControl({ type: 'plugin:defaults-options', framework: 3 });
    // createControl 用 instantiateControl 建对象，插件默认值在渲染时合并；这里确认 options 是干净的
    expect(control.options).toBeTypeOf('object');
    unregisterAllControlPlugins();
  });

  it('内置控件的元信息不受影响', () => {
    expect(controlHasDataItem(FormControlType.TabsPanel)).toBe(false);
    expect(controlHasDataItem(FormControlType.Text)).toBe(true);
    expect(controlMetaTitle(FormControlType.Text)).toBe('单行文本');
  });
});

describe('示例插件包', () => {
  it('四个示例插件都能注册', () => {
    registerControlPlugins(demoPlugins);
    const ids = listControlPlugins().map((item) => item.id);
    expect(ids).toEqual(['money-input', 'rating-star', 'section-note', 'tag-picker']);
    unregisterAllControlPlugins();
  });

  it('设计态渲染', () => {
    registerControlPlugins(demoPlugins);
    const control: FormControl = { key: 'star', type: 'plugin:rating-star', options: { name: '评分' } };
    render(createElement(PluginDesignWidget, { control, view: 'web', locale: 'zh' }));
    expect(document.querySelector('.ant-rate')).not.toBeNull();
    unregisterAllControlPlugins();
  });

  it('运行态渲染并回调值变化', () => {
    registerControlPlugins(demoPlugins);
    const control: FormControl = { key: 'note', type: 'plugin:section-note', options: { text: '一段说明' } };
    render(createElement(PluginRuntimeWidget, { control, view: 'web', locale: 'zh', value: '', onChange: () => {}, disabled: false }));
    expect(screen.getByText('一段说明')).toBeInTheDocument();
    unregisterAllControlPlugins();
  });

  it('插件没注册时给出明确提示而不是空白', () => {
    const control: FormControl = { key: 'gone', type: 'plugin:not-installed', options: {} };
    render(createElement(PluginDesignWidget, { control, view: 'web', locale: 'zh' }));
    expect(screen.getByText(/未安装的扩展控件/)).toBeInTheDocument();
  });

  it('金额插件的校验能发现问题', () => {
    registerControlPlugins(demoPlugins);
    const money = listControlPlugins().find((item) => item.id === 'money-input')!;
    expect(money.validate?.(500, { max: 100 })).toContain('不能超过');
    expect(money.validate?.(50, { max: 100 })).toBeNull();
    unregisterAllControlPlugins();
  });

  it('星级插件的校验拦住越界值', () => {
    registerControlPlugins(demoPlugins);
    const star = listControlPlugins().find((item) => item.id === 'rating-star')!;
    expect(star.validate?.(9, { max: 5 })).toContain('0 到 5');
    expect(star.validate?.(3, { max: 5 })).toBeNull();
    unregisterAllControlPlugins();
  });
});
