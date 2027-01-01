import { useLayoutEffect, useRef, type RefObject } from 'react';

/** 让位补间的时长与缓动，与画布的落定动画保持一致 */
const FLIP_DURATION = 220;
const FLIP_EASING = 'cubic-bezier(0.2, 0, 0, 1)';

/**
 * 兄弟控件的让位补间（FLIP）：占位洞出现或换位后，量一下每个控件这次和上次的布局位置差，
 * 用 WAAPI 让它从旧位置滑到新位置。flex 布局本身的位置变化没法用 CSS transition 补间，
 * 这里只在真的挪动了的那几个节点上起动画，几十行的画布也不增加多少负担。
 *
 * 位置量的是 offsetLeft/offsetTop（布局位置），不是 getBoundingClientRect——
 * 后者会把上一轮动画的 transform 算进去，下一轮渲染就会量出幻影位移、再起一轮动画，
 * 拖拽中整个容器会跟着补间来回追自己。
 */
export function useFlipSiblings(container: RefObject<HTMLElement | null>): void {
  const previous = useRef(new Map<string, { el: HTMLElement; x: number; y: number }>());
  useLayoutEffect(() => {
    const el = container.current;
    if (!el) return;
    const current = new Map<string, { el: HTMLElement; x: number; y: number }>();
    for (const child of el.querySelectorAll<HTMLElement>(':scope > [data-control-key]')) {
      current.set(child.dataset.controlKey!, { el: child, x: child.offsetLeft, y: child.offsetTop });
    }
    for (const [key, before] of previous.current) {
      const after = current.get(key);
      if (!after) continue;
      const dx = before.x - after.x;
      const dy = before.y - after.y;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
      after.el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'translate(0, 0)' }], {
        duration: FLIP_DURATION,
        easing: FLIP_EASING,
      });
    }
    previous.current = current;
  });
}
