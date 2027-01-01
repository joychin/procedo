/** 焦点在真正的文本输入控件上时，按键是给输入框的，不响应快捷键。表单、流程两个设计器共用。 */
export function isTypingTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof el.closest !== 'function') return false;
  if (el.closest('textarea, [contenteditable]:not([contenteditable="false"]), .ant-select, .ant-input-number')) return true;
  // 单选、复选、开关这类能获得焦点的控件不算输入，焦点停在它们上面时快捷键照常可用
  if (el instanceof HTMLInputElement) return !['checkbox', 'radio', 'button', 'submit', 'range', 'reset'].includes(el.type);
  return false;
}
