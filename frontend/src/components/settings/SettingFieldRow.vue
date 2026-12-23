<script setup lang="ts">
import { computed } from 'vue'
import { NInput, NInputNumber, NSelect, NSwitch, NTag } from 'naive-ui'
import PackageTargetsEditor from '../PackageTargetsEditor.vue'
import type { SettingFieldDef, SettingsFormValue } from '../../utils/settingsFields'
import type { PackageTarget } from '../../api/types'

const props = withDefaults(
  defineProps<{
    def: SettingFieldDef
    value: SettingsFormValue
    defaultValue?: SettingsFormValue
    sensitive?: boolean
    changed?: boolean
    disabled?: boolean
    anchorId?: string
  }>(),
  {
    defaultValue: undefined,
    sensitive: false,
    changed: false,
    disabled: false,
    anchorId: undefined,
  },
)

const emit = defineEmits<{
  'update:value': [value: SettingsFormValue]
}>()

function formatDefault(value: SettingsFormValue | undefined, def: SettingFieldDef): string {
  if (value === undefined) return ''
  if (value === null) return '未设置'
  if (typeof value === 'boolean') return value ? '开启' : '关闭'
  if (typeof value === 'number') return String(value)
  if (value === '') return '（空）'
  if (Array.isArray(value)) return `${value.length} 个目标`
  if (typeof value === 'object') return '按星期配置'
  const option = def.options?.find((item) => item.value === value)
  return option?.label ?? value
}

const metaHint = computed(() => {
  const parts: string[] = []
  if (props.def.min !== undefined || props.def.max !== undefined) {
    if (props.def.min !== undefined && props.def.max !== undefined) {
      parts.push(`范围 ${props.def.min}–${props.def.max}`)
    } else if (props.def.min !== undefined) {
      parts.push(`最小 ${props.def.min}`)
    } else if (props.def.max !== undefined) {
      parts.push(`最大 ${props.def.max}`)
    }
  }
  if (props.def.unit) parts.push(`单位：${props.def.unit}`)
  if (props.defaultValue !== undefined) {
    parts.push(`默认：${formatDefault(props.defaultValue, props.def)}`)
  }
  return parts.join(' · ')
})

function numberValue(): number | null {
  return typeof props.value === 'number' && !Number.isNaN(props.value) ? props.value : null
}

function stringValue(): string {
  return typeof props.value === 'string' ? props.value : ''
}

function booleanValue(): boolean {
  return typeof props.value === 'boolean' ? props.value : false
}

function targetValue(): PackageTarget[] {
  return Array.isArray(props.value) ? props.value : []
}

/** 目标列表与多行文本需要整行宽度，不能塞进右侧窄控制列。 */
const isWideControl = computed(() => props.def.control === 'targets' || props.def.control === 'textarea')
</script>

<template>
  <div
    :id="anchorId"
    class="setting-item"
    :class="{ 'setting-item--changed': changed, 'setting-item--wide': isWideControl }"
  >
    <div class="setting-item-info">
      <div class="setting-item-label">
        <span>{{ def.label }}</span>
        <n-tag v-if="sensitive" type="warning" size="small" :bordered="false">需二次验证</n-tag>
        <n-tag v-if="changed" type="info" size="small" :bordered="false">已修改</n-tag>
      </div>
      <p v-if="def.description" class="setting-item-desc">{{ def.description }}</p>
      <p v-if="metaHint" class="setting-item-meta muted small">{{ metaHint }}</p>
    </div>
    <div class="setting-item-control">
      <n-input-number
        v-if="def.control === 'number'"
        :value="numberValue()"
        :min="def.min"
        :max="def.max"
        :step="def.step ?? 1"
        :show-button="false"
        clearable
        :placeholder="def.placeholder || '请输入数字'"
        :disabled="disabled"
        class="full-width"
        @update:value="(next: number | null) => emit('update:value', next)"
      />
      <n-switch
        v-else-if="def.control === 'switch'"
        :value="booleanValue()"
        :disabled="disabled"
        @update:value="(next: boolean) => emit('update:value', next)"
      />
      <n-select
        v-else-if="def.control === 'select'"
        :value="stringValue() || null"
        :options="def.options ?? []"
        :disabled="disabled"
        @update:value="(next: string | number | null) => emit('update:value', next === null ? null : String(next))"
      />
      <PackageTargetsEditor
        v-else-if="def.control === 'targets'"
        :value="targetValue()"
        :disabled="disabled"
        @update:value="(next: PackageTarget[]) => emit('update:value', next)"
      />
      <n-input
        v-else-if="def.control === 'textarea'"
        type="textarea"
        :value="stringValue()"
        :placeholder="def.placeholder"
        :autosize="{ minRows: 3, maxRows: 10 }"
        :disabled="disabled"
        @update:value="(next: string) => emit('update:value', next)"
      />
      <n-input
        v-else
        :value="stringValue()"
        :placeholder="def.placeholder"
        :disabled="disabled"
        clearable
        @update:value="(next: string) => emit('update:value', next)"
      />
      <p v-if="def.placeholder && def.control !== 'number' && def.control !== 'switch' && def.control !== 'select' && def.control !== 'textarea' && def.control !== 'targets'" class="setting-placeholder muted small">
        示例：{{ def.placeholder }}
      </p>
    </div>
  </div>
</template>
