<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

interface TocField {
  key: string
  label: string
}

interface TocGroup {
  key: string
  title: string
  targetId: string
  fields: TocField[]
}

interface TocTarget {
  id: string
  groupKey: string
  fieldKey: string
}

const props = defineProps<{
  groups: TocGroup[]
}>()

const activeGroupKey = ref('')
const activeFieldKey = ref('')
let scrollFrame = 0

/** 鼠标离开分组后，子项展开状态继续保留的时长（毫秒），避免刚移开就缩回。 */
const LEAVE_RETENTION_MS = 1500

/** 鼠标当前悬停的分组；与延迟保留集合共同决定子项是否展开。 */
const hoverGroupKey = ref('')
/** 鼠标刚离开、仍在保留期内的分组集合。 */
const lingeringGroupKeys = ref<Set<string>>(new Set())
const lingeringTimers = new Map<string, number>()

let settleTimer = 0
/** 点击导引后的平滑滚动期间暂停按滚动位置切换展开项，避免经过的分组反复展开/折叠。 */
let suppressScrollSync = false

const targets = computed<TocTarget[]>(() => {
  const result: TocTarget[] = []
  for (const group of props.groups) {
    result.push({ id: group.targetId, groupKey: group.key, fieldKey: '' })
    for (const field of group.fields) {
      result.push({ id: `setting-${field.key}`, groupKey: group.key, fieldKey: field.key })
    }
  }
  return result
})

function getScrollOffset(): number {
  // 布局改为纯左侧栏后不再有横向顶栏，只需要考虑吸顶的工具条。
  const toolbar = document.querySelector<HTMLElement>('.settings-toolbar')
  const toolbarHeight = toolbar?.getBoundingClientRect().height ?? 0
  return toolbarHeight + 36
}

function updateActive(): void {
  if (targets.value.length === 0) return
  const threshold = getScrollOffset() + 8
  let current = targets.value[0]
  for (const target of targets.value) {
    const element = document.getElementById(target.id)
    if (!element) continue
    if (element.getBoundingClientRect().top <= threshold) {
      current = target
    } else {
      break
    }
  }
  const documentElement = document.documentElement
  if (window.innerHeight + window.scrollY >= documentElement.scrollHeight - 4) {
    current = targets.value[targets.value.length - 1]
  }
  activeGroupKey.value = current.groupKey
  activeFieldKey.value = current.fieldKey
}

function handleScroll(): void {
  if (scrollFrame) return
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0
    if (suppressScrollSync) {
      scheduleScrollSettle()
      return
    }
    updateActive()
  })
}

function jumpTo(targetId: string, groupKey: string, fieldKey = ''): void {
  const element = document.getElementById(targetId)
  if (!element) return
  activeGroupKey.value = groupKey
  activeFieldKey.value = fieldKey
  suppressScrollSync = true
  scheduleScrollSettle()
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  window.scrollTo({
    top: Math.max(0, element.getBoundingClientRect().top + window.scrollY - getScrollOffset()),
    behavior: reduceMotion ? 'auto' : 'smooth',
  })
}

function scheduleScrollSettle(): void {
  if (settleTimer) window.clearTimeout(settleTimer)
  settleTimer = window.setTimeout(() => {
    settleTimer = 0
    suppressScrollSync = false
    updateActive()
  }, 180)
}

function setLingering(key: string, value: boolean): void {
  const next = new Set(lingeringGroupKeys.value)
  if (value) next.add(key)
  else next.delete(key)
  lingeringGroupKeys.value = next
}

function clearLingeringTimer(key: string): void {
  const timer = lingeringTimers.get(key)
  if (timer !== undefined) {
    window.clearTimeout(timer)
    lingeringTimers.delete(key)
  }
}

function handleGroupEnter(key: string): void {
  clearLingeringTimer(key)
  setLingering(key, false)
  hoverGroupKey.value = key
}

function handleGroupLeave(key: string): void {
  if (hoverGroupKey.value === key) hoverGroupKey.value = ''
  // 离开后保留一段时间再折叠，给用户留出定位和点击子项的时间。
  setLingering(key, true)
  clearLingeringTimer(key)
  lingeringTimers.set(
    key,
    window.setTimeout(() => {
      lingeringTimers.delete(key)
      if (hoverGroupKey.value !== key) setLingering(key, false)
    }, LEAVE_RETENTION_MS),
  )
}

function isGroupExpanded(key: string): boolean {
  return hoverGroupKey.value === key || lingeringGroupKeys.value.has(key)
}

onMounted(() => {
  updateActive()
  window.addEventListener('scroll', handleScroll, { passive: true })
  window.addEventListener('resize', handleScroll)
})

onBeforeUnmount(() => {
  window.removeEventListener('scroll', handleScroll)
  window.removeEventListener('resize', handleScroll)
  if (scrollFrame) window.cancelAnimationFrame(scrollFrame)
  if (settleTimer) window.clearTimeout(settleTimer)
  for (const timer of lingeringTimers.values()) window.clearTimeout(timer)
  lingeringTimers.clear()
})
</script>

<template>
  <aside class="settings-toc" aria-label="设置导航">
    <div class="settings-toc-head">
      <span class="settings-toc-title">设置导航</span>
      <span class="settings-toc-note">快速跳转</span>
    </div>
    <nav class="settings-toc-tree">
      <div
        v-for="group in groups"
        :key="group.key"
        class="toc-group"
        :class="{
          'is-active': activeGroupKey === group.key,
          'is-expanded': isGroupExpanded(group.key),
        }"
        @mouseenter="handleGroupEnter(group.key)"
        @mouseleave="handleGroupLeave(group.key)"
      >
        <button
          type="button"
          class="toc-group-btn"
          :aria-current="activeGroupKey === group.key ? 'true' : undefined"
          @click="jumpTo(group.targetId, group.key)"
        >
          <span class="toc-group-title">{{ group.title }}</span>
          <span class="toc-count">{{ group.fields.length }}</span>
        </button>
        <ul class="toc-children">
          <li v-for="field in group.fields" :key="field.key">
            <button
              type="button"
              class="toc-field-btn"
              :class="{ 'is-active': activeFieldKey === field.key }"
              :aria-current="activeFieldKey === field.key ? 'location' : undefined"
              @click="jumpTo(`setting-${field.key}`, group.key, field.key)"
            >
              {{ field.label }}
            </button>
          </li>
        </ul>
      </div>
    </nav>
  </aside>
</template>

<style scoped>
.settings-toc {
  position: sticky;
  top: 20px;
  align-self: start;
  max-height: calc(100vh - 40px);
  overflow-y: auto;
  padding: 14px 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
  backdrop-filter: blur(8px);
}

.settings-toc-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 0 8px 10px;
  border-bottom: 1px solid var(--color-border);
  margin-bottom: 6px;
}

.settings-toc-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text);
}

.settings-toc-note {
  font-size: 11px;
  color: var(--color-text-muted);
}

.settings-toc-tree {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.toc-group-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  gap: 8px;
  padding: 7px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--color-text);
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.toc-group-btn:hover {
  background: var(--color-surface-muted);
}

.toc-group.is-active > .toc-group-btn {
  background: var(--color-accent-soft);
  color: var(--color-accent);
  font-weight: 600;
}

.toc-group-title {
  min-width: 0;
  overflow-wrap: anywhere;
}

.toc-count {
  flex: none;
  min-width: 20px;
  padding: 0 6px;
  border-radius: 999px;
  background: rgba(91, 101, 115, 0.1);
  color: var(--color-text-muted);
  font-size: 11px;
  font-weight: 400;
  text-align: center;
}

.toc-group.is-active .toc-count {
  background: rgba(31, 111, 235, 0.12);
  color: var(--color-accent);
}

.toc-children {
  list-style: none;
  margin: 0;
  padding: 0 0 4px 10px;
  border-left: 1px solid transparent;
  max-height: 0;
  overflow: hidden;
  opacity: 0;
  transition: max-height 0.22s ease, opacity 0.16s ease, border-color 0.16s ease;
}

.toc-group.is-active > .toc-children,
.toc-group.is-expanded > .toc-children,
.toc-group:focus-within > .toc-children {
  max-height: 760px;
  opacity: 1;
  border-left-color: var(--color-border);
}

.toc-field-btn {
  display: block;
  width: 100%;
  padding: 5px 8px;
  margin: 2px 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-text-muted);
  font-size: 12px;
  line-height: 1.45;
  text-align: left;
  overflow-wrap: anywhere;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.toc-field-btn:hover {
  background: var(--color-surface-muted);
  color: var(--color-text);
}

.toc-field-btn.is-active {
  background: rgba(31, 111, 235, 0.08);
  color: var(--color-accent);
  font-weight: 600;
}

@media (max-width: 1180px) {
  .settings-toc {
    display: none;
  }
}
</style>
