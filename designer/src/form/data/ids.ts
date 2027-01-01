/** 生成本地编码：前缀 + 时间戳 + 随机串，短且不易碰撞。 */
export function genCode(prefix: string): string {
  const time = Date.now().toString(36);
  const rand = Math.random().toString(36).slice(2, 7);
  return `${prefix}_${time}${rand}`;
}

/** 表单设计器里的控件 key：原版是 类型名 + 时间戳，这里保持同样的观感。 */
export function genControlKey(typeName: string): string {
  const rand = Math.floor(Math.random() * 1e6).toString(36);
  return `${typeName}${Date.now().toString(36)}${rand}`.slice(0, 28);
}

export function now(): number {
  return Date.now();
}
