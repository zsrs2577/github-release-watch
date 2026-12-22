<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'
import type { Confidence } from '../api/types'
import { confidenceLabels, confidenceTagTypes } from '../utils/labels'

const props = withDefaults(
  defineProps<{
    confidence?: Confidence | null
    size?: 'small' | 'medium' | 'large'
  }>(),
  { confidence: null, size: 'small' },
)

const label = computed(() => (props.confidence ? confidenceLabels[props.confidence] : '置信度未知'))
const type = computed(() => (props.confidence ? confidenceTagTypes[props.confidence] : 'default'))
const title = computed(() => {
  if (!props.confidence) return '置信度未知'
  const detail = {
    high: '原文与审核结果高度一致，未发现编造或明显遗漏',
    medium: '主要内容有原文依据，但存在少量推断或可能遗漏',
    low: '原文含糊、信息不足，或存在明显推断',
  }[props.confidence]
  return `审核结果对原文的忠实度：${detail}`
})
</script>

<template>
  <n-tag :type="type" :size="size" :bordered="false" :title="title">{{ label }}</n-tag>
</template>
