import type { ComponentType } from 'react';
import { EditOutlined } from '@ant-design/icons';
import { Button, Checkbox, DatePicker, Input, InputNumber, Radio, Rate, Select, Switch, TimePicker } from 'antd';
import { FormControlType } from '@/spec';
import type { FormControl, SheetViewType } from '@/spec/types';
import type { CSSProperties } from 'react';
import { IconFont } from '../IconFont';
import { getControlName, resolveOptionLabels, type DataLocale } from '../../model/options';
import { isPluginType } from '../../plugins/registry';
import { PluginDesignWidget } from './pluginRender';

/**
 * 设计态控件：按真实控件的**正常外观**渲染，只是不接收输入。
 *
 * 早先这里每个控件都挂 antd 的 `disabled`，结果整个画布一片灰——antd 的禁用态会把
 * 文字压到 25% 不透明度、背景变灰灰，用户在画布上看不出字段填起来是什么样，
 * 自定义 CSS 也被禁用态的灰色盖掉大半。对标简道云实测（2026-12）：设计态用的是
 * **全彩的真实控件**，"不可输入"由容器层拦截，选中态靠外层淡青底色 + 悬浮工具条表达。
 *
 * 所以现在：
 * - 组件本身不挂 `disabled`，正常显示占位符和默认值；
 * - 整个内容包在 `.fd-design-widget` 里，那一层 `pointer-events: none` + `user-select: none`，
 *   鼠标点不进去、拖不动文字，但外观完全不受影响；
 * - 系统自动填的字段（单据号、创建时间……）用浅色胶囊 `--auto` 表示"系统给值"，
 *   这是语义上的区分，不是"禁用"。
 */

export interface DesignWidgetProps {
  control: FormControl;
  view: SheetViewType;
  locale: DataLocale;
}

type Widget = ComponentType<DesignWidgetProps>;

/** 控件配置的默认值：文本类直接显示出来，画布上就能看出填好是什么样 */
function defaultText(control: FormControl): string {
  const value = control.options.defaultValue;
  if (value == null || value === '' || value === 'none') return '';
  if (Array.isArray(value)) return value.map((item) => String(item)).join('、');
  if (typeof value === 'object') return '';
  return String(value);
}

/** 选项类控件的默认选择：单选是一个值，多选是一组 */
function defaultList(control: FormControl): string[] {
  const value = control.options.defaultValue;
  if (Array.isArray(value)) return value.map((item) => String(item));
  if (typeof value === 'string' && value) return [value];
  return [];
}

function text(props: DesignWidgetProps) {
  const { control } = props;
  return (
    <Input
      value={defaultText(control)}
      placeholder={String(control.options.placeholder || '请输入')}
      maxLength={typeof control.options.maxLength === 'number' ? control.options.maxLength : undefined}
      readOnly
    />
  );
}

/** 系统字段（单据号、单据状态）：浅色胶囊表示"系统自动给值"，不是禁用 */
function autoFilled(text: string) {
  return <div className="fd-auto-value">{text}</div>;
}

/** 日期时间（创建时间、修改时间） */
function datetime() {
  return <DatePicker style={{ width: '100%' }} placeholder="系统自动记录" format="YYYY-MM-DD HH:mm" showTime open={false} />;
}

function textarea(props: DesignWidgetProps) {
  const { control } = props;
  return (
    <Input.TextArea
      rows={3}
      value={defaultText(control)}
      placeholder={String(control.options.placeholder || '请输入')}
      readOnly
    />
  );
}

function date(props: DesignWidgetProps) {
  const { control } = props;
  const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : 'YYYY-MM-DD';
  return <DatePicker style={{ width: '100%' }} placeholder="请选择日期" format={format} open={false} />;
}

function time(props: DesignWidgetProps) {
  const { control } = props;
  const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : 'HH:mm';
  return <TimePicker style={{ width: '100%' }} placeholder="请选择时间" format={format} open={false} />;
}

function number(props: DesignWidgetProps) {
  const { control } = props;
  const raw = control.options.defaultValue;
  return (
    <InputNumber
      style={{ width: '100%' }}
      placeholder="请输入"
      value={typeof raw === 'number' ? raw : typeof raw === 'string' && raw !== '' && !Number.isNaN(Number(raw)) ? Number(raw) : null}
      precision={typeof control.options.precision === 'number' ? control.options.precision : undefined}
      readOnly
    />
  );
}

function radio(props: DesignWidgetProps) {
  const { control, locale } = props;
  const labels = resolveOptionLabels(control, locale);
  const vertical = control.options.direction === 'vertical';
  return (
    <Radio.Group
      value={defaultList(control)[0] ?? null}
      className={vertical ? 'fd-options fd-options--vertical' : 'fd-options'}
      // 用只读替代禁用：视觉不变，点击由外层 pointer-events 拦住
      disabled={false}
    >
      {labels.map((label) => (
        <Radio key={label} value={label}>
          {label}
        </Radio>
      ))}
    </Radio.Group>
  );
}

function checkbox(props: DesignWidgetProps) {
  const { control, locale } = props;
  const labels = resolveOptionLabels(control, locale);
  const vertical = control.options.direction === 'vertical';
  return (
    <Checkbox.Group value={defaultList(control)} className={vertical ? 'fd-options fd-options--vertical' : 'fd-options'}>
      {labels.map((label) => (
        <Checkbox key={label} value={label}>
          {label}
        </Checkbox>
      ))}
    </Checkbox.Group>
  );
}

function dropdown(props: DesignWidgetProps) {
  const { control, locale } = props;
  const labels = resolveOptionLabels(control, locale);
  const multiple = control.type === FormControlType.DropdownMulti;
  const selected = defaultList(control);
  return (
    <Select
      style={{ width: '100%' }}
      mode={multiple ? 'multiple' : undefined}
      placeholder={String(control.options.emptyValue || '请选择')}
      value={multiple ? selected : (selected[0] ?? null)}
      open={false}
      options={labels.map((label) => ({ value: label, label }))}
    />
  );
}

function logic(props: DesignWidgetProps) {
  const { control } = props;
  const on = control.options.defaultValue === true || control.options.defaultValue === 'true';
  return <Switch checked={on} />;
}

function attachment() {
  return (
    <div className="fd-placeholder-box">
      <IconFont type="h-icon-all-upload-o" />
      <span>点击上传附件</span>
    </div>
  );
}

function image() {
  return (
    <div className="fd-placeholder-box">
      <IconFont type="h-icon-all-add-big" />
      <span>点击上传图片</span>
    </div>
  );
}

function signature() {
  return (
    <div className="fd-placeholder-box fd-placeholder-box--tall">
      <EditOutlined />
      <span>点击手写签名</span>
    </div>
  );
}

function location() {
  return (
    <Input placeholder="请选择地址" suffix={<IconFont type="h-icon-all-get-address-o" className="fd-widget-icon" />} readOnly />
  );
}

/** 选人类控件的可选范围：用户自己加的看 options.selectType，系统字段（创建人、拥有者部门等）是固定的 */
type StaffKind = 'user' | 'org' | 'mixed';

const SYSTEM_STAFF_KIND: Partial<Record<FormControlType, StaffKind>> = {
  [FormControlType.CreateBy]: 'user',
  [FormControlType.ModifyBy]: 'user',
  [FormControlType.OwnerId]: 'user',
  [FormControlType.CreateByParentId]: 'org',
  [FormControlType.OwnerParentId]: 'org',
};

const STAFF_META: Record<StaffKind, { placeholder: string; icon: string }> = {
  user: { placeholder: '请选择人员', icon: 'h-icon-all-add-user-o' },
  org: { placeholder: '请选择部门', icon: 'h-icon-all-department-single-se' },
  mixed: { placeholder: '请选择人员或部门', icon: 'h-icon-all-a-Mixedselection-o' },
};

function staff(props: DesignWidgetProps) {
  const { control } = props;
  const selectType = control.options.selectType;
  const kind: StaffKind =
    SYSTEM_STAFF_KIND[control.type as FormControlType] ?? (selectType === 'user' ? 'user' : selectType === 'org' ? 'org' : 'mixed');
  const meta = STAFF_META[kind];
  return <Input placeholder={meta.placeholder} suffix={<IconFont type={meta.icon} className="fd-widget-icon" />} readOnly />;
}

/** 分组标题 */
function groupTitle(props: DesignWidgetProps) {
  return <h3 className="fd-group-title">{getControlName(props.control, props.locale)}</h3>;
}

/** 表单标题：字号、颜色、对齐来自 styleInfo */
function formTitle(props: DesignWidgetProps) {
  const style = props.control.options.styleInfo as TitleStyle | undefined;
  const name = getControlName(props.control, props.locale);
  if (!style) return <h2 className="fd-form-title">{name}</h2>;
  const css: CSSProperties = {
    minHeight: typeof style.height === 'number' ? style.height * 32 : undefined,
    color: style.textColor || undefined,
    fontSize: typeof style.fontSize === 'number' ? style.fontSize : undefined,
    fontWeight: style.blod ? 700 : style.italic ? 500 : 600,
    fontStyle: style.italic ? 'italic' : undefined,
    textAlign: (style.textAlign as CSSProperties['textAlign']) || 'center',
    backgroundImage: style.bgImg ? `url(${style.bgImg})` : undefined,
    backgroundSize: 'cover',
    backgroundPosition: 'center',
    lineHeight: typeof style.height === 'number' && style.height > 1 ? `${style.height * 32}px` : undefined,
  };
  return (
    <h2 className="fd-form-title" style={css}>
      {name}
    </h2>
  );
}

interface TitleStyle {
  height?: number;
  bgColor?: string;
  bgImg?: string;
  textAlign?: string;
  fontSize?: number;
  textColor?: string;
  blod?: boolean;
  italic?: boolean;
}

/** 描述说明 */
function description(props: DesignWidgetProps) {
  return <div className="fd-description">{getControlName(props.control, props.locale)}</div>;
}

function divider() {
  return <div className="fd-divider" />;
}

/** 地址：省 / 市 / 区（原版 locationType，如 pp-cc-aa），可以再带详细地址 */
function address(props: DesignWidgetProps) {
  const { control } = props;
  const withDetail = String(control.options.addressDetail) === 'true';
  return (
    <div className="fd-stack">
      <Input placeholder={String(control.options.emptyValue || '请选择')} suffix={<IconFont type="h-icon-all-get-address-o" className="fd-widget-icon" />} readOnly />
      {withDetail && <Input placeholder="请输入详细地址" readOnly />}
    </div>
  );
}

/** 日期区间 / 时间区间 */
function dateRange({ control }: DesignWidgetProps) {
  const format = typeof control.options.format === 'string' && control.options.format ? control.options.format : 'YYYY-MM-DD';
  if (control.type === FormControlType.TimeRange) {
    return <TimePicker.RangePicker style={{ width: '100%' }} placeholder={['开始时间', '结束时间']} format={format} open={false} />;
  }
  return <DatePicker.RangePicker style={{ width: '100%' }} placeholder={['开始日期', '结束日期']} format={format} open={false} />;
}

/** 数值区间 */
function numberRange() {
  return (
    <div className="fd-range">
      <InputNumber placeholder="最小值" readOnly />
      <span className="fd-range__sep">—</span>
      <InputNumber placeholder="最大值" readOnly />
    </div>
  );
}

function rate(props: DesignWidgetProps) {
  const { control } = props;
  const raw = control.options.defaultValue;
  return <Rate count={Number(control.options.max) || 5} value={typeof raw === 'number' ? raw : 0} />;
}

/** 审批意见：一块填写意见的区域，可以带附件和手写签名 */
function approvalOpinion(props: DesignWidgetProps) {
  const { control } = props;
  const extras = [
    control.options.showUpload ? '附件' : '',
    control.options.showSignature ? '手写签名' : '',
  ].filter(Boolean);
  return (
    <div className="fd-placeholder-box fd-placeholder-box--tall fd-placeholder-box--start">
      <IconFont type="h-icon-all-edit-o" />
      <span>审批意见</span>
      {extras.length > 0 && <span className="fd-placeholder-box__note">（{extras.join(' + ')}）</span>}
    </div>
  );
}

/** 关联表单 / 关联多选 / 关联引用：一个带图标的选择框 */
function relevance(props: DesignWidgetProps) {
  const { control } = props;
  const multi = control.type === FormControlType.RelevanceFormEx;
  const reference = control.type === FormControlType.RelevanceData;
  const icon = reference ? 'h-icon-all-data-reference-o' : 'h-icon-all-form-related-o';
  const placeholder = reference ? '引用关联单据的数据' : multi ? '请选择关联表单（可多选）' : '请选择关联表单';
  return <Input placeholder={placeholder} suffix={<IconFont type={icon} className="fd-widget-icon" />} readOnly />;
}

/** 计算公式：结果由公式算出来，只读 */
function formula() {
  return <Input placeholder="计算结果（自动计算）" suffix={<IconFont type="h-icon-all-hanshushezhi" className="fd-widget-icon" />} readOnly />;
}

/** 关联查询：运行时是一张关联过来的单据列表 */
function reverseRelevance() {
  return (
    <div className="fd-placeholder-box fd-placeholder-box--tall fd-placeholder-box--start">
      <IconFont type="h-icon-all-file-searching-o" />
      <span>关联查询列表</span>
      <span className="fd-placeholder-box__note">（运行时显示关联的单据）</span>
    </div>
  );
}

/** 按钮：颜色、尺寸取自属性 */
function button(props: DesignWidgetProps) {
  const { control } = props;
  const size = typeof control.options.buttonSize === 'number' ? (control.options.buttonSize > 60 ? 'large' : control.options.buttonSize < 40 ? 'small' : 'middle') : 'middle';
  const color = typeof control.options.buttonColor === 'string' && control.options.buttonColor ? control.options.buttonColor : '#2970ff';
  return (
    <div className="fd-stack fd-stack--center">
      <Button
        size={size}
        tabIndex={-1}
        style={{ background: color, borderColor: color, color: typeof control.options.textColor === 'string' && control.options.textColor ? control.options.textColor : '#fff' }}
      >
        {getControlName(control, props.locale)}
      </Button>
    </div>
  );
}

function placeholderBox(icon: string, text: string, tall = false) {
  return () => (
    <div className={`fd-placeholder-box fd-placeholder-box--start ${tall ? 'fd-placeholder-box--tall' : ''}`}>
      <IconFont type={icon} />
      <span>{text}</span>
    </div>
  );
}

/** 还没有专门写设计态组件的控件：统一用一个输入框示意 */
function generic(props: DesignWidgetProps) {
  return <Input placeholder={getControlName(props.control, props.locale)} readOnly />;
}

const widgets: Partial<Record<FormControlType, Widget>> = {
  [FormControlType.Text]: text,
  [FormControlType.Phone]: text,
  [FormControlType.Url]: text,
  [FormControlType.Textarea]: textarea,
  [FormControlType.Date]: date,
  [FormControlType.Time]: time,
  [FormControlType.Number]: number,
  [FormControlType.Radio]: radio,
  [FormControlType.Checkbox]: checkbox,
  [FormControlType.Dropdown]: dropdown,
  [FormControlType.DropdownMulti]: dropdown,
  [FormControlType.Logic]: logic,
  [FormControlType.Attachment]: attachment,
  [FormControlType.Image]: image,
  [FormControlType.Signature]: signature,
  [FormControlType.Location]: location,
  [FormControlType.StaffSelector]: staff,
  [FormControlType.StaffMultiSelector]: staff,
  [FormControlType.DepartmentSelector]: staff,
  [FormControlType.DepartmentMultiSelector]: staff,
  [FormControlType.StaffDeptMixed]: staff,
  // 系统字段：浅色胶囊表示"系统自动给值"
  [FormControlType.SequenceNo]: () => autoFilled('系统自动生成'),
  [FormControlType.SequenceStatus]: () => autoFilled('草稿 / 进行中 / 已完成'),
  [FormControlType.CreatedTime]: datetime,
  [FormControlType.ModifiedTime]: datetime,
  [FormControlType.Group]: groupTitle,
  [FormControlType.Title]: formTitle,
  [FormControlType.Description]: description,
  [FormControlType.DivisionLine]: divider,
  [FormControlType.Address]: address,
  [FormControlType.DateRange]: dateRange,
  [FormControlType.TimeRange]: dateRange,
  [FormControlType.NumberRange]: numberRange,
  [FormControlType.Rate]: rate,
  [FormControlType.ApprovalOpinion]: approvalOpinion,
  [FormControlType.RelevanceForm]: relevance,
  [FormControlType.RelevanceFormEx]: relevance,
  [FormControlType.RelevanceData]: relevance,
  [FormControlType.Formula]: formula,
  [FormControlType.ReverseRelevance]: reverseRelevance,
  [FormControlType.Button]: button,
  [FormControlType.Ocr]: placeholderBox('h-icon-all-ocr-stroke', '文字识别（拍照或上传图片后自动识别）'),
  [FormControlType.ElectronicSign]: placeholderBox('h-icon-all-backlog_o', '电子签章', true),
  [FormControlType.AI]: placeholderBox('h-icon-all-ai1', 'AI 控件（按配置调用 AI）'),
  [FormControlType.AIFill]: placeholderBox('h-icon-all-magicstick-o', 'AI 智能填充（一键带出其它字段）'),
  [FormControlType.Html]: placeholderBox('h-icon-all-source-code', '富文本 / HTML 内容'),
};

export function DesignWidget(props: DesignWidgetProps) {
  // 不可交互由这一层统一拦截（pointer-events），控件本身保持真实外观，见文件头部说明
  return (
    <div className="fd-design-widget">
      <DesignWidgetInner {...props} />
    </div>
  );
}

function DesignWidgetInner(props: DesignWidgetProps) {
  // 扩展控件交给插件自己的设计态组件；同样被外层的 .fd-design-widget 拦住交互
  if (isPluginType(props.control.type)) return <PluginDesignWidget control={props.control} view={props.view} locale={props.locale} />;
  const Widget = widgets[props.control.type as FormControlType] ?? generic;
  return <Widget {...props} />;
}
