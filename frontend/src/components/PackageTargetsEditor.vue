<script setup lang="ts">
import { NButton, NInput, NSelect } from 'naive-ui'
import type { PackageTarget } from '../api/types'

const props = defineProps<{
  value: PackageTarget[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:value': [value: PackageTarget[]]
}>()

const platformOptions = [
  { label: 'Windows', value: 'windows' },
  { label: 'Ubuntu/Debian', value: 'linux' },
  { label: 'macOS', value: 'macos' },
  { label: '其他', value: 'other' },
]
const archOptions = [
  { label: 'x64 / x86_64', value: 'x64' },
  { label: 'x86 / 32 位', value: 'x86' },
  { label: 'ARM64', value: 'arm64' },
  { label: '通用', value: 'universal' },
  { label: '未知', value: 'unknown' },
]

function update(index: number, patch: Partial<PackageTarget>): void {
  emit(
    'update:value',
    props.value.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)),
  )
}

function addTarget(): void {
  if (props.value.length >= 12) return
  emit('update:value', [
    ...props.value,
    { label: '新目标', platform: 'linux', arch: 'x64' },
  ])
}

function removeTarget(index: number): void {
  emit(
    'update:value',
    props.value.filter((_, itemIndex) => itemIndex !== index),
  )
}
</script>

<template>
  <div class="target-editor">
    <div class="target-editor-hint muted small">
      每个目标对应一个平台 + 架构；LLM 只会挑选匹配目标的安装包，并在标签中完整写出目标名称。
    </div>
    <div v-for="(target, index) in value" :key="index" class="target-row">
      <n-input
        :value="target.label"
        placeholder="显示名，例如 Ubuntu/Debian x86_64"
        :disabled="disabled"
        @update:value="(next: string) => update(index, { label: next })"
      />
      <n-select
        :value="target.platform"
        :options="platformOptions"
        :disabled="disabled"
        @update:value="(next: string) => update(index, { platform: next as PackageTarget['platform'] })"
      />
      <n-select
        :value="target.arch"
        :options="archOptions"
        :disabled="disabled"
        @update:value="(next: string) => update(index, { arch: next as PackageTarget['arch'] })"
      />
      <n-button :disabled="disabled" quaternary type="error" @click="removeTarget(index)">
        删除
      </n-button>
    </div>
    <n-button size="small" secondary :disabled="disabled || value.length >= 12" @click="addTarget">
      添加目标
    </n-button>
  </div>
</template>

<style scoped>
.target-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.target-editor-hint {
  line-height: 1.6;
}
.target-row {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
}
.target-row > * {
  min-width: 0;
}
.target-row :deep(.n-input),
.target-row :deep(.n-select) {
  width: 100%;
}
@media (max-width: 760px) {
  .target-row {
    grid-template-columns: 1fr;
  }
  .target-row > :last-child {
    justify-self: start;
  }
}
</style>
