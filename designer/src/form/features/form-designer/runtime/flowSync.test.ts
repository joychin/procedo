import { describe, expect, it } from 'vitest';
import type { CompiledForm } from './compileForm';
import { missingFlowVariables } from './flowSync';

function compiled(props: Record<string, Record<string, unknown>>): CompiledForm {
  return {
    input: { type: 'object', properties: props, required: [] },
    form_layout: { version: 1, labelPosition: 'top', sections: [], fields: {} },
    diagnostics: [],
  };
}

describe('missingFlowVariables——表单字段 → 流程变量追加项', () => {
  it('Schema 类型映射为流程变量类型：string/number/boolean/array→list；标题作 label', () => {
    const out = missingFlowVariables(
      compiled({
        title: { type: 'string', title: '标题' },
        amount: { type: 'number', title: '金额' },
        urgent: { type: 'boolean', title: '加急' },
        items: { type: 'array', title: '明细', items: { type: 'object', properties: {} } },
        memo: { type: 'string' },
      }),
      [],
    );
    expect(out.additions).toEqual([
      { name: 'title', type: 'string', label: '标题' },
      { name: 'amount', type: 'number', label: '金额' },
      { name: 'urgent', type: 'boolean', label: '加急' },
      { name: 'items', type: 'list', label: '明细' },
      { name: 'memo', type: 'string', label: 'memo' },
    ]);
    expect(out.skipped).toEqual([]);
  });

  it('流程变量里已有的字段不再追加；不是合法标识符的名字进 skipped', () => {
    const out = missingFlowVariables(
      compiled({
        amount: { type: 'number', title: '金额' },
        'bad-name': { type: 'string', title: '带横杠' },
        '9starts': { type: 'string', title: '数字开头' },
        reason: { type: 'string', title: '事由' },
      }),
      [{ code: 'amount' }],
    );
    expect(out.additions.map((a) => a.name)).toEqual(['reason']);
    expect(out.skipped).toEqual(['bad-name', '9starts']);
  });

  it('字段全在流程里 → 空追加、空跳过（界面据此隐藏按钮）', () => {
    const out = missingFlowVariables(compiled({ amount: { type: 'number' } }), [{ code: 'amount' }]);
    expect(out.additions).toEqual([]);
    expect(out.skipped).toEqual([]);
  });
});
