<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'
import type { RiskFlags } from '../api/types'

const props = withDefaults(
  defineProps<{
    flags?: RiskFlags | null
    highRisk?: boolean
    size?: 'small' | 'medium' | 'large'
    /** 无风险标记时是否显示「无风险标记」。 */
    showNone?: boolean
  }>(),
  { flags: null, highRisk: false, size: 'small', showNone: false },
)

interface RiskTag {
  key: string
  label: string
  type: 'error' | 'warning'
}

const tags = computed<RiskTag[]>(() => {
  const list: RiskTag[] = []
  if (props.highRisk) list.push({ key: 'high', label: '高风险', type: 'error' })
  const flags = props.flags
  if (flags?.breaking) list.push({ key: 'breaking', label: '破坏性变更', type: 'error' })
  if (flags?.security) list.push({ key: 'security', label: '安全相关', type: 'error' })
  if (flags?.major) list.push({ key: 'major', label: '重要变更', type: 'warning' })
  return list
})
</script>

<template>
  <span class="tag-group">
    <n-tag v-for="tag in tags" :key="tag.key" :type="tag.type" :size="size" :bordered="false">
      {{ tag.label }}
    </n-tag>
    <n-tag v-if="tags.length === 0 && showNone" type="default" :size="size" :bordered="false">
      无风险标记
    </n-tag>
  </span>
</template>
