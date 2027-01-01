/** 原版的图标字体：类名形如 h-icon-all-single-line-text，码点表见 assets/iconfont.css */
export function IconFont({ type, className }: { type: string; className?: string }) {
  return <i className={['icon', 'aufontAll', type, className].filter(Boolean).join(' ')} aria-hidden />;
}
