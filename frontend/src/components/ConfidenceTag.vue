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
</script>

<template>
  <n-tag :type="type" :size="size" :bordered="false">{{ label }}</n-tag>
</template>
