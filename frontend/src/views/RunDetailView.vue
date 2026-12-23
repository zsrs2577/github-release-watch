<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NEmpty, NSpin } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import RunStatusTag from '../components/RunStatusTag.vue'
import { isApiError } from '../api/client'
import { runsApi } from '../api/endpoints'
import type { Run } from '../api/types'
import { errorText } from '../utils/feedback'
import { formatDateTime, formatNumber, formatRunDuration, prettyJson } from '../utils/format'
import { triggerLabels } from '../utils/labels'
import { goBackOr } from '../utils/navigation'

const route = useRoute()
const router = useRouter()
const runId = computed(() => Number(route.params.id))

const run = ref<Run | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const notFound = ref(false)

function triggerLabel(trigger: Run['trigger']): string {
  return triggerLabels[trigger] ?? trigger
}

function hasMeta(item: Run): boolean {
  return item.meta !== null && item.meta !== undefined && Object.keys(item.meta).length > 0
}

async function load(silent = false): Promise<void> {
  const target = runId.value
  if (!Number.isInteger(target) || target <= 0) {
    notFound.value = true
    run.value = null
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await runsApi.get(target)
    if (target !== runId.value) return
    run.value = response
    error.value = ''
    notFound.value = false
  } catch (caught) {
    if (target !== runId.value) return
    run.value = null
    error.value = errorText(caught)
    notFound.value = isApiError(caught) && caught.status === 404
  } finally {
    if (target === runId.value) {
      loading.value = false
      refreshing.value = false
    }
  }
}

watch(
  () => route.params.id,
  () => {
    if (route.name !== 'run-detail') return
    run.value = null
    void load()
  },
)

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="page">
    <PageHeader
      :title="run ? `运行记录 #${run.id}` : '运行详情'"
      description="查看单次抓取/回填运行的完整字段、完整错误信息与 meta 数据。"
      :back-to="{ name: 'runs' }"
      back-label="返回运行记录"
    >
      <template #actions>
        <n-button
          v-if="run"
          quaternary
          @click="router.push({ name: 'repo-detail', params: { id: run.repo_id } })"
        >
          查看仓库
        </n-button>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载运行详情…</p>
    </div>

    <div v-else-if="notFound" class="empty-card">
      <n-empty description="运行记录不存在">
        <template #extra>
          <n-button type="primary" @click="goBackOr(router, { name: 'runs' })">返回运行记录</n-button>
        </template>
      </n-empty>
    </div>

    <n-alert v-else-if="error && !run" type="error" :bordered="false" title="加载运行详情失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else-if="run">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新运行详情失败：{{ error }}
      </n-alert>

      <n-card size="small" title="运行详情" :bordered="true" class="mb-16">
        <div class="detail-grid">
          <div class="detail-item">
            <span class="detail-label">运行编号</span>
            <span>#{{ run.id }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">仓库</span>
            <router-link class="link" :to="{ name: 'repo-detail', params: { id: run.repo_id } }">
              {{ run.repo_name || `仓库 #${run.repo_id}` }}
            </router-link>
          </div>
          <div class="detail-item">
            <span class="detail-label">触发方式</span>
            <span>{{ triggerLabel(run.trigger) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">状态</span>
            <run-status-tag :status="run.status" />
          </div>
          <div class="detail-item">
            <span class="detail-label">路由</span>
            <code v-if="run.route" class="inline-code">{{ run.route }}</code>
            <span v-else class="muted">—</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">耗时</span>
            <span>{{ formatRunDuration(run.started_at, run.finished_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">开始时间</span>
            <span>{{ formatDateTime(run.started_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">结束时间</span>
            <span>{{ formatDateTime(run.finished_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">抓取数量</span>
            <span>{{ formatNumber(run.fetched_count) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">新增数量</span>
            <span>{{ formatNumber(run.new_count) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">延迟数量</span>
            <span :class="{ 'text-warning': run.deferred_count > 0 }">
              {{ formatNumber(run.deferred_count) }}
            </span>
          </div>
        </div>
      </n-card>

      <n-card size="small" title="错误信息" :bordered="true" class="mb-16">
        <pre v-if="run.error" class="code-block detail-code-block">{{ run.error }}</pre>
        <span v-else class="muted">该运行没有错误信息。</span>
      </n-card>

      <n-card size="small" title="meta 数据" :bordered="true">
        <template #header-extra>
          <span class="muted small">完整记录</span>
        </template>
        <pre v-if="hasMeta(run)" class="code-block detail-code-block">{{ prettyJson(run.meta) }}</pre>
        <span v-else class="muted">该运行没有额外 meta 数据。</span>
      </n-card>
    </template>
  </div>
</template>
