<script setup lang="ts">
import { NButton, NIcon } from 'naive-ui'
import { ArrowBackOutline } from '@vicons/ionicons5'
import { useRouter, type RouteLocationRaw } from 'vue-router'
import { goBackOr, previousInAppPath } from '../utils/navigation'

const props = defineProps<{
  title: string
  description?: string
  backTo?: RouteLocationRaw
  backLabel?: string
}>()

const router = useRouter()
const hasHistory = previousInAppPath() !== null

function goBack(): void {
  goBackOr(router, props.backTo ?? { name: 'overview' })
}
</script>

<template>
  <header class="page-header">
    <div class="page-header-main">
      <n-button v-if="backTo" quaternary size="small" class="page-back" @click="goBack">
        <template #icon>
          <n-icon><ArrowBackOutline /></n-icon>
        </template>
        {{ hasHistory ? '返回' : (backLabel ?? '返回') }}
      </n-button>
      <div class="page-header-titles">
        <h1 class="page-title">{{ title }}</h1>
        <p v-if="description" class="page-description">{{ description }}</p>
      </div>
    </div>
    <div v-if="$slots.actions" class="page-actions">
      <slot name="actions" />
    </div>
  </header>
</template>
