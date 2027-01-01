import { beforeEach, describe, expect, it } from 'vitest';
import { FLOW_KEY, SHELL_KEY, readFlow, readShell, writeFlow, writeShell } from './sessionMemory';

describe('刷新恢复的本地记忆（读出来的值做形状校验，坏数据当没有）', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('shell：模式/打开对象读写往返', () => {
    writeShell({ mode: 'form', sheetCode: 'form_1', modelCode: null });
    expect(readShell()).toEqual({ mode: 'form', sheetCode: 'form_1', modelCode: null });
    writeShell({ mode: 'model', sheetCode: null, modelCode: 'expense' });
    expect(readShell()).toEqual({ mode: 'model', sheetCode: null, modelCode: 'expense' });
  });

  it('shell：未知模式 / 非 JSON → 当没有', () => {
    window.localStorage.setItem(SHELL_KEY, '{"mode":"weird"}');
    expect(readShell()).toBeNull();
    window.localStorage.setItem(SHELL_KEY, '{not json');
    expect(readShell()).toBeNull();
  });

  it('flow：文件按 fileName、库按 code；文件缺 fileName → 当没有', () => {
    writeFlow({ source: 'file', fileName: '04_expense_claim.json', code: 'expense_claim' });
    expect(readFlow()).toEqual({ source: 'file', fileName: '04_expense_claim.json', code: 'expense_claim' });
    writeFlow({ source: 'db', fileName: null, code: 'expense_claim' });
    expect(readFlow()).toEqual({ source: 'db', fileName: null, code: 'expense_claim' });
    window.localStorage.setItem(FLOW_KEY, '{"source":"file","code":"x","fileName":null}');
    expect(readFlow()).toBeNull();
    writeFlow(null);
    expect(readFlow()).toBeNull();
  });
});
