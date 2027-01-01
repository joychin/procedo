import { Dropdown, type MenuProps } from 'antd';
import type { ReactNode } from 'react';

/**
 * 卡片右上角的操作菜单。卡片本身点一下就进入下一页，所以这里的点击要拦住。
 * 只在按钮上 stopPropagation 不够：菜单挂在 portal 里，但点击事件会沿着组件树冒泡回卡片，
 * 点"编辑"会顺带进入下一页，弹窗跟着页面一起没了。所以在菜单外面再包一层。
 */
export function CardActions({ menu, children }: { menu: MenuProps; children: ReactNode }) {
  return (
    <span onClick={(e) => e.stopPropagation()}>
      <Dropdown menu={menu}>{children}</Dropdown>
    </span>
  );
}
