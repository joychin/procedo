import type { DslDiagnostic, FormDsl } from './types';
import { DSL_VERSION } from './types';

/**
 * DSL 版本迁移。
 *
 * 现在只有 v1，这个文件的目的不是处理历史版本，而是把"以后怎么加版本"这件事先定下来：
 *
 * - 每个迁移函数只负责 **vN → vN+1**，可以串行套用（官方 schema 库的通行做法）；
 * - 迁移只做结构变换，不做业务校验，校验留给 reviewImportedDoc；
 * - 遇到比当前版本新的 DSL 不猜：给一条 error 诊断，由调用方决定要不要提示"请升级应用"。
 *
 * 加 v2 的步骤：写 `migrateV1ToV2`、把它登记进 MIGRATIONS、DSL_VERSION 加 1。
 */

export type DslMigration = (dsl: FormDsl) => FormDsl;

/** 版本号 → 把该版本升到下一版的函数 */
const MIGRATIONS: Record<number, DslMigration> = {
  // 1: migrateV1ToV2,
};

export interface MigrateResult {
  dsl: FormDsl;
  diagnostics: DslDiagnostic[];
  /** 实际走了几步迁移；0 表示本来就是当前版本 */
  steps: number;
}

export function migrateDsl(input: unknown): MigrateResult {
  const diagnostics: DslDiagnostic[] = [];
  if (!input || typeof input !== 'object') {
    return { dsl: input as FormDsl, diagnostics: [{ level: 'error', code: 'dsl/not-object', message: 'DSL 不是对象' }], steps: 0 };
  }
  let dsl = input as FormDsl;
  let version = typeof dsl.version === 'number' ? dsl.version : 0;
  if (version === 0) {
    // 完全没写版本的：按最老的 v1 处理（早期手写文件常见）
    diagnostics.push({ level: 'warning', code: 'dsl/assume-v1', message: '没有 version，按 v1 处理' });
    dsl = { ...dsl, version: 1 };
    version = 1;
  }
  if (version > DSL_VERSION) {
    diagnostics.push({
      level: 'error',
      code: 'dsl/too-new',
      message: `DSL 版本 ${version} 比当前支持的 ${DSL_VERSION} 新，可能有不认识的字段。请升级应用后再导入。`,
    });
  }
  let steps = 0;
  while (version < DSL_VERSION) {
    const migrate = MIGRATIONS[version];
    if (!migrate) {
      diagnostics.push({ level: 'error', code: 'dsl/no-migration', message: `缺少 v${version} → v${version + 1} 的迁移` });
      break;
    }
    dsl = migrate(dsl);
    version += 1;
    dsl.version = version;
    steps += 1;
  }
  if (steps > 0) diagnostics.push({ level: 'info', code: 'dsl/migrated', message: `已从 v${version - steps} 升级到 v${version}` });
  return { dsl, diagnostics, steps };
}

/** 测试和文档用：当前版本是否有迁移缺口 */
export function hasMigrationGap(fromVersion: number): boolean {
  for (let v = fromVersion; v < DSL_VERSION; v++) if (!MIGRATIONS[v]) return true;
  return false;
}
