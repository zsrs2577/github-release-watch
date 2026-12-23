/**
 * 列表复选框选择语义（与桌面文件管理器一致）：
 * - 普通点击：只选中当前项；再次点击唯一选中的当前项则取消选择；
 * - Ctrl（macOS 为 Cmd）点击：切换当前项，保留其余选择，并把它记为新的锚点；
 * - Shift 点击：以最近一次点击（Ctrl 点击优先）的项为锚点，按当前页顺序选中闭区间，
 *   替换原有选择；之后 Ctrl 点击继续在当前选择上扩展/收缩。
 */

export interface CheckboxSelection {
  selected: number[]
  anchor: number | null
}

export interface CheckboxModifiers {
  ctrl: boolean
  shift: boolean
}

export function resolveCheckboxSelection(
  current: number[],
  anchor: number | null,
  target: number,
  orderedIds: number[],
  modifiers: CheckboxModifiers,
): CheckboxSelection {
  const targetIndex = orderedIds.indexOf(target)
  if (targetIndex < 0) return { selected: current, anchor }
  const anchorIndex = anchor === null ? -1 : orderedIds.indexOf(anchor)
  if (modifiers.shift && anchorIndex >= 0) {
    const start = Math.min(anchorIndex, targetIndex)
    const end = Math.max(anchorIndex, targetIndex)
    return { selected: orderedIds.slice(start, end + 1), anchor }
  }
  if (modifiers.ctrl) {
    const selected = current.includes(target)
      ? current.filter((id) => id !== target)
      : [...current, target]
    return { selected, anchor: target }
  }
  // 普通点击：未设置锚点时点击已选中的多项之一也收敛为单选；唯一选中项再次点击则取消。
  if (current.length === 1 && current[0] === target) {
    return { selected: [], anchor: null }
  }
  return { selected: [target], anchor: target }
}
