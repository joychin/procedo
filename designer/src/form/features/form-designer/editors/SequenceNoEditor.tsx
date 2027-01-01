import { DeleteOutlined, LeftOutlined, PlusOutlined, RightOutlined } from '@ant-design/icons';
import { Button, Checkbox, Dropdown, Input, InputNumber, Select, Space } from 'antd';
import { useMemo, useState } from 'react';
import { useTf } from '@/app/i18nUtils';
import type { ModalEditorComponent } from '@/ui/property/ModalHost';
import { useEditorContext } from './context';

/**
 * 单据号配置（原版的 sequenceNoModal）。
 * 单据号由几段拼成，每段是固定值 / 连接符 / 日期 / 数据项 / 流水号 / UID 中的一种，
 * 存在 options.seqNoSetting 里（JSON 字符串），与原版的数据结构一致。
 */

type SegmentType = 'CONSTANT' | 'DELIMITER' | 'DATE' | 'PROPERTY' | 'SEQNO' | 'UID';

interface SeqNoValue {
  startValue?: number;
  maxLength?: string | number;
  leftPad?: boolean;
  /** none / DAY / MONTH / YEAR / DATAITEM */
  resetDate?: string;
}

export interface SeqSegment {
  type: SegmentType;
  value: string | SeqNoValue;
}

const I18N = 'languages.Apps.formAttribute.seqSetting';
const ADD_I18N = 'shell.designer.seq.add';
const DATE_FORMATS = ['yyyy', 'yyyyMM', 'yyyyMMdd', 'yyyy-MM', 'yyyy-MM-dd', 'yyyy/MM', 'yyyy/MM/dd'];
const LENGTHS = ['4', '5', '6', '7', '8', '9', '10'];
const DELIMITERS = ['_', '-', '#'];
/** 这几种每条规则里最多一段 */
const SINGLE = new Set<SegmentType>(['DATE', 'PROPERTY', 'SEQNO', 'UID']);
const MAX_CONSTANT = 60;
const MAX_TOTAL = 200;

export function randomUid(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

const seqValue = (startValue = 1): SeqNoValue => ({ startValue, maxLength: '6', leftPad: true, resetDate: 'none' });

export function defaultSeqSegments(): SeqSegment[] {
  return [{ type: 'SEQNO', value: seqValue() }];
}

/** 读出 options.seqNoSetting 里的段。认不出来（空、坏了）就按"一段流水号"起步 */
export function parseSeqSegments(raw: unknown): SeqSegment[] {
  let list: unknown = raw;
  if (typeof list === 'string') {
    if (!list.trim()) return defaultSeqSegments();
    try {
      list = JSON.parse(list);
    } catch {
      return defaultSeqSegments();
    }
  }
  if (!Array.isArray(list)) return defaultSeqSegments();
  const segments = list
    .filter((item): item is SeqSegment => !!item && typeof item.type === 'string')
    .map((segment) => ({ type: segment.type, value: segment.value ?? '' }));
  return segments.length > 0 ? segments : defaultSeqSegments();
}

const pad2 = (n: number) => String(n).padStart(2, '0');

function dateText(format: string, now: Date): string {
  const yyyy = now.getFullYear();
  const MM = pad2(now.getMonth() + 1);
  const dd = pad2(now.getDate());
  return (
    {
      yyyy: String(yyyy),
      yyyyMM: `${yyyy}${MM}`,
      yyyyMMdd: `${yyyy}${MM}${dd}`,
      'yyyy-MM': `${yyyy}-${MM}`,
      'yyyy-MM-dd': `${yyyy}-${MM}-${dd}`,
      'yyyy/MM': `${yyyy}/${MM}`,
      'yyyy/MM/dd': `${yyyy}/${MM}/${dd}`,
    } as Record<string, string>
  )[format] ?? '';
}

/** 流水号的重置策略在当前规则下是否还说得通：按天重置要有"日"，按数据项重置要有数据项段 */
function resetApplies(reset: string | undefined, segments: SeqSegment[]): boolean {
  const dateFormat = segments.find((segment) => segment.type === 'DATE');
  const format = typeof dateFormat?.value === 'string' ? dateFormat.value : '';
  switch (reset) {
    case 'DAY':
      return format.includes('dd');
    case 'MONTH':
      return format.includes('MM');
    case 'YEAR':
      return format.includes('yyyy');
    case 'DATAITEM':
      return segments.some((segment) => segment.type === 'PROPERTY');
    default:
      return true;
  }
}

/** 用今天的日期、数据项名、开始值拼一个示例 */
export function seqExample(segments: SeqSegment[], nameOf: (code: string) => string, now: Date = new Date()): string {
  let text = '';
  for (const segment of segments) {
    const value = segment.value;
    switch (segment.type) {
      case 'CONSTANT':
      case 'DELIMITER':
        text += typeof value === 'string' ? value : '';
        break;
      case 'DATE':
        text += dateText(String(value), now);
        break;
      case 'PROPERTY': {
        const code = String(value);
        // 单据号本身在提交时才有值，示例里用"单据号"三个字占位
        text += code === 'sequence_no' ? '单据号' : (nameOf(code) || `[${code || '?'}]`);
        break;
      }
      case 'UID':
        text += typeof value === 'string' && value ? value : '3f9a1c6e8b2d4f01';
        break;
      case 'SEQNO': {
        const seq = typeof value === 'object' && value ? value : seqValue();
        const start = String(seq.startValue || 1);
        text += seq.leftPad === false ? start : start.padStart(Number(seq.maxLength) || 6, '0');
        break;
      }
      default:
        break;
    }
  }
  return text;
}

export const SequenceNoEditor: ModalEditorComponent = ({ values, commit }) => {
  const tf = useTf();
  const { dataItems } = useEditorContext();
  const [segments, setSegments] = useState<SeqSegment[]>(() => parseSeqSegments(values.seqNoSetting));

  const text = (key: string) => tf(`${I18N}.${key}`);
  const labelOf = useMemo(() => {
    const names = new Map(dataItems.map((item) => [item.code, item.name]));
    return (code: string) => names.get(code) ?? '';
  }, [dataItems]);

  const write = (next: SeqSegment[]) => {
    // 日期格式、数据项段变了之后，流水号原来的重置策略可能不再适用
    const normalized = next.map((segment) =>
      segment.type === 'SEQNO' && typeof segment.value === 'object' && segment.value && !resetApplies(segment.value.resetDate, next)
        ? { ...segment, value: { ...segment.value, resetDate: 'none' } }
        : segment,
    );
    setSegments(normalized);
    commit({ seqNoSetting: JSON.stringify(normalized) });
  };
  const update = (index: number, value: SeqSegment['value']) => write(segments.map((segment, i) => (i === index ? { ...segment, value } : segment)));
  const remove = (index: number) => write(segments.filter((_, i) => i !== index));
  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    if (target < 0 || target >= segments.length) return;
    const next = [...segments];
    [next[index], next[target]] = [next[target]!, next[index]!];
    write(next);
  };
  const add = (type: SegmentType) => {
    const value: SeqSegment['value'] = type === 'SEQNO' ? seqValue() : type === 'DATE' ? 'yyyyMMdd' : type === 'DELIMITER' ? '-' : type === 'UID' ? randomUid() : '';
    write([...segments, { type, value }]);
  };

  const example = seqExample(segments, labelOf);
  const dateFormat = segments.find((segment) => segment.type === 'DATE')?.value;
  const format = typeof dateFormat === 'string' ? dateFormat : '';
  const resetOptions = [
    { value: 'none', label: text('noReset') },
    ...(format.includes('dd') ? [{ value: 'DAY', label: text('DAY') }] : []),
    ...(format.includes('MM') ? [{ value: 'MONTH', label: text('MONTH') }] : []),
    ...(format.includes('yyyy') ? [{ value: 'YEAR', label: text('YEAR') }] : []),
    ...(segments.some((segment) => segment.type === 'PROPERTY') ? [{ value: 'DATAITEM', label: text('PROPERTY') }] : []),
  ];
  const addable = (['CONSTANT', 'DELIMITER', 'DATE', 'PROPERTY', 'SEQNO', 'UID'] as SegmentType[]).filter(
    (type) => !SINGLE.has(type) || !segments.some((segment) => segment.type === type),
  );

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      {segments.map((segment, index) => {
        const value = segment.value;
        const seq = typeof value === 'object' && value ? value : seqValue();
        const constant = typeof value === 'string' ? value : '';
        const constantError = constant.startsWith(' ') ? text('errorTip1') : constant.length > MAX_CONSTANT ? text('errorTip2') : '';
        return (
          <div key={index} className="fd-seq__row">
            <span className="fd-seq__type">{text(segment.type)}</span>
            <div className="fd-seq__fields">
              {segment.type === 'CONSTANT' && (
                <Input size="small" maxLength={MAX_CONSTANT + 1} value={constant} status={constantError ? 'error' : undefined} placeholder={text('constValue')} onChange={(e) => update(index, e.target.value)} />
              )}
              {segment.type === 'DELIMITER' && (
                <Select
                  size="small"
                  style={{ width: 180 }}
                  value={constant || '-'}
                  options={DELIMITERS.map((d) => ({ value: d, label: `${d}  ${text(d === '_' ? 'underline' : d === '-' ? 'midline' : 'wellNo')}` }))}
                  onChange={(next: string) => update(index, next)}
                />
              )}
              {segment.type === 'DATE' && (
                <Select size="small" style={{ width: 200 }} value={constant || 'yyyyMMdd'} options={DATE_FORMATS.map((f) => ({ value: f, label: `${text(f)}  ${f}` }))} onChange={(next: string) => update(index, next)} />
              )}
              {segment.type === 'PROPERTY' && (
                <Select
                  size="small"
                  showSearch
                  optionFilterProp="label"
                  style={{ width: 240 }}
                  placeholder={text('dataItemField')}
                  value={constant || null}
                  options={dataItems.map((item) => ({ value: item.code, label: `${item.name} [${item.code}]` }))}
                  onChange={(next: string | null) => update(index, next ?? '')}
                />
              )}
              {segment.type === 'UID' && <span className="fd-seq__uid">{constant}</span>}
              {segment.type === 'SEQNO' && (
                <>
                  <span className="fd-seq__label">{text('startValue')}</span>
                  <InputNumber size="small" min={1} precision={0} value={seq.startValue ?? 1} onChange={(next) => update(index, { ...seq, startValue: next ?? 1 })} />
                  <span className="fd-seq__label">{text('length')}</span>
                  <Select size="small" style={{ width: 72 }} value={String(seq.maxLength ?? '6')} options={LENGTHS.map((n) => ({ value: n, label: n }))} onChange={(next: string) => update(index, { ...seq, maxLength: next })} />
                  <Checkbox checked={seq.leftPad !== false} onChange={(e) => update(index, { ...seq, leftPad: e.target.checked })}>
                    {text('autoFillZero')}
                  </Checkbox>
                </>
              )}
            </div>
            <span className="fd-seq__tools">
              <Button size="small" type="text" icon={<LeftOutlined />} disabled={index === 0} onClick={() => move(index, -1)} />
              <Button size="small" type="text" icon={<RightOutlined />} disabled={index === segments.length - 1} onClick={() => move(index, 1)} />
              <Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => remove(index)} />
            </span>
            {constantError && <div className="fd-seq__error">{constantError}</div>}
          </div>
        );
      })}
      {segments.some((segment) => segment.type === 'SEQNO') && (
        <div className="fd-editor-row">
          <span className="fd-editor-row__label">{text('reset')}</span>
          <Select
            size="small"
            style={{ width: 160 }}
            value={(() => {
              const value = segments.find((segment) => segment.type === 'SEQNO')?.value;
              return (typeof value === 'object' && value?.resetDate) || 'none';
            })()}
            options={resetOptions}
            onChange={(next: string) => {
              const index = segments.findIndex((segment) => segment.type === 'SEQNO');
              const current = segments[index]!.value;
              update(index, { ...(typeof current === 'object' && current ? current : seqValue()), resetDate: next });
            }}
          />
        </div>
      )}

      <Dropdown
        menu={{ items: addable.map((type) => ({ key: type, label: text(type) })), onClick: ({ key }) => add(key as SegmentType) }}
        trigger={['click']}
        disabled={addable.length === 0}
      >
        <Button size="small" type="dashed" icon={<PlusOutlined />}>
          {tf(ADD_I18N)}
        </Button>
      </Dropdown>

      <div className="fd-seq__preview">
        {text('preview')}：<span className="fd-seq__example">{example}</span>
        {example.length > MAX_TOTAL && <span className="fd-seq__error">{text('errorTip4')}</span>}
      </div>
      <div className="fd-seq__hint">{text('updateTip')}</div>
    </Space>
  );
};
