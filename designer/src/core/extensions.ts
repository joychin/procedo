/** 实例级扩展点装配（批 3；拍板 6）：propertySections / fieldOverrides。
 *
 * - 扩展 id 唯一：数组入参出现重复 id 在开发模式直接抛错（Record 形式键即 id，
 *   与 id 字段不一致也抛错），避免两个扩展互相覆盖还无人知晓。
 * - 核心以 `<Ext key={`${id}:${code}`} />` 渲染：每个扩展独立 hooks 边界、
 *   切换节点不残留上一节点的组件状态（不收裸 render(ctx) 函数）。
 * - updateProperties 语义（store.mutate 之上的一层浅合并）：对当前节点
 *   `properties` 做一层浅合并，值严格为 `undefined` 的键从结果对象删除；
 *   未传的兄弟扩展命名空间键保持不变。约定一个扩展只拥有 `properties` 下
 *   一个命名空间子键（如 `properties.acme_data_permission`）。
 */

import type {
  FieldOverride,
  FieldOverrideMap,
  NodePanelProps,
  PropertySectionExtension,
} from './contract'

/** 归一化扩展清单（数组或 Record 皆可），重复 id 或 Record 键与 id 不一致直接抛错。 */
export function normalizeExtensions(
  input: PropertySectionExtension[] | Record<string, PropertySectionExtension> | undefined,
): PropertySectionExtension[] {
  if (!input) return []
  const list: PropertySectionExtension[] = Array.isArray(input)
    ? input
    : Object.entries(input).map(([key, ext]) => {
        if (!ext || typeof ext !== 'object' || Array.isArray(ext)) {
          throw new Error(`extensions['${key}'] 必须是扩展配置对象`)
        }
        if (ext.id !== undefined && ext.id !== key) {
          throw new Error(`extensions Record 键 '${key}' 与扩展 id '${ext.id}' 不一致（请统一或删掉对象里的 id）`)
        }
        return { ...ext, id: key }
      })
  const seen = new Set<string>()
  for (const ext of list) {
    if (!ext || typeof ext !== 'object' || Array.isArray(ext)) {
      throw new Error('extensions 须为 PropertySectionExtension 数组或 Record<string, PropertySectionExtension>')
    }
    if (seen.has(ext.id)) {
      throw new Error(`extensions id 重复：'${ext.id}'（每个扩展须唯一 id，建议带业务命名空间如 'acme.data-permission'）`)
    }
    seen.add(ext.id)
  }
  return list
}

/** 扩展是否适用于当前节点（nodeKinds 白名单 + when 谓词）。 */
export function extensionApplies(
  ext: PropertySectionExtension,
  ctx: Pick<NodePanelProps, 'node' | 'spec'>,
): boolean {
  if (ext.nodeKinds && !ext.nodeKinds.includes(String(ctx.node.kind))) return false
  if (ext.when && !ext.when(ctx)) return false
  return true
}

/** 按插入位分组：beforeBuiltin 在内置 SchemaForm 之前，afterBuiltin（缺省）在其后。 */
export function splitByPlacement(sections: PropertySectionExtension[]): {
  before: PropertySectionExtension[]
  after: PropertySectionExtension[]
} {
  return {
    before: sections.filter((s) => s.placement === 'beforeBuiltin'),
    after: sections.filter((s) => s.placement !== 'beforeBuiltin'),
  }
}

/** 宿主 fieldOverrides 合并到内置覆盖之上（同字段名宿主优先）。 */
export function mergeFieldOverrides(
  builtin: Record<string, FieldOverride> | undefined,
  host: FieldOverrideMap | undefined,
): Record<string, FieldOverride> | undefined {
  if (!host || Object.keys(host).length === 0) return builtin
  return { ...builtin, ...host }
}
