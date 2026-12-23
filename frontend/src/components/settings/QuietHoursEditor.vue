<script setup lang="ts">
import { computed, ref } from 'vue'
import { NAlert, NButton, NCheckbox, NInput, NSelect, NTag } from 'naive-ui'
import type { QuietHoursDay, QuietHoursValue, QuietHoursWindow } from '../../api/types'

const props = defineProps<{
  value: QuietHoursValue | null
  disabled?: boolean
  enabled: boolean
  timezoneName: string
  timezoneNote?: string
}>()

const emit = defineEmits<{
  'update:value': [value: QuietHoursValue]
}>()

const dayOrder = ['0', '1', '2', '3', '4', '5', '6'] as const
const dayLabels: Record<string, string> = {
  '0': '周一',
  '1': '周二',
  '2': '周三',
  '3': '周四',
  '4': '周五',
  '5': '周六',
  '6': '周日',
}

function emptyDay(): QuietHoursDay {
  return { enabled: false, windows: [] }
}

const days = computed<Record<string, QuietHoursDay>>(() => {
  const source = props.value?.days ?? {}
  const result: Record<string, QuietHoursDay> = {}
  for (const key of dayOrder) {
    const item = source[key]
    result[key] = {
      enabled: Boolean(item?.enabled),
      windows: (item?.windows ?? []).map((window) => ({ ...window })),
    }
  }
  return result
})

const activeDayCount = computed(
  () => dayOrder.filter((key) => days.value[key]?.enabled).length,
)
const totalWindowCount = computed(() =>
  dayOrder.reduce((sum, key) => sum + (days.value[key]?.windows.length ?? 0), 0),
)

function emitDays(next: Record<string, QuietHoursDay>): void {
  emit('update:value', { days: next })
}

function patchDay(key: string, patch: Partial<QuietHoursDay>): void {
  const next: Record<string, QuietHoursDay> = {}
  for (const dayKey of dayOrder) next[dayKey] = days.value[dayKey]
  next[key] = { ...next[key], ...patch }
  emitDays(next)
}

function toggleEnabled(key: string, enabled: boolean): void {
  // 开启某天时若无时段，默认给一个 00:00:00–08:00:00，减少手工输入。
  const current = days.value[key]
  if (enabled && current.windows.length === 0) {
    patchDay(key, { enabled, windows: [{ start: '00:00:00', end: '08:00:00' }] })
    return
  }
  patchDay(key, { enabled })
}

function addWindow(key: string): void {
  const current = days.value[key]
  const last = current.windows[current.windows.length - 1]
  const start = last?.end && last.end !== '24:00:00' ? last.end : '00:00:00'
  patchDay(key, { windows: [...current.windows, { start, end: '24:00:00' }] })
}

function removeWindow(key: string, index: number): void {
  patchDay(key, { windows: days.value[key].windows.filter((_, i) => i !== index) })
}

function updateWindow(key: string, index: number, patch: Partial<QuietHoursWindow>): void {
  patchDay(key, {
    windows: days.value[key].windows.map((window, i) =>
      i === index ? { ...window, ...patch } : window,
    ),
  })
}

/** 从「来源星期」复制时段配置到选中的目标星期。 */
const syncSource = ref<string>('0')
const syncTargets = ref<string[]>([...dayOrder])
const syncIncludeEnabled = ref(true)

const dayOptions = dayOrder.map((key) => ({ label: dayLabels[key], value: key }))

function toggleSyncTarget(key: string, checked: boolean): void {
  if (checked) {
    if (!syncTargets.value.includes(key)) syncTargets.value = [...syncTargets.value, key]
    return
  }
  syncTargets.value = syncTargets.value.filter((item) => item !== key)
}

function selectAllTargets(): void {
  syncTargets.value = [...dayOrder]
}

function clearTargets(): void {
  syncTargets.value = []
}

function applySync(): void {
  const source = days.value[syncSource.value]
  if (!source) return
  const next: Record<string, QuietHoursDay> = {}
  for (const key of dayOrder) next[key] = days.value[key]
  for (const key of syncTargets.value) {
    if (key === syncSource.value) continue
    next[key] = {
      enabled: syncIncludeEnabled.value ? source.enabled : next[key].enabled,
      windows: source.windows.map((window) => ({ ...window })),
    }
  }
  emitDays(next)
}

/** 所有已启用的星期都套用同一组时段（常用：工作日统一禁止）。 */
function applyToWeekdays(): void {
  const weekdayKeys = ['0', '1', '2', '3', '4']
  const source = days.value[weekdayKeys.find((key) => days.value[key].enabled) ?? '0']
  if (!source || source.windows.length === 0) return
  const next: Record<string, QuietHoursDay> = {}
  for (const key of dayOrder) next[key] = days.value[key]
  for (const key of weekdayKeys) {
    next[key] = { enabled: true, windows: source.windows.map((window) => ({ ...window })) }
  }
  emitDays(next)
}

function clearAll(): void {
  const next: Record<string, QuietHoursDay> = {}
  for (const key of dayOrder) next[key] = emptyDay()
  emitDays(next)
}

const summaryText = computed(() => {
  if (!activeDayCount.value) return '未配置任何禁止审核时段'
  return `${activeDayCount.value} 天已启用，共 ${totalWindowCount.value} 个禁止时段`
})
</script>

<template>
  <div class="quiet-hours">
    <div class="quiet-hours-head">
      <div class="quiet-hours-switch">
        <div>
          <strong>{{ enabled ? '禁止时段已开启' : '禁止时段已关闭' }}</strong>
          <p class="muted small">
            开启后，落在下列时间段内的审核任务会保持排队，等到时段结束后自动开始；抓取等不消耗 LLM 的任务不受影响。
            关闭（上方开关）后所有时段配置仍会完整保留，换模型也不会影响这里的时间段。
          </p>
        </div>
      </div>
      <div class="quiet-hours-tags">
        <n-tag size="small" :bordered="false" :type="enabled ? 'success' : 'default'">
          {{ enabled ? '已启用' : '已停用' }}
        </n-tag>
        <n-tag size="small" :bordered="false" type="info">时区：{{ timezoneName }}</n-tag>
      </div>
    </div>
    <p v-if="timezoneNote" class="muted small quiet-hours-tz">{{ timezoneNote }}</p>

    <n-alert type="info" :bordered="false" class="quiet-hours-alert">
      这是<strong>不允许审核</strong>的时间段（不是允许审核的时段）。每个时段必须开始早于结束，支持
      00:00:00–24:00:00，<strong>不支持跨天</strong>；需要跨午夜请拆成两天的两个时段。
      当前：{{ summaryText }}。
    </n-alert>

    <div class="quiet-hours-days" :class="{ 'quiet-hours-days--disabled': disabled }">
      <div v-for="key in dayOrder" :key="key" class="quiet-day">
        <div class="quiet-day-head">
          <div class="quiet-day-title">
            <n-checkbox
              :checked="days[key].enabled"
              :disabled="disabled"
              @update:checked="(checked: boolean) => toggleEnabled(key, checked)"
            />
            <strong>{{ dayLabels[key] }}</strong>
            <span v-if="days[key].enabled" class="muted small">
              {{ days[key].windows.length }} 个禁止时段
            </span>
            <span v-else class="muted small">全天允许</span>
          </div>
          <n-button
            size="tiny"
            secondary
            :disabled="disabled || !days[key].enabled"
            @click="addWindow(key)"
          >
            添加时段
          </n-button>
        </div>
        <div v-if="days[key].enabled && days[key].windows.length === 0" class="quiet-day-empty muted small">
          已启用但还没有时段；启用状态下没有时段等于全天允许审核。
        </div>
        <div v-for="(window, index) in days[key].windows" :key="index" class="quiet-window">
          <n-input
            :value="window.start"
            placeholder="00:00:00"
            :disabled="disabled"
            size="small"
            class="quiet-window-input"
            @update:value="(next: string) => updateWindow(key, index, { start: next })"
          />
          <span class="quiet-window-sep">→</span>
          <n-input
            :value="window.end"
            placeholder="24:00:00"
            :disabled="disabled"
            size="small"
            class="quiet-window-input"
            @update:value="(next: string) => updateWindow(key, index, { end: next })"
          />
          <n-button
            size="tiny"
            quaternary
            type="error"
            :disabled="disabled"
            @click="removeWindow(key, index)"
          >
            删除
          </n-button>
        </div>
      </div>
    </div>

    <div class="quiet-sync">
      <div class="quiet-sync-title">
        <strong>同步到其他星期</strong>
        <span class="muted small">把来源星期的时间段复制到选中的星期，方便一周统一配置。</span>
      </div>
      <div class="quiet-sync-row">
        <n-select
          v-model:value="syncSource"
          :options="dayOptions"
          size="small"
          class="quiet-sync-source"
          :disabled="disabled"
        />
        <span class="muted small">→</span>
        <div class="quiet-sync-targets">
          <n-checkbox
            v-for="option in dayOptions"
            :key="option.value"
            :checked="syncTargets.includes(option.value)"
            :disabled="disabled || option.value === syncSource"
            @update:checked="(checked: boolean) => toggleSyncTarget(option.value, checked)"
          >
            {{ option.label }}
          </n-checkbox>
        </div>
      </div>
      <div class="quiet-sync-actions">
        <n-checkbox v-model:checked="syncIncludeEnabled" :disabled="disabled" size="small">
          同时复制「是否启用」
        </n-checkbox>
        <div class="quiet-sync-buttons">
          <n-button size="tiny" secondary :disabled="disabled" @click="selectAllTargets">全选</n-button>
          <n-button size="tiny" secondary :disabled="disabled" @click="clearTargets">清空</n-button>
          <n-button size="tiny" secondary :disabled="disabled" @click="applyToWeekdays">
            应用到周一至周五
          </n-button>
          <n-button size="tiny" secondary :disabled="disabled" @click="clearAll">清空全部时段</n-button>
          <n-button size="small" type="primary" :disabled="disabled" @click="applySync">
            同步
          </n-button>
        </div>
      </div>
    </div>
  </div>
</template>
