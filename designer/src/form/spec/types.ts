import type { FormControlType, DataItemType, FormFramework } from './enums';

/**
 * 表单设计器的核心数据类型。
 * 结构沿用原版（控件扁平 map + 行布局），去掉了"同一对象既是字符串又是对象"之类的双编码。
 */

/**
 * 控件类型标识。
 * - 内置控件：原版的数字编码（见 enums.ts 的 FormControlType）
 * - 扩展控件：`plugin:<插件id>` 形式的字符串，由插件注册（见 features/form-designer/plugins）
 *
 * 用模板字面量而不是裸 string：与内置编码的比较照常通过类型检查，
 * 同时能挡住随手写的错字符串。
 */
export type ControlTypeId = FormControlType | `plugin:${string}`;

/** 一个控件。布局类控件（容器 / 标签页 / 子表）通过 layout / panels / columns 引用子控件的 key。 */
export interface FormControl {
  /** 全局唯一，同一表单内所有控件（含嵌套）都放在同一个扁平 map 里 */
  key: string;
  type: ControlTypeId;
  /** 每种控件有自己的选项集合，默认值见 form-control-templates.json */
  options: Record<string, unknown>;
  /** 所属容器的 key，根布局下的控件没有这个字段 */
  parentKey?: string;
  /** 容器类控件自己的行布局（FormContainer / TabsPanel / Sheet 的行） */
  layout?: string[][];
  /** Tabs：面板控件的 key 列表 */
  panels?: string[];
  /** Sheet：列控件的 key 列表 */
  columns?: string[];
}

/** 行布局：每行是一个控件 key 数组。 */
export type FormLayout = string[][];

export type LayoutType = 'horizontal' | 'vertical';
export type BorderMode = 'open' | 'close';

/** 表单主题（简化版）：标题宽度、间距、字号颜色。没写的项用默认值，见 model/theme.ts */
export interface FormTheme {
  /** 字段标题（标签）的宽度，像素 */
  labelWidth?: number;
  /** 行间距：紧凑 / 标准 / 松散 */
  spacingType?: 'small' | 'middle' | 'large';
  /** 正文字号 */
  fontSize?: number;
  /** 正文颜色 */
  fontColor?: string;
  /** 分组标题、表单标题的字号和颜色 */
  titleFontSize?: number;
  titleColor?: string;
  titleBold?: boolean;
}

/** 表单属性（不含控件） */
export interface SheetAttributes {
  theme?: FormTheme;
  code: string;
  schemaCode: string;
  name: string;
  name_i18n?: Record<string, string> | null;
  /** 布局方向 */
  layoutType: LayoutType;
  borderMode: BorderMode;
  /** 1–4 固定列数，5 自由布局 */
  formFramework: FormFramework;
  /** 是否显示边框 / 无边框 */
  formComment?: string;
  /**
   * 表单级自定义 CSS。注入前会被改写到这张表单的根节点下（见 styles/scopeCss.ts），
   * 所以用户可以直接写 `.ant-input { ... }` 而不用担心影响设计器本身。
   */
  customCss?: string;
  /** 按控件 key 的自定义 CSS，每个控件一段，同样被限定在该控件内 */
  customControlCss?: Record<string, string>;
  [key: string]: unknown;
}

/** 一份表单文档的快照 */
export interface SheetContent {
  attributes: SheetAttributes;
  controls: Record<string, FormControl>;
  layout: FormLayout;
}

export type SheetViewType = 'web' | 'mobile';

/** 表单记录：草稿 + 已发布快照 + 本地版本信息 */
export interface Sheet {
  code: string;
  schemaCode: string;
  createdAt: number;
  updatedAt: number;
  /** 草稿 */
  draft: SheetContent;
  /** 最近一次发布的内容；从未发布过为 null。dsl 是发布时编译出的表单 DSL 文本 */
  published: (SheetContent & { version: number; publishedAt: number; remarks?: string; dsl?: string }) | null;
  /** 历史版本（每次发布追加一条） */
  history: SheetVersion[];
}

export interface SheetVersion {
  version: number;
  publishedAt: number;
  remarks?: string;
  content: SheetContent;
  /**
   * 发布时从 content 编译出的表单 DSL 文本（见 features/form-designer/dsl）。
   * 发布物以它为准：已发布版本预览、对外交付都读这份编译结果，而不是草稿结构。
   * 早于这个字段的发布记录没有它，读取方按 content 回退（见 compilePublished）。
   */
  dsl?: string;
}

/** 业务模型的数据项 */
export interface DataItem {
  code: string;
  schemaCode: string;
  name: string;
  name_i18n?: Record<string, string> | null;
  propertyType: DataItemType;
  /** 系统数据项（创建人、创建时间等）不可删除、不可改类型 */
  isSystem: boolean;
  /** 默认值；拖进表单时带给新控件 */
  defaultValue?: unknown;
  /** 在表单上的默认规则（条件字符串，格式见 form-designer/model/conditions.ts），拖进表单时带给新控件 */
  requiredFormula?: string;
  displayFormula?: string;
  readonlyCondition?: string;
  /** 提交校验：数据必须满足的条件 */
  verifyFormula?: string;
  /** 数据项类型，如长度、精度、选项等，按 propertyType 不同 */
  properties?: Record<string, unknown>;
  /** 在表单里对应的控件类型（内置编码，或扩展控件 plugin:<id>） */
  controlType?: ControlTypeId;
  /** 还没写进工作区的数据项：从控件面板拖入的新控件带的那个，保存表单时才落盘 */
  pending?: boolean;
  /** 子表的列：所属子表的数据项编码 */
  parentCode?: string;
  /** 来自绑定流程的变量（只读：改它等于改流程定义，去流程设计器改） */
  origin?: 'flow';
}

/** 应用 */
export interface App {
  code: string;
  name: string;
  icon?: string;
  description?: string;
  createdAt: number;
}

/** 业务模型 */
export interface BizSchema {
  code: string;
  appCode: string;
  name: string;
  description?: string;
  createdAt: number;
}
