/** 选项集的归一化：原版有 对象 / JSON 字符串 / "a;b;c" 三种写法。 */
export interface OptionItem {
  code?: string;
  value?: string;
  name?: string;
  name_i18n?: unknown;
  [key: string]: unknown;
}

export interface OptionsSet {
  optionsType: 'custom' | 'dictionary' | 'businessModel';
  custom: OptionItem[];
  dictionary: Record<string, unknown>;
  businessModel: Record<string, unknown>;
}

const EMPTY_SET: OptionsSet = { optionsType: 'custom', custom: [], dictionary: {}, businessModel: {} };

export function normalizeOptionsSet(value: unknown): OptionsSet {
  if (value && typeof value === 'object' && !Array.isArray(value) && 'optionsType' in value) {
    return { ...EMPTY_SET, ...(value as Partial<OptionsSet>) };
  }
  if (Array.isArray(value)) {
    return { ...EMPTY_SET, custom: value as OptionItem[] };
  }
  if (typeof value === 'string' && value.trim()) {
    const trimmed = value.trim();
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      try {
        return normalizeOptionsSet(JSON.parse(trimmed));
      } catch {
        // 不是合法 JSON，按分号分隔的字符串处理
      }
    }
    return {
      ...EMPTY_SET,
      custom: trimmed
        .split(';')
        .filter(Boolean)
        .map((item, i) => ({ code: `option${i + 1}`, value: item })),
    };
  }
  return { ...EMPTY_SET };
}
