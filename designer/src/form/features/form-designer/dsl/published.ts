import type { Sheet, SheetContent } from '@/spec/types';
import { fromDsl } from './fromDsl';
import { migrateDsl } from './migrate';
import { toDsl, toDslJson } from './toDsl';
import type { DslDiagnostic, FormDsl } from './types';

/**
 * 发布物 = 编译好的 DSL。
 *
 * 设计器编辑的是内部文档（扁平 map + 行布局），发布时把它编译成 DSL 文本存进版本记录；
 * 之后所有"消费方"——已发布版本预览、对外交付、将来的出码——都从 DSL 出发，
 * 而不是回头去读设计器的内部结构。内部结构可以继续为拖拽体验服务，两者解耦。
 *
 * 这和"生成 React 代码"是两条路：
 * - DSL 是**声明**，运行时不依赖任何构建步骤，版本记录可以逐字节比较；
 * - 代码生成只是 DSL 的一个可选下游（确实要交付源码时再写），不必让每次发布都背构建产物。
 */

export interface CompileResult {
  dsl: FormDsl;
  /** DSL 文本。不带 generatedAt，同一份文档任何时候编译出的字节相同 */
  text: string;
  /** 编译时发现的问题（布局引用了不存在的控件等），不影响出版本 */
  warnings: string[];
}

/** 编译一份文档 → DSL。纯函数，不碰 store。 */
export function compileSheet(doc: SheetContent): CompileResult {
  const { dsl, diagnostics } = toDsl(doc, { timestamp: null });
  return { dsl, text: toDslJson(dsl), warnings: diagnostics };
}

/**
 * 文档 → DSL → 文档。设计器预览走这条路，让"所见"和"所发布"是同一份解释结果：
 * 预览渲染的是由 DSL 回读出来的文档，回读丢了什么，预览里立刻看得出来。
 */
export interface RoundTripResult {
  doc: SheetContent;
  dsl: FormDsl;
  diagnostics: DslDiagnostic[];
  /** DSL 回读出 error 时，doc 退回原文档，保证预览不会因为一处问题整块空掉 */
  fellBack: boolean;
}

export function roundTripDoc(doc: SheetContent): RoundTripResult {
  const { dsl, warnings } = compileSheet(doc);
  const result = fromDsl(dsl);
  const errors = result.diagnostics.filter((item) => item.level === 'error');
  return {
    doc: errors.length > 0 ? doc : result.doc,
    dsl,
    diagnostics: [...warnings.map((message): DslDiagnostic => ({ level: 'warning', code: 'dsl/export', message })), ...result.diagnostics],
    fellBack: errors.length > 0,
  };
}

/** 一条发布记录读出来的结果 */
export interface PublishedForm {
  /** 渲染用的文档：优先由发布的 DSL 回读得到 */
  doc: SheetContent;
  /** 发布时的 DSL；旧记录没有存时为 null（用 content 就地编译过一次） */
  dsl: FormDsl | null;
  version: number;
  publishedAt: number;
  remarks?: string;
  diagnostics: DslDiagnostic[];
  /** false 表示这条记录早于"发布即编译"，读的是当时保存的 content */
  compiled: boolean;
}

/**
 * 读一条发布记录。没有发布过返回 null。
 *
 * 早于 DSL 发布功能的记录里只有 content，照样能打开：读的时候就地编译一次。
 * 这样"已发布预览"不会因为记录新旧而打不开。
 */
export function readPublished(sheet: Sheet): PublishedForm | null {
  const published = sheet.published;
  if (!published) return null;

  if (typeof published.dsl === 'string' && published.dsl.trim()) {
    let parsed: unknown;
    try {
      parsed = JSON.parse(published.dsl);
    } catch {
      parsed = null;
    }
    if (parsed && typeof parsed === 'object') {
      const migrated = migrateDsl(parsed);
      const result = fromDsl(migrated.dsl);
      if (!result.diagnostics.some((item) => item.level === 'error')) {
        return {
          doc: result.doc,
          dsl: migrated.dsl,
          version: published.version,
          publishedAt: published.publishedAt,
          remarks: published.remarks,
          diagnostics: [...migrated.diagnostics, ...result.diagnostics],
          compiled: true,
        };
      }
      // 存下来的 DSL 坏了：退回同一记录里的 content，并把诊断带出去
      return {
        doc: stripPublishMeta(published),
        dsl: null,
        version: published.version,
        publishedAt: published.publishedAt,
        remarks: published.remarks,
        diagnostics: [...migrated.diagnostics, ...result.diagnostics],
        compiled: false,
      };
    }
  }

  // 旧记录：没有 DSL，就地编译一次（结果不写回，保持"发布后不可变"）
  const content = stripPublishMeta(published);
  const { dsl } = compileSheet(content);
  return {
    doc: content,
    dsl,
    version: published.version,
    publishedAt: published.publishedAt,
    remarks: published.remarks,
    diagnostics: [],
    compiled: false,
  };
}

/** 发布记录是 content + 元信息；去掉元信息后就是一份普通文档 */
export function stripPublishMeta(
  published: SheetContent & { version?: number; publishedAt?: number; remarks?: string; dsl?: string },
): SheetContent {
  const rest = { ...published } as Record<string, unknown>;
  delete rest.version;
  delete rest.publishedAt;
  delete rest.remarks;
  delete rest.dsl;
  return rest as unknown as SheetContent;
}
