import type { SheetContent } from '@/spec/types';

/**
 * 表单 DSL：设计器产出的、给外部系统消费的表单描述。
 *
 * ## 为什么再定义一个格式，而不是直接导出内部文档
 *
 * 内部文档（SheetContent）是"控件扁平 map + 每行一个 key 数组 + parentKey 反指"，这是原版
 * Vue 设计器的存储格式：引用关系散落三处（layout / panels / columns + parentKey），
 * 删除要自己维护一致性，外部系统读起来也很别扭。
 *
 * DSL 是它的**规范化投影**：
 *
 * - **嵌套树**：控件的子控件直接写在 `children` / `tabs[].children` / `columns` 里，
 *   一个节点自带它的全部后代（amis / SurveyJS / form.io 都是这个形状）；
 * - **稳定类型名**：`type: "single-line-text"` 而不是 `type: 1`（见 typeNames.ts）；
 * - **布局折叠进节点**：一行里的控件顺序和宽度（`span`）保留，但"行"变成 `row` 字段上的分组信息，
 *   不再需要第二个平行数组；
 * - **显式版本**：`$schema` + `version`，为以后的迁移留出入口（见 migrate.ts）；
 * - **扩展声明**：`plugins` 里列出用到的扩展控件和版本，导入时能先检查环境是否支持。
 *
 * ## 数据流
 *
 *   doc (SheetContent)  ──toDsl──▶  FormDsl  ──toJson──▶  文本
 *   doc (SheetContent)  ◀──fromDsl── FormDsl  ◀──parseDsl── 文本
 *
 * 两个方向都是纯函数，不碰 store、不碰 DOM，全部可单测。
 * 导入保留原始 key（控件编码就是数据项编码，换了 key 等于换字段），
 * 只有冲突 / 缺失的 key 才重新生成，并记进 diagnostics。
 */

export const DSL_VERSION = 1;
export const DSL_SCHEMA = 'https://procedo.local/schemas/form-dsl/v1.json';

/** 控件在 DSL 里的一个节点 */
export interface DslNode {
  /** 控件 key（绑定数据项的控件就是数据项编码） */
  key: string;
  /** 类型名，见 typeNames.ts */
  type: string;
  /** 控件上用户配置的全部选项（含 name / span / 规则公式等） */
  props: Record<string, unknown>;
  /** 所在行（同一 container 内的行号，从 0 开始），用于还原"哪几个控件在同一行" */
  row?: number;
  /** 容器里的子控件（表单容器、标签页的每一页） */
  children?: DslNode[];
  /** 标签页的页签定义，children 按同样顺序与之一一对应 */
  tabs?: DslTab[];
  /** 子表的列 */
  columns?: DslNode[];
}

/** 标签页的一页 */
export interface DslTab {
  /** 页的稳定标识（导出时取自内部的 TabsPanel key；手写 DSL 可以不给，导入时生成） */
  key?: string;
  title: string;
  children: DslNode[];
  [key: string]: unknown;
}

/** 表单主题（简化版，与 FormTheme 同构，但字段写全，读的人不用去查默认值） */
export interface DslTheme {
  labelWidth?: number;
  spacingType?: string;
  fontSize?: number;
  fontColor?: string;
  titleFontSize?: number;
  titleColor?: string;
  titleBold?: boolean;
}

/** 表单本身 */
export interface DslForm {
  code?: string;
  name: string;
  layoutType?: string;
  borderMode?: string;
  /** 表单列数：1–4，5 表示自由布局 */
  framework?: number;
  theme?: DslTheme;
  /** 其余表单属性原样带上，不丢信息 */
  [key: string]: unknown;
}

/** 样式扩展 */
export interface DslStyles {
  /** 表单级 CSS，作用域限定在这张表单的根节点内 */
  css?: string;
  /** 按控件 key 的 CSS（同样被限定在该控件内） */
  controls?: Record<string, string>;
}

/** 用到的扩展控件 */
export interface DslPluginRef {
  id: string;
  version: string;
  /** 从哪个环境带来的，纯信息 */
  title?: string;
}

/** 一份完整的表单 DSL */
export interface FormDsl {
  $schema: string;
  version: number;
  /** 生成时间，纯信息，不参与比较 */
  generatedAt?: string;
  form: DslForm;
  /** 根布局的控件（含推荐的行号信息） */
  children: DslNode[];
  styles?: DslStyles;
  plugins?: DslPluginRef[];
  /** 内部文档里没有进 DSL 的结构，导入时会原样放回（保证往返不丢信息） */
  extensions?: Record<string, unknown>;
}

/** 导出 / 导入时的诊断 */
export interface DslDiagnostic {
  level: 'error' | 'warning' | 'info';
  /** 稳定的机器可读码 */
  code: string;
  message: string;
  /** 出问题的控件 key / 路径 */
  path?: string;
}

export interface DslImportResult {
  doc: SheetContent;
  diagnostics: DslDiagnostic[];
  /** 文档被修正过（补 key、丢未知节点……） */
  changed: boolean;
  /** 导入的 DSL 版本与当前版本不同，走过迁移 */
  migratedFrom?: number;
}

/** 构造一个空的导入失败结果时用的空文档 */
export function emptyDoc(): SheetContent {
  return { attributes: { code: '', schemaCode: '', name: '', layoutType: 'horizontal', borderMode: 'open', formFramework: 3 }, controls: {}, layout: [] };
}

export type { SheetContent };
