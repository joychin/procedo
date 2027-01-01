// 导出的规格 JSON 体积很大，不让 TS 推导结构，统一在 index.ts 里收窄类型。
declare module '*.json' {
  const value: unknown;
  export default value;
}
