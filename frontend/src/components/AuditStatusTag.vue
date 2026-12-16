<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'
import type { AuditStatus } from '../api/types'
import { auditStatusLabel, auditStatusTagType } from '../utils/labels'

const props = withDefaults(
  defineProps<{
    status?: AuditStatus | null
    size?: 'small' | 'medium' | 'large'
  }>(),
  { status: null, size: 'small' },
)

const type = computed(() => auditStatusTagType(props.status))
const label = computed(() => auditStatusLabel(props.status))
</script>

<template>
  <n-tag :type="type" :size="size" :bordered="false">{{ label }}</n-tag>
</template>
