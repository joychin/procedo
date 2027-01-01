/** 表单字段 → 流程变量：找出「表单有、流程变量还没有」的字段。
 *
 * 单向（流程 → 表单）在数据项面板里已有；这里补上反向：设计表单时新加的字段，
 * 经确认后追加成绑定流程的 variables——连线条件、取人公式就能引用它们。
 * 纯函数：输入=编译产物 + 现有流程变量；输出=待追加列表 + 被跳过的非法名。
 */

import type { CompiledForm } from './compileForm';
import type { FlowVariableAddition } from '@/data/api';

/** 流程变量名得能做 CEL 标识符（字母/下划线开头，其余字母数字下划线） */
const NAME_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;

function variableTypeOf(schemaType: unknown): FlowVariableAddition['type'] {
  switch (schemaType) {
    case 'number':
    case 'integer':
      return 'number';
    case 'boolean':
      return 'boolean';
    case 'array':
      return 'list';
    case 'object':
      return 'object';
    default:
      return 'string';
  }
}

export function missingFlowVariables(
  compiled: CompiledForm,
  flowItems: readonly { code: string }[],
): { additions: FlowVariableAddition[]; skipped: string[] } {
  const have = new Set(flowItems.map((item) => item.code));
  const additions: FlowVariableAddition[] = [];
  const skipped: string[] = [];
  for (const [name, property] of Object.entries(compiled.input.properties)) {
    if (have.has(name)) continue;
    if (!NAME_RE.test(name)) {
      skipped.push(name);
      continue;
    }
    const label = typeof property.title === 'string' && property.title ? property.title : name;
    additions.push({ name, type: variableTypeOf(property.type), label });
  }
  return { additions, skipped };
}