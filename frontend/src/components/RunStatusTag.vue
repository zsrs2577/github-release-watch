<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'
import type { RunStatus } from '../api/types'
import { runStatusLabels, runStatusTagTypes } from '../utils/labels'

const props = withDefaults(
  defineProps<{
    status: RunStatus
    size?: 'small' | 'medium' | 'large'
  }>(),
  { size: 'small' },
)

const label = computed(() => runStatusLabels[props.status] ?? props.status)
const type = computed(() => runStatusTagTypes[props.status] ?? 'default')
</script>

<template>
  <n-tag :type="type" :size="size" :bordered="false">{{ label }}</n-tag>
</template>
