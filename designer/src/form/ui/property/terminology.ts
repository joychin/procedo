/**
 * 术语覆盖层（模型驱动批）：导出资产（spec 描述符/模板）里的字段叫「数据项」，
 * 界面统一显示为「字段」（模型设计、表单设计两处一致）。
 * 不改导出资产（spec/ 保持原样），只在界面读取处做字面替换。
 */
export function relabel(text: string | undefined): string | undefined {
  if (!text) return text;
  return text.replaceAll('数据项', '字段');
}
