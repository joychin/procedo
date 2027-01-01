/** 表单文档 → 运行时表单（input JSON Schema + form_layout v1）。
 *
 * 契约：docs/product/ui-system-design.md §6 表单双层模型；渲染与取值口径见
 * scaffold/templates/python-fastapi/static/pui/form.js（PUIForm）。
 * 纯函数、无时间戳：同一份文档任何时候编译出的字节相同（发布产物可比对）。
 *
 * 设计器保存/发布时把结果存进表单记录 ``compiled`` 字段；宿主经
 * ``GET /api/forms/{code}/runtime`` 取用，交给 PUIForm 渲染。流程定义的
 * ``definition.input`` 仍是引擎三边界的校验契约——本编译产物是展示层：
 * 字段（title/enum/required/widget/span）由画布上的控件编译而来。
 *
 * 落不进 PUIForm 词表的控件（多选、关联表单、图片……）不硬凑：跳过并产出诊断，
 * 设计器「运行时产物」页可见——改表单的人知道哪些字段运行时不会出现。
 */

import { FormControlType } from '@/spec/enums';
import type { DataItem, FormControl, SheetContent } from '@/spec/types';
import { localize, normalizeOptionsSet } from '../model/options';
import { boundDataItemName } from '../model/dataItems';
import { isPluginType, pluginIdOf } from '../plugins/registry';

// ---------- 产出类型（JSON 形状即契约） ----------

export interface RuntimeDiagnostic {
  level: 'warning' | 'error';
  /** 涉及的控件 key（表单级问题为 null） */
  key: string | null;
  code:
    | 'unsupported-control'
    | 'conditional-required'
    | 'options-unresolved'
    | 'duplicate-field'
    | 'empty-options'
    | 'empty-subtable';
  message: string;
}

export interface RuntimeLayoutField {
  widget: string;
  span: number;
  placeholder?: string;
  props?: Record<string, unknown>;
}

export interface RuntimeFormLayout {
  version: 1;
  labelPosition: 'top';
  sections: Array<{ key: string; title: string; keys: string[] }>;
  fields: Record<string, RuntimeLayoutField>;
}

export interface CompiledForm {
  input: {
    type: 'object';
    properties: Record<string, Record<string, unknown>>;
    required: string[];
  };
  form_layout: RuntimeFormLayout;
  diagnostics: RuntimeDiagnostic[];
}

// ---------- 映射表 ----------

interface ScalarShape {
  schema: Record<string, unknown>;
  widget: string;
}

/** 单值控件 → (JSON Schema 形状, PUIForm widget)。词表闭合（§6.2 / form.js WIDGETS）。 */
const SCALAR_SHAPES: Partial<Record<number, ScalarShape>> = {
  [FormControlType.Text]: { schema: { type: 'string' }, widget: 'input' },
  [FormControlType.Textarea]: { schema: { type: 'string' }, widget: 'textarea' },
  [FormControlType.Date]: { schema: { type: 'string', format: 'date' }, widget: 'date' },
  [FormControlType.Number]: { schema: { type: 'number' }, widget: 'number' },
  [FormControlType.Logic]: { schema: { type: 'boolean' }, widget: 'switch' },
  [FormControlType.Attachment]: {
    schema: { type: 'array', format: 'file', items: { type: 'string' } },
    widget: 'file',
  },
  [FormControlType.Phone]: { schema: { type: 'string' }, widget: 'input' },
  [FormControlType.Url]: { schema: { type: 'string' }, widget: 'input' },
  [FormControlType.Time]: { schema: { type: 'string' }, widget: 'input' },
  [FormControlType.StaffSelector]: { schema: { type: 'string' }, widget: 'user' },
  [FormControlType.DepartmentSelector]: { schema: { type: 'string' }, widget: 'user' },
  [FormControlType.Rate]: { schema: { type: 'number' }, widget: 'number' },
};

/** 枚举单值控件 → 统一落 select（PUIForm 的 select 是唯一可用的有选项控件；
 *  radio 虽在词表里但没有渲染分支，会退化成纯文本输入）。 */
const ENUM_WIDGETS: Partial<Record<number, string>> = {
  [FormControlType.Radio]: 'select',
  [FormControlType.Dropdown]: 'select',
};

/** 扩展插件 → 形状（插件注册表声明 dataItemType，值语义按插件 id 约定）。 */
const PLUGIN_SHAPES: Record<string, ScalarShape> = {
  'money-input': { schema: { type: 'number' }, widget: 'amount' },
  'rating-star': { schema: { type: 'number' }, widget: 'number' },
};

/** 系统控件（单据号 / 创建人 / 时间戳……）：宿主管理，不进 input。 */
const SYSTEM_CONTROLS = new Set<number>([
  100, 101, 102, 103, 104, 105, 106, 107, 108, 109,
]);

// control.type 是数字编码与 plugin:<id> 的联合类型——下列助手负责收窄后再查数字键表
function isSystemControl(type: FormControl['type']): boolean {
  return typeof type === 'number' && SYSTEM_CONTROLS.has(type);
}

function enumWidgetOf(type: FormControl['type']): string | undefined {
  return typeof type === 'number' ? ENUM_WIDGETS[type] : undefined;
}

// ---------- 遍历 ----------

type Entry = { kind: 'group'; title: string } | { kind: 'field'; key: string; control: FormControl };

/** 按画布顺序展开：嵌套容器 / 标签页拍平；分组标题作为分区边界。 */
function walkRows(
  rows: string[][] | undefined,
  controls: Record<string, FormControl>,
  out: Entry[],
): void {
  for (const row of rows ?? []) {
    for (const key of row) {
      const control = controls[key];
      if (!control) continue;
      switch (control.type) {
        case FormControlType.Group:
          out.push({ kind: 'group', title: controlName(control, key) });
          continue;
        case FormControlType.FormContainer:
          walkRows(control.layout, controls, out);
          continue;
        case FormControlType.Tabs:
          for (const panelKey of control.panels ?? []) {
            const panel = controls[panelKey];
            if (panel) walkRows(panel.layout, controls, out);
          }
          continue;
        case FormControlType.TabsPanel:
          walkRows(control.layout, controls, out);
          continue;
        default:
          out.push({ kind: 'field', key, control });
      }
    }
  }
}

function controlName(control: FormControl, fallback: string): string {
  return localize(
    control.options as { name?: unknown; name_i18n?: unknown },
    'zh',
    typeof control.options.dataItemName === 'string' && control.options.dataItemName
      ? control.options.dataItemName
      : fallback,
  );
}

function spanOf(control: FormControl, widget: string): number {
  const raw = Number(control.options.span);
  if (Number.isFinite(raw) && raw >= 1) return Math.min(24, Math.round(raw));
  // 与 PUIForm defaultSpan 同口径：整行型（textarea / subtable）24，其余 12
  return widget === 'textarea' || widget === 'subtable' ? 24 : 12;
}

function enumOptions(control: FormControl): { values: string[]; items: Array<{ label: string; value: string }> } {
  const set = normalizeOptionsSet(control.options.optionsSet ?? control.options.options);
  if (set.optionsType !== 'custom') return { values: [], items: [] };
  const items: Array<{ label: string; value: string }> = [];
  for (const item of set.custom) {
    const value = String(item.value ?? item.code ?? '').trim();
    if (!value) continue;
    const label = localize(item as { name?: unknown; name_i18n?: unknown }, 'zh', value);
    items.push({ label, value });
  }
  const values = [...new Set(items.map((item) => item.value))];
  return { values, items };
}

function defaultValueFor(type: unknown, raw: unknown): unknown {
  if (raw == null || raw === '' || raw === 'none' || raw === 'current') return undefined;
  if (type === 'boolean') return raw === true || raw === 'true';
  if (type === 'number') {
    const num = Number(raw);
    return Number.isFinite(num) ? num : undefined;
  }
  if (Array.isArray(raw)) return raw;
  return String(raw);
}

/** 子表列：PUIForm 行内只按 number / string 渲染输入框，其它类型一律降为 string。 */
function subtableSchema(control: FormControl, controls: Record<string, FormControl>): Record<string, unknown> {
  const properties: Record<string, Record<string, unknown>> = {};
  for (const colKey of control.columns ?? []) {
    const col = controls[colKey];
    if (!col) continue;
    if (isSystemControl(col.type)) continue;
    const name = boundDataItemName(col);
    if (!name) continue;
    const numeric = col.type === FormControlType.Number || col.type === FormControlType.Rate;
    properties[name] = { type: numeric ? 'number' : 'string', title: controlName(col, name) };
  }
  return { type: 'object', properties };
}

// ---------- 编译 ----------

export function compileForm(doc: SheetContent, schemaFields?: readonly DataItem[]): CompiledForm {
  const diagnostics: RuntimeDiagnostic[] = [];
  const properties: Record<string, Record<string, unknown>> = {};
  const required: string[] = [];
  const fields: Record<string, RuntimeLayoutField> = {};
  const sections: Array<{ key: string; title: string; keys: string[] }> = [];
  const seen = new Set<string>();
  // 模型字段（字段级规则）：字段级必填/默认值在这里和控件级合并——模型上配一次，
  // 所有用这个字段的表单在运行时都生效
  const fieldByCode = new Map((schemaFields ?? []).map((item) => [item.code, item]));

  const entries: Entry[] = [];
  walkRows(doc.layout, doc.controls, entries);

  let current = { key: 'main', title: '', keys: [] as string[] };
  const flush = () => {
    if (current.keys.length > 0) sections.push({ ...current, keys: [...current.keys] });
  };

  for (const entry of entries) {
    if (entry.kind === 'group') {
      flush();
      current = { key: `section_${sections.length + 1}`, title: entry.title || '分组', keys: [] };
      continue;
    }
    const { control, key } = entry;
    // 展示/布局/系统控件静默跳过；业务控件必须绑定数据项
    if (isSystemControl(control.type)) continue;
    const name = boundDataItemName(control);
    if (!name) continue;

    const title = controlName(control, name);
    if (seen.has(name)) {
      diagnostics.push({
        level: 'warning',
        key,
        code: 'duplicate-field',
        message: `「${title}」与前面的字段共用字段名 ${name}，重复的一份未编译`,
      });
      continue;
    }

    const built = buildField(control, name, title, doc.controls, diagnostics, fieldByCode.get(name));
    if (!built) continue;

    seen.add(name);
    properties[name] = built.property;
    if (built.required) required.push(name);
    const placeholder = typeof control.options.placeholder === 'string' ? control.options.placeholder.trim() : '';
    fields[name] = {
      widget: built.widget,
      span: spanOf(control, built.widget),
      ...(placeholder ? { placeholder } : {}),
      ...(built.props ? { props: built.props } : {}),
    };
    current.keys.push(name);
  }
  flush();

  // 没有任何分组标题时给一节无标题主页（与 §6.2「sections 缺省时全部字段归入无标题主区块」对齐；
  // 给出一节空 keys 的 main 让消费方只按 sections 读，不必处理「缺省」分叉）
  if (sections.length === 0) sections.push({ key: 'main', title: '', keys: [] });

  return {
    input: { type: 'object', properties, required },
    form_layout: { version: 1, labelPosition: 'top', sections, fields },
    diagnostics,
  };
}

interface BuiltField {
  property: Record<string, unknown>;
  widget: string;
  required: boolean;
  props?: Record<string, unknown>;
}

const isStaticTrue = (value: unknown): boolean => typeof value === 'string' && value.trim() === 'true';
const isConditional = (value: unknown): value is string =>
  typeof value === 'string' && value.trim() !== '' && value.trim() !== 'true' && value.trim() !== 'false';

function buildField(
  control: FormControl,
  name: string,
  title: string,
  controls: Record<string, FormControl>,
  diagnostics: RuntimeDiagnostic[],
  field?: DataItem,
): BuiltField | null {
  // 必填：控件级与模型字段级合并——任一静态 'true' 即必填；条件式如实告警而不是猜测
  const controlRule = control.options.requiredFormula;
  const fieldRule = field?.requiredFormula;
  const required = isStaticTrue(controlRule) || isStaticTrue(fieldRule);
  if (!required) {
    const conditional = isConditional(controlRule) ? controlRule : isConditional(fieldRule) ? fieldRule : null;
    if (conditional) {
      diagnostics.push({
        level: 'warning',
        key: control.key,
        code: 'conditional-required',
        message: `「${title}」的必填是条件规则（${conditional.trim()}），input.required 只收静态必填——运行时不会标红星`,
      });
    }
  }

  const type = control.type;

  // 子表
  if (type === FormControlType.Sheet) {
    const items = subtableSchema(control, controls);
    const cols = Object.keys(items.properties ?? {});
    if (cols.length === 0) {
      diagnostics.push({
        level: 'warning',
        key: control.key,
        code: 'empty-subtable',
        message: `子表「${title}」没有可渲染的列（列须绑定字段），不会出现在运行时表单里`,
      });
    }
    return {
      property: { type: 'array', title, items },
      widget: 'subtable',
      required,
    };
  }

  // 单值标量（扩展插件按插件 id 认形状；没登记的插件跳过并告警）
  let shape = typeof type === 'number' ? SCALAR_SHAPES[type] : undefined;
  if (!shape && isPluginType(type)) {
    const pluginId = pluginIdOf(type);
    shape = pluginId ? PLUGIN_SHAPES[pluginId] : undefined;
    if (!shape) {
      diagnostics.push({
        level: 'warning',
        key: control.key,
        code: 'unsupported-control',
        message: `扩展控件「${title}」(${String(type)}) 没有对应的运行时 widget，未生成字段`,
      });
      return null;
    }
  }
  // 枚举单值
  const enumWidget = enumWidgetOf(type);
  if (enumWidget) {
    const { values, items } = enumOptions(control);
    if (values.length === 0) {
      diagnostics.push({
        level: 'warning',
        key: control.key,
        code: 'options-unresolved',
        message: `「${title}」没有可选选项（数据字典/业务模型需要后端，或选项集为空），运行时下拉为空`,
      });
      return {
        property: { type: 'string', title },
        widget: enumWidget,
        required,
      };
    }
    return {
      property: { type: 'string', title, enum: values },
      widget: enumWidget,
      required,
      props: { options: items },
    };
  }
  if (!shape) {
    diagnostics.push({
      level: 'warning',
      key: control.key,
      code: 'unsupported-control',
      message: `控件「${title}」(${String(type)}) 没有对应的运行时 widget，未生成字段`,
    });
    return null;
  }

  const property: Record<string, unknown> = { ...shape.schema, title };
  // 默认值：控件级优先，没配时回落模型字段的默认值
  let defaultValue = defaultValueFor(shape.schema.type, control.options.defaultValue);
  if (defaultValue === undefined) defaultValue = defaultValueFor(shape.schema.type, field?.defaultValue);
  if (defaultValue !== undefined) property.default = defaultValue;
  return { property, widget: shape.widget, required };
}